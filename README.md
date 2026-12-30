# MedAssist Research

An evidence-oriented medical literature and document research assistant built with **React, FastAPI, LangGraph, hybrid retrieval, Chroma, PubMed and OpenFDA**.

It is an educational research tool, **not** a medical device and not a substitute for clinical judgement, diagnosis or treatment.

## Application features

- React 19 + TypeScript + Vite workspace.
- Email/password registration, sign-in, session restoration and sign-out.
- HTTP-only session cookies with revocable server-side sessions.
- Owner-scoped conversations and uploaded medical documents.
- LangGraph chat streaming over Server-Sent Events.
- PDF upload, indexing status, document management and conversation deletion.
- Parent/child retrieval, dense Chroma search, BM25, multi-query expansion and cross-encoder reranking.
- Deterministic intent routing: greetings, contextual follow-ups and clearly non-medical software/general-knowledge tasks bypass RAG; biomedical evidence, clinical trials, comparisons and guideline questions use dedicated routes. Ambiguous medical/evidence wording is routed conservatively.
- ClinicalTrials.gov API v2 search with NCT-linked source references.
- Docling-first PDF extraction with PyMuPDF fallback.
- Structured source IDs and per-claim citation screening: every factual sentence/table row must cite an available source, and cited source text must pass a conservative lexical-overlap and numeric-consistency check. This is a deterministic plausibility screen, not semantic entailment or clinical fact verification. Unsupported answers abstain.
- Structured paper comparisons covering study design, population, intervention/exposure, comparator, outcomes, findings and limitations; unavailable details remain “Not reported”.
- Versioned guideline catalogue with publication/update/review dates, jurisdiction, lifecycle status and explicit supersession links. Only verified-current guideline documents are eligible for guideline-only retrieval.
- PubMed biomedical literature search and OpenFDA drug-label lookup.
- Responsive layout with a dedicated research-context panel.

## Architecture

```text
React + TypeScript (frontend/)
  |  HTTP-only session cookie + JSON/SSE
  v
FastAPI (backend/api.py)
  |-- Account registration / login / session validation
  |-- Owner-scoped threads and document routes
  |-- Chat stream
  v
LangGraph (backend/chatbot.py)
  |-- Local medical RAG
  |-- Thread-specific uploaded PDF RAG
  |-- PubMed tool
  |-- OpenFDA tool
  v
Chroma + SQLStore + SQLite
```

## Repository layout

```text
backend/
  api.py                   # FastAPI endpoints consumed by React
  api_auth.py              # Password hashing and revocable signed sessions
  api_main.py              # Uvicorn ASGI entry point
  auth.py                  # Existing OIDC identity helper
  chatbot.py               # LangGraph graph and SQLite checkpointing
  database.py              # SQLite migrations, users, sessions, threads and documents
  document_security.py     # PDF filename, size, MIME and signature checks
  llms.py                  # Environment-driven LLM and embedding setup
  process_medical_data.py  # Build the trusted local reference corpus
  process_uploaded_docs.py # Validated upload, indexing and deletion
  retrieval.py             # Hybrid and parent-document retrieval
  query_router.py          # Conditional retrieval intent classifier
  paper_comparison.py      # Structured study-level comparison extraction
  citations.py             # Source IDs and per-claim citation screening
  guidelines.py            # Catalogue validation, versions and supersession
  clinical_trials.py       # ClinicalTrials.gov API v2 search
  docling_extractor.py     # Docling-first PDF extraction
  vector_store.py          # Persistent Chroma collections
frontend/
  src/
    components/
      AuthPage.tsx          # Sign-in and account-creation pages
      Workspace.tsx         # Responsive chat and document workspace
    api.ts                  # Typed FastAPI client and SSE transport
    AuthContext.tsx         # Session-aware React authentication state
    App.tsx                 # Client-side routes
    styles.css              # Design system and responsive styles
  index.html
  package.json
  vite.config.ts
  vercel.json
tools/
  openfda_tool.py
  pumed_tool.py
tests/
  test_api_auth.py
  test_api_routes.py
  test_auth.py
  test_database.py
  test_document_security.py
```

## Local setup

Use Python 3.11 or 3.12. Vite 8 and the current React toolchain require a recent Node.js release (20.19+ or 22.12+).

### 1. Configure the backend

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Add your provider keys to `.env`. Docling model assets download on first PDF conversion and may take several minutes on a CPU-only laptop. Set `MEDASSIST_PDF_EXTRACTOR=pymupdf` to use the lighter legacy parser, or `DOCLING_STRICT=true` to fail rather than falling back. The example configures `APP_ENV=development` and the local frontend origin. The API uses a local-only fallback session secret when `AUTH_SECRET` is blank in development; set a unique random secret of at least 32 characters for any non-local deployment.

To index a curated guideline, obtain the PDF from its publisher, check its licence and current version, place it under `medical_data/` using the exact filename in `guidelines/catalog.json`, then rebuild the corpus. The repository does not redistribute guideline PDFs.

Build the built-in medical corpus from permitted source PDFs:

```powershell
python -m backend.process_medical_data
```

Put PDFs in `medical_data/` first. The command creates the local Chroma index, parent-document SQLite store and `medical_chunks.jsonl`. This corpus and its generated indexes are not committed.

Start FastAPI:

```powershell
uvicorn backend.api_main:app --reload --host 0.0.0.0 --port 8000
```

API health check: `http://localhost:8000/health`

### Optional: Run the API in Docker with persistent storage

The repository includes `Dockerfile.api` and `docker-compose.yml`. After creating `.env`, run:

```powershell
docker compose up --build -d
docker compose exec api python -m backend.process_medical_data
```

The second command builds the built-in reference corpus inside the container. SQLite files, uploaded PDFs, Chroma indexes, the generated BM25 corpus and downloaded embedding-model cache live on the named `medassist-data` volume and survive container restarts. Do not run the corpus rebuild on every restart; run it when you add or replace reference PDFs.

Stop the local API with `docker compose down`. The named volume is retained; `docker compose down -v` deletes it and all persisted application data.

### 2. Start the React frontend

In another terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open `http://localhost:5173`.

The Vite development server proxies `/api` and `/health` to `http://localhost:8000`. To change the backend address, set `API_PROXY_TARGET` before running Vite.

## Backend configuration

| Variable | Purpose |
|---|---|
| `APP_ENV` | Use `development` only on localhost; production requires an explicit secret |
| `AUTH_SECRET` | HMAC session-signing secret, 32+ characters |
| `FRONTEND_ORIGINS` | Exact comma-separated browser origins permitted by CORS and the mutation Origin check |
| `COOKIE_SECURE` | Set `true` with HTTPS |
| `COOKIE_SAMESITE` | Use `none` for cross-site frontend/API hosting; requires HTTPS |
| `COOKIE_DOMAIN` | Optional shared cookie domain |
| `CHAT_PROVIDER` / `CHAT_MODEL` | Main tool-calling model |
| `SUMMARY_PROVIDER` / `SUMMARY_MODEL` | Summary and query-expansion model |
| `EMBEDDING_MODEL` | Hugging Face embedding model |
| `NCBI_EMAIL` / `NCBI_API_KEY` | NCBI contact email and optional API key |
| `MEDICAL_DB_PATH` | User, session, thread and document metadata database |
| `CHATBOT_CHECKPOINT_DB` | LangGraph checkpoint database |
| `UPLOAD_DIR` | Private local PDF storage root |
| `MAX_UPLOAD_BYTES` | Per-PDF upload limit (default 25 MiB) |
| `MAX_PDF_PAGES` | Per-PDF page limit (default 500) |
| `MAX_UPLOAD_FILES` | Number of PDFs allowed per request (default 5) |
| `MAX_TOTAL_UPLOAD_BYTES` | Combined upload limit (default 50 MiB) |
| `MAX_UPLOAD_FILES` | Number of PDFs accepted in one request (default 5) |
| `MAX_TOTAL_UPLOAD_BYTES` | Aggregate request upload limit (default 50 MiB) |
| `MEDICAL_VECTOR_DIR` / `UPLOADED_VECTOR_DIR` | Persistent Chroma collection directories |
| `MEDICAL_PARENTS_DB_URL` / `UPLOADED_PARENTS_DB_URL` | Parent-document SQLStore database URLs |
| `MEDICAL_CHUNKS_PATH` | Generated JSONL corpus used by BM25 |
| `GUIDELINE_CATALOG_PATH` | Versioned guideline allow-list (default `guidelines/catalog.json`) |
| `MEDASSIST_PDF_EXTRACTOR` | `docling` (default) or `pymupdf` |
| `DOCLING_STRICT` | Fail upload on Docling failure instead of falling back when `true` |

Supported model providers are `openai` and `groq`. Configure the matching API key. PubMed search requires `NCBI_EMAIL`; the NCBI API key is optional. Keep the embedding model consistent with existing Chroma indexes; changing it requires rebuilding the indexes. Guideline catalogue entries start at `review_required`; a maintainer must verify the publisher's current version and set `status` to `current` with `last_verified_on` before the guideline-only retriever will use it. For supersession, create a new entry and record the old ID in `supersedes`.

## Authentication and security notes

The React API offers email/password registration and sign-in. Passwords are stored as salted PBKDF2-SHA256 hashes; the API issues signed, revocable 12-hour session cookies with the `HttpOnly` attribute. The browser does not store a session token in localStorage. Every conversation and uploaded-document operation is checked against the authenticated user's internal owner ID.

The API requires an exact allowed `Origin` for state-changing browser requests in addition to credentialed CORS. Set `FRONTEND_ORIGINS` to the exact deployed frontend origin(s), without a wildcard. For a separate frontend and API domain, use HTTPS with `COOKIE_SECURE=true` and `COOKIE_SAMESITE=none`. A same-site custom domain or reverse proxy is preferable because browsers may restrict third-party cookies.

The current account system does not send email verification or password-reset messages. Add those, rate limiting and a managed identity provider before accepting public users. Do not treat this demo authentication as audited production identity infrastructure.

## Existing local data from the Streamlit version

The previous Streamlit prototype used a shared local-development identity. The React version creates a separate owner ID for every registered account. Existing local conversation checkpoints and uploaded PDFs are therefore **not automatically assigned to a new React account**; they remain in the old local storage but are hidden from new accounts. This avoids exposing one developer's old documents to whichever user registers first. The built-in trusted medical corpus and its indexes can still be reused when their embedding model and storage paths match. Before migrating old uploads, explicitly verify ownership and re-index their vectors with the destination account's owner metadata.

## Deploying the frontend

Build a static bundle:

```bash
cd frontend
npm install
npm run build
```

Deploy `frontend/dist` to Vercel, Netlify or Cloudflare Pages. The Vercel SPA rewrite is included in `frontend/vercel.json`. Set `VITE_API_URL` to the FastAPI public origin if the API is hosted separately. See [frontend/README.md](frontend/README.md) for hosting configuration.

The FastAPI service can be deployed separately to a Python container host using `Dockerfile.api`. Configure the required secrets and exact frontend origin, and attach a durable disk/volume at `/var/lib/medassist` (or override the configured storage paths). Its SQLite databases, Chroma directories, uploaded PDFs, BM25 corpus and Hugging Face model cache must be placed on durable persistent storage. A multi-instance deployment needs shared storage/database services and a migration to PostgreSQL-backed metadata/checkpoints and object storage.

## Tests and checks

Backend unit tests:

```bash
python -m pytest -q
```

React typecheck and production build:

```bash
cd frontend
npm install
npm run build
```

GitHub Actions runs backend unit and route tests on Python 3.11/3.12 (including session handling and ownership checks) and runs the React TypeScript check plus production Vite build on frontend changes.

## Safety and privacy

- Do not upload identifiable patient records or sensitive health information to this demo.
- Do not rely on generated answers for diagnosis, prescriptions or treatment decisions.
- Verify important information against the original journal, publisher or regulator source.
- Never commit `.env`, local databases, vector stores, generated corpora or uploaded PDFs.
- Before a public multi-user launch, complete a security/privacy review, configure durable storage, add email verification and password reset, and add rate limits and retention controls.

## Disclaimer

This project is for educational and research purposes only. It is not intended to diagnose, treat, cure or prevent any disease and must not replace consultation with a qualified healthcare professional.
