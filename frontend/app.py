"""Streamlit UI with OIDC identity and owner-scoped conversations."""
from __future__ import annotations

import logging
import os
import time
import uuid

from dotenv import load_dotenv
load_dotenv()

import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from backend.auth import AuthenticationRequired, resolve_owner_id
from backend.database import (
    create_thread,
    delete_thread_record,
    init_database,
    list_documents,
    list_threads,
    thread_belongs_to_owner,
)
from backend.process_uploaded_docs import (
    delete_thread_uploaded_data,
    delete_uploaded_document,
    process_uploaded_files,
)
from backend.chatbot import chatbot_base, delete_thread_checkpoint, retrieve_all_threads

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)
st.set_page_config(page_title="Medical Research Assistant", page_icon="🩺", layout="wide")

APP_ENV = os.getenv("APP_ENV", "production").strip().lower()
IS_DEVELOPMENT = APP_ENV in {"development", "dev", "local", "test"}


def authentication_owner_id() -> str:
    if IS_DEVELOPMENT:
        return resolve_owner_id(app_env=APP_ENV)

    try:
        auth_settings = st.secrets.get("auth", {})
    except Exception:
        auth_settings = {}
    if not auth_settings:
        st.error(
            "Authentication is not configured. Add an [auth] OpenID Connect section "
            "to Streamlit secrets before running this app outside local development."
        )
        st.stop()

    user = st.user
    if not getattr(user, "is_logged_in", False):
        st.title("🩺 Medical Research Assistant")
        st.info("Sign in to access your private conversations and uploaded documents.")
        st.button("Sign in", type="primary", on_click=st.login)
        st.stop()

    claims = user.to_dict()
    expires_at = claims.get("exp")
    if isinstance(expires_at, (int, float)) and time.time() >= expires_at:
        st.warning("Your sign-in session has expired. Please sign in again.")
        st.logout()
        st.stop()
    try:
        return resolve_owner_id(claims, app_env=APP_ENV)
    except AuthenticationRequired as exc:
        st.error(str(exc))
        st.stop()


owner_id = authentication_owner_id()
init_database()

# Import legacy local conversations only into the explicitly configured
# developer identity; never guess ownership in production.
if IS_DEVELOPMENT:
    try:
        for legacy_id in retrieve_all_threads():
            create_thread(owner_id, legacy_id)
    except Exception:
        logger.exception("Could not migrate local legacy thread ownership")

if st.session_state.get("owner_id") != owner_id:
    for key in ("message_history", "thread_id", "owner_id"):
        st.session_state.pop(key, None)
    st.session_state["owner_id"] = owner_id


def new_thread_id() -> str:
    return f"chat_{uuid.uuid4().hex[:12]}"


def create_new_chat() -> str:
    thread_id = new_thread_id()
    if not create_thread(owner_id, thread_id):
        raise RuntimeError("Could not create a conversation for the current user")
    st.session_state["thread_id"] = thread_id
    st.session_state["message_history"] = []
    return thread_id


def load_conversation(thread_id: str):
    if not thread_belongs_to_owner(owner_id, thread_id):
        raise PermissionError("This conversation does not belong to the current user")
    state = chatbot_base.get_state(config={"configurable": {"thread_id": thread_id}})
    return state.values.get("messages", [])


def delete_thread(thread_id: str) -> None:
    if not thread_belongs_to_owner(owner_id, thread_id):
        raise PermissionError("This conversation does not belong to the current user")

    # Retain the ownership row if any storage cleanup fails, so deletion can
    # be retried rather than silently orphaning private documents.
    delete_thread_uploaded_data(owner_id, thread_id)
    delete_thread_checkpoint(thread_id)
    if not delete_thread_record(owner_id, thread_id):
        raise RuntimeError("Conversation ownership changed during deletion")
    if st.session_state.get("thread_id") == thread_id:
        create_new_chat()


def owned_threads() -> list[str]:
    return list_threads(owner_id)


st.session_state.setdefault("message_history", [])
current_thread = st.session_state.get("thread_id")
if not current_thread or not thread_belongs_to_owner(owner_id, current_thread):
    create_new_chat()
thread_id = st.session_state["thread_id"]
documents = list_documents(owner_id, thread_id)

with st.sidebar:
    st.title("🩺 Medical Research Assistant")
    st.caption(f"Conversation: `{thread_id}`")
    if st.button("➕ New chat", use_container_width=True, type="primary"):
        create_new_chat()
        st.rerun()

    if IS_DEVELOPMENT:
        st.caption("Local development mode · authentication bypassed")
    else:
        st.button("Sign out", use_container_width=True, on_click=st.logout)

    st.divider()
    st.subheader("📄 Documents in this conversation")
    if not documents:
        st.info("No PDFs indexed for this conversation.")
    for document in documents:
        with st.container(border=True):
            st.write(f"**{document['filename']}**")
            st.caption(
                f"{document.get('pages') or '?'} pages · "
                f"{document.get('chunks') or '?'} parent chunks"
            )
            document_id = document.get("content_sha256")
            if document_id and st.button(
                "Delete document", key=f"delete-doc-{document_id}", use_container_width=True
            ):
                try:
                    delete_uploaded_document(owner_id, thread_id, document_id)
                    st.success("Document and indexed content deleted.")
                    st.rerun()
                except Exception:
                    logger.exception("Failed to delete uploaded document")
                    st.error("Could not fully delete this document. Check logs and retry.")

    uploaded_files = st.file_uploader(
        "Upload medical PDFs",
        type=["pdf"],
        accept_multiple_files=True,
        help="Maximum 25 MB and 500 pages per file. Scanned/image-only PDFs are not supported yet.",
    )
    if st.button("Process PDFs", use_container_width=True, disabled=not uploaded_files):
        with st.spinner("Validating and indexing documents..."):
            try:
                results = process_uploaded_files(owner_id, thread_id, uploaded_files)
                added = sum(not item.get("duplicate") for item in results.values())
                duplicates = len(results) - added
                st.success(f"Indexed {added} PDF(s); skipped {duplicates} duplicate(s).")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
            except Exception:
                logger.exception("PDF ingestion failed for thread %s", thread_id)
                st.error("PDF processing failed. Check application logs; partial index data is retained for cleanup.")

    st.divider()
    st.subheader("💬 Your conversations")
    for saved_thread in owned_threads():
        columns = st.columns([4, 1])
        with columns[0]:
            label = f"📍 {saved_thread}" if saved_thread == thread_id else f"📝 {saved_thread}"
            if st.button(label, key=f"thread-{saved_thread}", use_container_width=True):
                messages = load_conversation(saved_thread)
                st.session_state["thread_id"] = saved_thread
                st.session_state["message_history"] = [
                    {
                        "role": "user" if isinstance(message, HumanMessage) else "assistant",
                        "content": message.content,
                    }
                    for message in messages
                    if isinstance(message, (HumanMessage, AIMessage))
                ]
                st.rerun()
        with columns[1]:
            if st.button("🗑️", key=f"delete-thread-{saved_thread}", help="Delete conversation"):
                try:
                    delete_thread(saved_thread)
                    st.rerun()
                except Exception:
                    logger.exception("Failed to delete conversation %s", saved_thread)
                    st.error("Cleanup failed. The conversation remains available for retry.")

st.title("How can I help you today?")
st.caption("Research and document assistance only — not a substitute for professional medical advice.")
if not st.session_state["message_history"]:
    st.markdown("Upload a medical paper in the sidebar or ask a question about biomedical research.")

for message in st.session_state["message_history"]:
    with st.chat_message(message["role"], avatar="👤" if message["role"] == "user" else "🩺"):
        st.markdown(message["content"])

user_input = st.chat_input("Ask about your documents or biomedical research...")
if user_input:
    if not thread_belongs_to_owner(owner_id, thread_id):
        st.error("The selected conversation is no longer available. Start a new chat.")
        st.stop()

    st.session_state["message_history"].append({"role": "user", "content": user_input})
    with st.chat_message("user", avatar="👤"):
        st.markdown(user_input)

    config = {
        "configurable": {"thread_id": thread_id},
        "metadata": {"thread_id": thread_id, "owner_id": owner_id},
        "run_name": "medical_research_chat_turn",
    }
    with st.chat_message("assistant", avatar="🩺"):
        status = {"box": None}

        def stream_answer():
            for chunk, metadata in chatbot_base.stream(
                {
                    "messages": [HumanMessage(content=user_input)],
                    "question": user_input,
                    "thread_id": thread_id,
                    "owner_id": owner_id,
                },
                config=config,
                stream_mode="messages",
            ):
                if metadata.get("langgraph_node") not in ("chat_node", "tools"):
                    continue
                if isinstance(chunk, ToolMessage):
                    name = getattr(chunk, "name", "tool")
                    if status["box"] is None:
                        status["box"] = st.status(f"Using `{name}`...", expanded=True)
                    else:
                        status["box"].update(label=f"Using `{name}`...", state="running")
                if isinstance(chunk, AIMessage) and isinstance(chunk.content, str):
                    yield chunk.content

        answer = st.write_stream(stream_answer())
        if status["box"] is not None:
            status["box"].update(label="Tool finished", state="complete", expanded=False)

    st.session_state["message_history"].append({"role": "assistant", "content": answer})
    current_documents = list_documents(owner_id, thread_id)
    if current_documents:
        st.caption("**Indexed sources:** " + ", ".join(item["filename"] for item in current_documents))
