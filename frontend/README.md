# MedAssist Research — React frontend

The frontend is a React 19 + TypeScript + Vite 8 single-page application. It consumes the FastAPI service in `backend/api.py`.

## Local development

1. Start the API from the repository root:

   ```bash
   python -m pip install -r requirements-dev.txt
   uvicorn backend.api_main:app --reload --host 0.0.0.0 --port 8000
   ```

   Or run it in Docker with persistent local storage:

   ```bash
   docker compose up --build -d
   docker compose exec api python -m backend.process_medical_data
   ```

   The corpus command is a one-time build (repeat it only when the reference PDFs change). The named Docker volume stores SQLite databases, uploads, Chroma indexes, BM25 JSONL and the Hugging Face cache. Do not use `docker compose down -v` unless you intend to delete that data.

2. In a second terminal:

   ```bash
   cd frontend
   npm install
   copy .env.example .env
   npm run dev
   ```

3. Open `http://localhost:5173`.

Vite proxies `/api` and `/health` to `http://localhost:8000` by default. Set `API_PROXY_TARGET` to change the local API address.

## Production build

```bash
cd frontend
npm install
npm run build
npm run preview
```

The output is in `frontend/dist`. Deploy this directory as a static SPA on Vercel, Netlify, Cloudflare Pages or another static host. Configure the project root as `frontend` and set `VITE_API_URL` to the public FastAPI origin. The Vercel rewrite config is included in `vercel.json`.

## Required API environment

Set the following on the FastAPI host:

- `APP_ENV=production`
- `AUTH_SECRET`: a unique random secret of at least 32 characters.
- `FRONTEND_ORIGINS`: comma-separated exact frontend origins, e.g. `https://your-app.vercel.app`.
- `COOKIE_SECURE=true`
- `COOKIE_SAMESITE=none` for a frontend and API on different sites; both must use HTTPS.
- `COOKIE_DOMAIN` only when the deployment architecture has a shared parent domain.

The browser uses an HTTP-only session cookie and includes credentials in API calls. Never store the session token in localStorage. The API also verifies the browser Origin for state-changing requests.

When using separate frontend and API domains, browser third-party-cookie restrictions can affect cookie delivery. A same-site custom domain or reverse proxy is preferable for production.

## Features

- Login and account creation.
- Session restoration and sign out.
- Private conversation list and conversation deletion.
- Server-sent-event chat streaming from LangGraph.
- PDF upload, indexing state, and document deletion.
- Responsive workspace with source and privacy panels.
- Markdown and GFM table rendering in assistant responses.
- API connectivity status and upload progress feedback.

The upload API accepts at most 5 PDFs per request, 25 MB per PDF and 50 MB combined. The PDF parser currently requires selectable text; scanned/image-only documents need OCR before they can be indexed.

This project currently provides email/password accounts without email verification or password-reset email delivery. Add those before accepting public users. The service is an educational research tool, not a clinical system; do not upload identifiable patient records.
