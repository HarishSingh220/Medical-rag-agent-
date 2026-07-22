# 🩺 MedAgent - AI Medical Research Assistant

An AI-powered medical research assistant that combines Retrieval-Augmented Generation (RAG), biomedical literature search, and FDA drug information to provide accurate, evidence-based medical responses.

> **Disclaimer:** This project is intended for educational and research purposes only. It is **not** a substitute for professional medical advice, diagnosis, or treatment.

---

# Features

- Retrieval-Augmented Generation (RAG)
- Chroma Vector Database
- Parent-Child Retrieval
- MultiQuery Retrieval
- BM25 Sparse Retrieval
- Ensemble Retrieval
- Cross Encoder Re-ranking

Users can upload their own medical PDFs.
The chatbot:

- Stores uploaded documents
- Creates embeddings
- Builds a dedicated vector store
- Retrieves answers only from uploaded documents

Each chat thread maintains its own uploaded document collection.

Searches PubMed for:

- Latest research
- Clinical trials
- Systematic reviews
- Meta analyses
- Biomedical studies

Retrieves official FDA drug information including:

- Brand names
- Generic names
- Warnings
- Adverse effects
- Dosage information
- Drug labels

Supports multiple conversations.
Each thread maintains:

- Chat history
- Uploaded PDFs
- Separate document retrieval

The agent automatically decides when to use:

- Medical knowledge base
- Uploaded documents
- PubMed
- OpenFDA

# Tech Stack

## Frontend

- Streamlit

## LLM Framework

- LangChain
- LangGraph

## Vector Database

- ChromaDB

## Embeddings

- BAAI/bge-base-en-v1.5

## Retrieval

- Parent Document Retriever
- MultiQuery Retriever
- BM25 Retriever
- Ensemble Retriever
- Cross Encoder Re-ranker

## LLM

- GPT-5 Nano (Tool Calling)
- Easily configurable for Gemini, Groq, OpenAI, etc.

## External APIs

- PubMed (NCBI Entrez)
- OpenFDA API

## Database

- SQLite

# System Architecture

```text
                        User
                          │
                          ▼
                    Streamlit UI
                          │
                          ▼
                   LangGraph Agent
                          │
        ┌─────────────────┼──────────────────┐
        │                 │                  │
        ▼                 ▼                  ▼
 Medical RAG      Uploaded PDFs        Tool Calling
        │                 │                  │
        ▼                 ▼                  ▼
 Chroma Vector DB   Chroma Vector DB   PubMed / OpenFDA
        │                 │                  │
        └─────────────────┼──────────────────┘
                          │
                          ▼
                     Final Response
```

# Installation

Install dependencies

```bash
pip install -r requirements.txt
```

---

# Environment Variables

Create a `.env` file.

```text
OPENAI_API_KEY=your_api_key

GOOGLE_API_KEY=your_api_key

GROQ_API_KEY=your_api_key
```

---

# Running the Application

```bash
streamlit run frontend/app.py
```


# Disclaimer
This project is intended for educational purposes only.

It should not be used for medical diagnosis or treatment decisions. Always consult qualified healthcare professionals for medical advice.

# Author
Harish Singh
NSUT
