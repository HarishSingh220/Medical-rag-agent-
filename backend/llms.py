"""Centralised, environment-driven chat model and embedding configuration."""
from __future__ import annotations

import os
from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings

load_dotenv()


def _chat_model(prefix: str, default_provider: str, default_model: str, temperature: float):
    provider = os.getenv(f"{prefix}_PROVIDER", default_provider).strip().lower()
    model = os.getenv(f"{prefix}_MODEL", default_model).strip()
    if not model:
        raise ValueError(f"{prefix}_MODEL cannot be empty")

    config = {"model": model, "temperature": temperature}
    if provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(**config)
    if provider == "groq":
        from langchain_groq import ChatGroq
        config["reasoning_effort"] = os.getenv(f"{prefix}_REASONING_EFFORT", "low")
        return ChatGroq(**config)
    raise ValueError(f"Unsupported {prefix}_PROVIDER={provider!r}; use openai or groq")


# Keep existing graph/retrieval import names stable.
llm1 = _chat_model("CHAT", "openai", "gpt-5.4-nano-2026-03-17", 0)
llm2 = _chat_model("SUMMARY", "groq", "openai/gpt-oss-20b", 0.3)

embeddings = HuggingFaceEmbeddings(
    model_name=os.getenv("EMBEDDING_MODEL", "BAAI/bge-base-en-v1.5")
)
