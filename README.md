# MedAssist Research

An evidence-oriented medical literature and document research assistant built with LangGraph, hybrid retrieval, Chroma, PubMed and OpenFDA. This is an educational research tool, **not** a medical device and not a substitute for clinical judgement, diagnosis or treatment.

## Current capabilities

- Conversation state and summarisation with LangGraph.
- Built-in medical reference corpus plus thread-scoped user PDF uploads.
- Parent/child retrieval, dense Chroma search, BM25, multi-query expansion and cross-encoder reranking.
- PubMed literature search using NCBI Entrez.
- OpenFDA drug-label lookup.
- Streamlit chat interface with conversation and document management.

## Repository layout

```text
backend/
  auth.py                  # OIDC/development identity resolution
  chatbot.py               # LangGraph graph and SQLite checkpointing
  database.py              # SQLite migrations and owner/document metadata
  document_security.py     # PDF filename, size, MIME and signature checks
  llms.py                  # Environment-driven LLM and embedding setup
  process_medical_data.py  # Build the trusted local reference corpus
  process_uploaded_docs.py # Validated upload, indexing and cleanup
  retrieval.py              # Hybrid and parent-document retrieval
  vector_store.py           # Persistent Chroma collections
frontend/
  app.py                   # Streamlit UI
tools/
  openfda_tool.py
  pumed_tool.py
tests/                     # Unit tests for authentication, storage and PDF validation
```

## Local setup

Use Python 3.11 or 3.12 for the broadest compatibility with the ML/document dependencies.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

Copy `.env.example` to `.env` and add API keys for the selected providers. The example sets `APP_ENV=development`, which uses one local developer identity and bypasses login **only for local development**.

### Build the built-in medical corpus

Place medical reference PDFs that you have permission to use in `medical_data/`, then run:

```bash
python -m backend.process_medical_data
```

This creates `medical_chunks.jsonl`, the local Chroma index and the parent-document SQLite store. The generated corpus is local and is not committed. If it is absent, the app can still start with uploaded-document retrieval while built-in BM25 retrieval is disabled; run ingestion to build the complete corpus.

### Start the app

```bash
streamlit run frontend/app.py
```

## Configuration

| Variable | Purpose |
|---|---|
| `APP_ENV` | `development` bypasses login locally; other values require OIDC |
| `DEV_USER_ID` | Local developer identity |
| `CHAT_PROVIDER` / `CHAT_MODEL` | Main tool-calling model |
| `SUMMARY_PROVIDER` / `SUMMARY_MODEL` | Summary and query-expansion model |
| `EMBEDDING_MODEL` | Hugging Face embedding model |
| `NCBI_EMAIL` / `NCBI_API_KEY` | NCBI contact email and optional higher-rate API key |
| `MEDICAL_DB_PATH` | Upload metadata and thread ownership DB |
| `CHATBOT_CHECKPOINT_DB` | LangGraph checkpoint DB |
| `UPLOAD_DIR` | Private local PDF storage root |
| `MAX_UPLOAD_BYTES` | Per-PDF upload limit (default 25 MiB) |
| `MAX_PDF_PAGES` | Per-PDF page limit (default 500) |

Supported chat providers are `openai` and `groq`. Add the corresponding API key for each configured provider. PubMed search requires `NCBI_EMAIL`; the NCBI API key is optional. Keep the embedding model consistent with existing Chroma indexes; changing it requires rebuilding the indexes.

## Production authentication

The application fails closed outside local development. Set `APP_ENV=production` and configure Streamlit native OIDC authentication in your deployment platform's secrets manager. See `.streamlit/secrets.toml.example` and Streamlit's authentication documentation. Set `redirect_uri` to the deployed app URL ending in `/oauth2callback`, and register the same URL with the identity provider.

The app derives an internal owner ID from the OIDC issuer and subject, not email. Threads and uploaded documents are listed only for that owner. A thread is checked against its owner before graph execution. Never enable local-development mode on a public deployment.

Existing local conversations in `chatbot.db` are imported into the configured local developer account when running in development mode. Production does not guess ownership for old conversations; those records remain hidden until an explicit ownership migration is performed.

## Upload handling and deletion

PDF uploads are validated for filename/path safety, size, content type and PDF signature. PyMuPDF then checks that the file opens, is not password-protected, is within the page limit and contains extractable text. Scanned/image-only PDFs are rejected with a clear message because OCR is not enabled yet.

Uploaded PDFs are stored below a hashed owner directory and conversation directory. Metadata is reserved before indexing and marked ready only after parent and child records are written. Deletion removes the source PDF, Chroma child vectors, parent documents and metadata. Thread deletion also clears LangGraph checkpoint rows.

SQLite and local Chroma persistence are intended for local/single-instance use. A multi-instance deployment needs shared durable storage, server-side databases, retention controls and a security/privacy review.

## Tests

```bash
python -m pytest -q
```

The unit suite covers identity scoping, SQLite schema migration, thread/document ownership and PDF upload boundary validation. Integration tests against Chroma, the LLM providers and live external APIs are not part of this unit-test command.

## Safety and privacy

- Do not upload identifiable patient records or sensitive health information to this demo.
- Do not rely on generated answers for diagnosis, prescriptions or treatment decisions.
- Verify important information against the original journal, publisher or regulator source.
- Never commit `.env`, `.streamlit/secrets.toml`, local databases, vector stores, generated corpora or uploaded PDFs.
- Before a public multi-user launch, complete a security/privacy review, configure OIDC, move persistent storage off the app filesystem, and add rate limiting and retention controls.

## Disclaimer

This project is for educational and research purposes only. It is not intended to diagnose, treat, cure or prevent any disease and must not replace consultation with a qualified healthcare professional.
