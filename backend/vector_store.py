"""Persistent Chroma collections for trusted and user-uploaded medical documents."""
import os
from pathlib import Path

from langchain_chroma import Chroma
from backend.llms import embeddings

MEDICAL_VECTOR_DIR = Path(os.getenv("MEDICAL_VECTOR_DIR", "medical_vector_store"))
UPLOADED_VECTOR_DIR = Path(os.getenv("UPLOADED_VECTOR_DIR", "uploaded_vector_store"))
MEDICAL_VECTOR_DIR.mkdir(parents=True, exist_ok=True)
UPLOADED_VECTOR_DIR.mkdir(parents=True, exist_ok=True)

vector_store_chroma = Chroma(
    collection_name="medical_documents",
    embedding_function=embeddings,
    persist_directory=str(UPLOADED_VECTOR_DIR),
)

medical_store = Chroma(
    collection_name="external_data",
    persist_directory=str(MEDICAL_VECTOR_DIR),
    embedding_function=embeddings,
)
