"""FastAPI interface for the React MedAssist Research frontend."""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
import threading
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from backend.api_auth import (
    EmailAlreadyRegistered,
    InvalidCredentials,
    authenticate_user,
    issue_session,
    register_user,
    revoke_session,
    verify_session_token,
    validate_auth_config,
)
from backend.database import (
    create_thread,
    delete_thread_record,
    init_database,
    list_documents,
    list_thread_metadata,
    record_thread_message,
    thread_belongs_to_owner,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)
APP_ENV = os.getenv("APP_ENV", "production").strip().lower()
IS_LOCAL = APP_ENV in {"development", "dev", "local"}
COOKIE_NAME = "medassist_session"
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false" if IS_LOCAL else "true").lower() == "true"
COOKIE_SAMESITE = os.getenv("COOKIE_SAMESITE", "lax" if IS_LOCAL else "none").lower()
COOKIE_DOMAIN = os.getenv("COOKIE_DOMAIN") or None
MAX_UPLOAD_FILES = int(os.getenv("MAX_UPLOAD_FILES", "5"))
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
MAX_TOTAL_UPLOAD_BYTES = int(os.getenv("MAX_TOTAL_UPLOAD_BYTES", str(50 * 1024 * 1024)))
_CHATBOT_LOCK = threading.Lock()
_CHATBOT_READY = False


def _get_chatbot():
    """Load the RAG graph only when a data/chat route is first used."""
    global _CHATBOT_READY
    from backend.chatbot import chatbot_base, checkpointer

    if not _CHATBOT_READY:
        with _CHATBOT_LOCK:
            if not _CHATBOT_READY:
                checkpointer.setup()
                _CHATBOT_READY = True
    return chatbot_base


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=1, max_length=100)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)


class UploadedFileAdapter:
    """Adapt FastAPI's UploadFile to the existing ingestion function contract."""
    def __init__(self, name: str, content_type: str, content: bytes):
        self.name = name
        self.type = content_type
        self.size = len(content)
        self._content = content

    def getvalue(self) -> bytes:
        return self._content


def _set_session_cookie(response: Response, token: str, expires_at: int) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=max(0, expires_at - int(time.time())),
        expires=expires_at,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        domain=COOKIE_DOMAIN,
        path="/",
    )


def _public_user(user: dict) -> dict:
    return {
        "id": user["user_id"],
        "email": user["email"],
        "fullName": user["full_name"],
    }


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None,
) -> dict:
    token = credentials.credentials if credentials else request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Sign in to continue")
    try:
        return verify_session_token(token)
    except InvalidCredentials:
        raise HTTPException(status_code=401, detail="Your session is invalid or expired")


CurrentUser = Annotated[dict, Depends(get_current_user)]


@router.post("/auth/register", status_code=201)
def register(payload: RegisterRequest, response: Response):
    try:
        user = register_user(payload.email, payload.password, payload.full_name)
        token, _, expires_at = issue_session(user)
        _set_session_cookie(response, token, expires_at)
        return {"user": _public_user(user)}
    except EmailAlreadyRegistered as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/auth/login")
def login(payload: LoginRequest, response: Response):
    try:
        user = authenticate_user(payload.email, payload.password)
        token, _, expires_at = issue_session(user)
        _set_session_cookie(response, token, expires_at)
        return {"user": _public_user(user)}
    except InvalidCredentials as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@router.post("/auth/logout")
def logout(response: Response, user: CurrentUser):
    revoke_session(user["session_id"])
    response.delete_cookie(
        COOKIE_NAME, path="/", domain=COOKIE_DOMAIN,
        secure=COOKIE_SECURE, httponly=True, samesite=COOKIE_SAMESITE,
    )
    return {"ok": True}


@router.get("/auth/me")
def me(user: CurrentUser):
    return {"user": {
        "id": user["user_id"],
        "email": user["email"],
        "fullName": user["full_name"],
    }}


def _owned_thread(user: dict, thread_id: str) -> None:
    if not thread_belongs_to_owner(user["owner_id"], thread_id):
        raise HTTPException(status_code=404, detail="Conversation not found")


def _serialise_message(message) -> dict | None:
    from langchain_core.messages import AIMessage, HumanMessage
    if isinstance(message, HumanMessage):
        role = "user"
    elif isinstance(message, AIMessage):
        role = "assistant"
    else:
        return None
    content = message.content if isinstance(message.content, str) else ""
    return {"id": message.id, "role": role, "content": content}


@router.get("/threads")
def get_threads(user: CurrentUser):
    # Conversation lists are backed by lightweight SQLite metadata. Do not
    # initialise LangGraph, embeddings or rerankers merely to render the sidebar.
    rows = list_thread_metadata(user["owner_id"])
    return {"threads": [
        {
            "id": row["thread_id"],
            "title": row.get("title") or f"Research {row['thread_id'][-6:]}",
            "updatedAt": row.get("updated_at"),
            "messageCount": int(row.get("message_count") or 0),
        }
        for row in rows
    ]}


@router.post("/threads", status_code=201)
def create_new_thread(user: CurrentUser):
    thread_id = f"chat_{uuid.uuid4().hex[:12]}"
    if not create_thread(user["owner_id"], thread_id):
        raise HTTPException(status_code=500, detail="Could not create conversation")
    return {"thread": {"id": thread_id, "title": "New research", "messageCount": 0}}


@router.get("/threads/{thread_id}/messages")
def get_messages(thread_id: str, user: CurrentUser):
    _owned_thread(user, thread_id)
    try:
        state = _get_chatbot().get_state(config={"configurable": {"thread_id": thread_id}})
        messages = [
            item for item in (_serialise_message(message) for message in state.values.get("messages", []))
            if item is not None
        ]
        return {"messages": messages}
    except Exception:
        logger.exception("Could not retrieve messages for %s", thread_id)
        raise HTTPException(status_code=500, detail="Could not load conversation")


@router.post("/threads/{thread_id}/messages/stream")
def stream_message(thread_id: str, payload: ChatRequest, user: CurrentUser):
    _owned_thread(user, thread_id)
    question = payload.message.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Message cannot be empty")

    def events():
        try:
            yield "event: status\\ndata: " + json.dumps({"message": "Routing your question and gathering relevant evidence."}) + "\\n\\n"
            output = _get_chatbot().invoke(
                {
                    "messages": [{"role": "user", "content": question}],
                    "question": question,
                    "thread_id": thread_id,
                    "owner_id": user["owner_id"],
                },
                config={
                    "configurable": {"thread_id": thread_id},
                    "metadata": {"thread_id": thread_id, "owner_id": user["owner_id"]},
                    "run_name": "react_medassist_chat",
                },
            )
            from langchain_core.messages import AIMessage
            final_message = next(
                (message for message in reversed(output.get("messages", [])) if isinstance(message, AIMessage)),
                None,
            )
            answer = str(final_message.content or "") if final_message else "The assistant did not return a response."
            sources = output.get("evidence_sources", []) or []
            public_source_fields = (
                "id", "source_type", "title", "url", "page", "pmid", "nct_id",
                "publisher", "year", "guideline_id", "guideline_version",
                "guideline_status", "published_on", "updated_on", "last_verified_on",
                "jurisdiction", "superseded_by",
            )
            public_sources = [
                {key: source.get(key) for key in public_source_fields if source.get(key) is not None}
                for source in sources
            ]
            # Evidence excerpts stay inside the backend for validation; do not send
            # retrieved text payloads to the browser's source metadata panel.
            yield "event: sources\\ndata: " + json.dumps(public_sources) + "\\n\\n"
            yield "event: token\\ndata: " + json.dumps({"content": answer}) + "\\n\\n"
            record_thread_message(user["owner_id"], thread_id, question)
            yield "event: done\\ndata: " + json.dumps(output.get("citation_validation", {})) + "\\n\\n"
        except Exception:
            logger.exception("Chat request failed for thread %s", thread_id)
            yield "event: error\\ndata: " + json.dumps({"message": "The assistant could not complete this response. Check the backend log and try again."}) + "\\n\\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

def _public_document(document: dict) -> dict:
    return {
        "id": document.get("content_sha256"),
        "filename": document.get("filename"),
        "pages": document.get("pages"),
        "chunks": document.get("chunks"),
        "fileSize": document.get("file_size"),
        "uploadedAt": document.get("upload_time"),
        "status": document.get("status"),
    }


@router.get("/threads/{thread_id}/documents")
def get_documents(thread_id: str, user: CurrentUser):
    _owned_thread(user, thread_id)
    return {"documents": [
        _public_document(document) for document in list_documents(user["owner_id"], thread_id)
    ]}


@router.post("/threads/{thread_id}/documents", status_code=201)
def upload_documents(
    thread_id: str,
    user: CurrentUser,
    files: Annotated[list[UploadFile], File(description="Medical PDFs")],
):
    _owned_thread(user, thread_id)
    if not files:
        raise HTTPException(status_code=422, detail="Choose at least one PDF")
    if len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(
            status_code=413,
            detail=f"Upload at most {MAX_UPLOAD_FILES} PDF files per request",
        )

    adapters = []
    total_bytes = 0
    for file in files:
        declared_size = getattr(file, "size", None)
        if isinstance(declared_size, int) and declared_size > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"{file.filename} exceeds the per-file upload limit")
        content = file.file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"{file.filename} exceeds the per-file upload limit")
        total_bytes += len(content)
        if total_bytes > MAX_TOTAL_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Combined uploads must not exceed {MAX_TOTAL_UPLOAD_BYTES // (1024 * 1024)} MB",
            )
        adapters.append(UploadedFileAdapter(file.filename or "", file.content_type or "", content))
    try:
        from backend.process_uploaded_docs import process_uploaded_files
        results = process_uploaded_files(user["owner_id"], thread_id, adapters)
        return {"documents": results}
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=422 if isinstance(exc, ValueError) else 403, detail=str(exc))
    except Exception:
        logger.exception("Document upload failed for %s", thread_id)
        raise HTTPException(status_code=500, detail="Document processing failed")


@router.delete("/threads/{thread_id}/documents/{document_id}")
def remove_document(thread_id: str, document_id: str, user: CurrentUser):
    _owned_thread(user, thread_id)
    try:
        from backend.process_uploaded_docs import delete_uploaded_document
        deleted = delete_uploaded_document(user["owner_id"], thread_id, document_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Document not found")
        return {"ok": True}
    except PermissionError:
        raise HTTPException(status_code=404, detail="Document not found")


@router.delete("/threads/{thread_id}")
def remove_thread(thread_id: str, user: CurrentUser):
    _owned_thread(user, thread_id)
    try:
        from backend.process_uploaded_docs import delete_thread_uploaded_data
        from backend.chatbot import delete_thread_checkpoint
        _get_chatbot()
        delete_thread_uploaded_data(user["owner_id"], thread_id)
        delete_thread_checkpoint(thread_id)
        if not delete_thread_record(user["owner_id"], thread_id):
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {"ok": True}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Conversation deletion failed for %s", thread_id)
        raise HTTPException(status_code=500, detail="Conversation cleanup failed; it remains available for retry")


origins = [
    origin.strip() for origin in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    validate_auth_config()
    if COOKIE_SAMESITE == "none" and not COOKIE_SECURE:
        raise RuntimeError("COOKIE_SECURE=true is required when COOKIE_SAMESITE=none")
    if not IS_LOCAL and not any(
        not origin.startswith("http://localhost") and not origin.startswith("http://127.0.0.1")
        for origin in origins
    ):
        raise RuntimeError("Set FRONTEND_ORIGINS to the deployed React frontend origin")
    yield


app = FastAPI(
    title="MedAssist Research API",
    version="1.0.0",
    description="Authenticated API for the MedAssist Research React application.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)
app.include_router(router)


@app.middleware("http")
async def verify_browser_origin(request: Request, call_next):
    # Credentialed cookies need an origin check in addition to CORS. CORS alone
    # does not stop a browser from sending a forged cross-origin form POST.
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if not origin or origin not in origins:
            return JSONResponse(
                status_code=403,
                content={"detail": "Request origin is not allowed"},
            )
    return await call_next(request)


@app.get("/health")
def health():
    return {"status": "ok", "service": "medassist-api"}
