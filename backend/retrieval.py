"""Hybrid retrieval for trusted corpus and owner/thread-scoped uploads."""
from __future__ import annotations

import hashlib
import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine
from langchain_core.documents import Document
from langchain_classic.retrievers.multi_query import MultiQueryRetriever
from langchain_community.retrievers import BM25Retriever
from langchain_classic.retrievers import ParentDocumentRetriever, EnsembleRetriever
from langchain_classic.retrievers.document_compressors import CrossEncoderReranker
from langchain_community.cross_encoders import HuggingFaceCrossEncoder
from langchain_community.storage.sql import SQLStore
from langchain_classic.storage import create_kv_docstore
from langchain_text_splitters import RecursiveCharacterTextSplitter

from backend.llms import llm2
from backend.vector_store import vector_store_chroma, medical_store

logger = logging.getLogger(__name__)
parent_splitter = RecursiveCharacterTextSplitter(chunk_size=1500, chunk_overlap=200)
child_splitter = RecursiveCharacterTextSplitter(chunk_size=300, chunk_overlap=50)

medical_engine = create_engine(os.getenv("MEDICAL_PARENTS_DB_URL", "sqlite:///medical_parents.db"))
uploaded_engine = create_engine(os.getenv("UPLOADED_PARENTS_DB_URL", "sqlite:///uploaded_parents.db"))
medical_sql_store = SQLStore(namespace="medical_parents", engine=medical_engine)
medical_sql_store.create_schema()
medical_parent_store = create_kv_docstore(medical_sql_store)
uploaded_sql_store = SQLStore(namespace="uploaded_parents", engine=uploaded_engine)
uploaded_sql_store.create_schema()
uploaded_parent_store = create_kv_docstore(uploaded_sql_store)


def _load_medical_chunks(path=None):
    """Load generated BM25 corpus as JSONL rather than unsafe pickle."""
    corpus = Path(path or os.getenv("MEDICAL_CHUNKS_PATH", "medical_chunks.jsonl"))
    if not corpus.is_file():
        logger.warning("BM25 corpus missing. Run python -m backend.process_medical_data.")
        return []
    documents = []
    with corpus.open(encoding="utf-8") as source:
        for line_no, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
                content, metadata = item["page_content"], item.get("metadata", {})
                if isinstance(content, str) and content.strip() and isinstance(metadata, dict):
                    documents.append(Document(page_content=content, metadata=metadata))
            except (json.JSONDecodeError, KeyError, TypeError):
                logger.warning("Skipping malformed BM25 row %d", line_no)
    return documents


def create_medical_bm25_retriever():
    chunks = _load_medical_chunks()
    if not chunks:
        return None
    retriever = BM25Retriever.from_documents(chunks)
    retriever.k = 3
    return retriever


def build_medical_parent_retriever():
    return ParentDocumentRetriever(
        vectorstore=medical_store,
        docstore=medical_parent_store,
        child_splitter=child_splitter,
        parent_splitter=parent_splitter,
        search_type="mmr",
        search_kwargs={"k": 3, "fetch_k": 10, "lambda_mult": 0.5},
    )


vector_medical_parent = build_medical_parent_retriever()
bm25_medical = create_medical_bm25_retriever()
if bm25_medical is None:
    medical_ensemble_base = vector_medical_parent
else:
    medical_ensemble_base = EnsembleRetriever(
        retrievers=[bm25_medical, vector_medical_parent], weights=[0.4, 0.6]
    )
medical_ensemble_mq = MultiQueryRetriever.from_llm(retriever=medical_ensemble_base, llm=llm2)


def get_uploaded_parent_retriever(
    thread_id: str, owner_id: str | None = None, *, top_k: int = 3
):
    metadata_filter = {"thread_id": thread_id}
    if owner_id:
        metadata_filter = {"$and": [{"thread_id": thread_id}, {"owner_id": owner_id}]}
    return ParentDocumentRetriever(
        vectorstore=vector_store_chroma,
        docstore=uploaded_parent_store,
        child_splitter=child_splitter,
        parent_splitter=parent_splitter,
        search_type="mmr",
        search_kwargs={
            "k": top_k, "fetch_k": max(20, top_k * 4), "lambda_mult": 0.5,
            "filter": metadata_filter,
        },
    )


def build_guideline_retriever():
    """Retrieve only locally indexed, curated guideline PDFs."""
    return ParentDocumentRetriever(
        vectorstore=medical_store,
        docstore=medical_parent_store,
        child_splitter=child_splitter,
        parent_splitter=parent_splitter,
        search_type="mmr",
        search_kwargs={
            "k": 6, "fetch_k": 24, "lambda_mult": 0.5,
            "filter": {"$and": [{"category": "medical_guideline"}, {"guideline_status": "current"}]},
        },
    )


@lru_cache(maxsize=2)
def _reranker(top_n: int = 3):
    model = HuggingFaceCrossEncoder(model_name="BAAI/bge-reranker-base")
    return CrossEncoderReranker(model=model, top_n=top_n)


def retrieve(
    query: str, thread_id: str, owner_id: str | None = None, *, route_type: str = "research"
):
    top_k = 8 if route_type == "compare" else 3
    uploaded = get_uploaded_parent_retriever(thread_id, owner_id, top_k=top_k).invoke(query)
    if route_type == "guideline":
        medical = build_guideline_retriever().invoke(query)
    else:
        medical = medical_ensemble_mq.invoke(query)
    seen, candidates = set(), []
    for document in uploaded + medical:
        document_id = document.metadata.get("doc_id")
        if not document_id:
            signature = document.metadata.get("filename", "") + "|" + document.page_content
            document_id = hashlib.sha256(signature.encode("utf-8")).hexdigest()
        if document_id not in seen:
            seen.add(document_id)
            candidates.append(document)
    return _reranker(top_k).compress_documents(candidates, query) if candidates else []
