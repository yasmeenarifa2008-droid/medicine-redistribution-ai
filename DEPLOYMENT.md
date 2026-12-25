# MedConnect Production Deployment Guide (Free-Only: Neon + Render + Vercel)

> **Important:** Local development uses **SQLite** (`sqlite:///./medicine.db`). Localhost SQLite is **not** shared across laptops. Production uses **one Neon PostgreSQL database (`neondb`)**, **one single-instance Render FastAPI backend**, and **one Vercel React/Vite frontend**. No paid storage, persistent disk, Redis, or WAF services are required in this release.

---

## 1. Local Development Setup
```powershell
# Terminal 1 — Backend (from repo root)
cd backend
..\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Frontend (from repo root)
cd frontend
npm.cmd run dev
```

---

## 2. Database Operations (Neon PostgreSQL `neondb.public`)
- **Runtime (Render):** Use Neon's **POOLED** connection string (`-pooler` hostname, database `neondb`) as `DATABASE_URL`. Keep `AUTO_CREATE_TABLES=false`, `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5`, `DB_POOL_RECYCLE_SECONDS=300`, `DB_CONNECT_TIMEOUT=15`.
- **Migrations (manual only — never auto-run on Render startup):**
  Keep `TARGET_DATABASE_URL` **off** the Render runtime service. Run explicit migrations locally using Neon's **DIRECT** (non-pooler) connection string:
  ```powershell
  cd backend
  $env:TARGET_DATABASE_URL = "<your-neon-direct-url-for-neondb>"
  ..\venv\Scripts\python.exe -m alembic current
  ..\venv\Scripts\python.exe -m alembic upgrade head
  Remove-Item Env:TARGET_DATABASE_URL -ErrorAction SilentlyContinue
  ```
- **SSL:** `app/database.py` automatically normalizes `postgres://` / `postgresql://` → `postgresql+psycopg://` and enforces `sslmode=require` on remote PostgreSQL hosts.
- **Backup & Restore:**
  - Use Neon **branching / point-in-time restore** (confirm retention window on your Neon plan).
  - Logical backup: `pg_dump "$TARGET_DATABASE_URL" > medconnect_backup.sql` (store outside Git).
  - Keep local SQLite backups under `backend/backups/` (gitignored).

---

## 3. Render Backend Deployment Checklist
- Blueprint file: [render.yaml](render.yaml)
- **Root Directory:** `backend`
- **Runtime:** Python (`3.12.10` configured in `render.yaml`)
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (single instance, no `--forwarded-allow-ips='*'`)
- **Health Check Path:** `/health` (public, returns strictly `{"status":"healthy"}`)
- **Non-secret env vars (set in `render.yaml`):**
  - `PYTHON_VERSION=3.12.10`
  - `ENV=production`
  - `ENABLE_HSTS=true`
  - `ENABLE_API_DOCS=false` (`/docs`, `/redoc`, `/openapi.json` disabled by default in production; toggle `true` temporarily only when debugging)
  - `AUTO_CREATE_TABLES=false`
  - `RUN_ADMIN_BOOTSTRAP=false` (disabled by default in production; preserves existing admins)
  - `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5`, `DB_POOL_RECYCLE_SECONDS=300`, `DB_CONNECT_TIMEOUT=15`
  - `GEMINI_MODEL=gemini-3.5-flash-lite`
  - `AI_RATE_LIMIT_PER_MINUTE=20`, `LOGIN_RATE_LIMIT_PER_MINUTE=30`, `MAX_IMPORT_SIZE_MB=25`
  - `ADMIN_DISPLAY_NAME=MedConnect Administrator`
- **Secrets to enter manually in Render Dashboard (`sync: false`):**
  - `DATABASE_URL` — Neon **POOLED** `neondb` runtime URL (`sslmode=require`)
  - `GEMINI_API_KEY` — backend-only Google Gemini API key
  - `CORS_ORIGINS` — exact production frontend origin (e.g., `https://<your-project>.vercel.app`, **no trailing slash, no `*`**)
  - `ADMIN_API_KEY` — random 32+ char secret (`python -c "import secrets; print(secrets.token_urlsafe(32))"`)
  - `ADMIN_EMAIL` / `ADMIN_PASSWORD` — **leave BOTH blank** because the production administrator already exists in `neondb` (only set with `RUN_ADMIN_BOOTSTRAP=true` for an initial empty deployment; password must be 12+ chars and never overwrites existing accounts)
- **Certificate Uploads:** Certificate file uploads and downloads are **not supported in this release** (removed to stay strictly free-only with no persistent disk or paid object storage). Existing database tables and records are preserved untouched. Platform administrators perform organization verification manually using profile, contact, address, and coordinate details.

---

## 4. Vercel Frontend Deployment Checklist
- Config file: [frontend/vercel.json](frontend/vercel.json) (SPA rewrite `/(.*) -> /index.html` + security headers)
- **Root Directory:** `frontend`
- **Framework Preset:** `Vite`
- **Install Command:** `npm install`
- **Build Command:** `npm run build`
- **Output Directory:** `dist`
- **Public Environment Variable (`VITE_*` variables are PUBLIC — never put secrets here!):**
  - `VITE_API_BASE_URL` = `https://<your-render-service>.onrender.com` (no trailing slash)

---

## 5. Operational Readiness, Proxy & Rate-Limit Limitations
- **Security Headers:** FastAPI adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, and `Strict-Transport-Security` when `ENV=production` or `ENABLE_HSTS=true`.
- **Single-Instance Rate Limits & Proxy Notes:**
  - Gemini AI (`AI_RATE_LIMIT_PER_MINUTE=20`) and login endpoints (`LOGIN_RATE_LIMIT_PER_MINUTE=30`) use **in-process** sliding-window limiters.
  - Rate-limit counters **reset on restart/redeploy** and are **not shared across multiple instances**.
  - Do **not** blindly pass `--forwarded-allow-ips='*'` to Uvicorn; arbitrary client-supplied `X-Forwarded-For` headers must not be trusted. Login limiters key on `(client_ip, normalized_email)` so one user does not lock out another even behind a shared proxy IP.
  - **Future scaling requirement:** Move to distributed rate limiting (e.g., Redis or edge/WAF rate limiting) before scaling horizontally past a single instance.
- **Logging Hygiene:** Never log `DATABASE_URL`, `TARGET_DATABASE_URL`, `GEMINI_API_KEY`, bearer tokens, password hashes, or full request bodies.
- **Rollback Procedure:**
  - **Render:** Roll back to previous deploy in Render Dashboard → *Deploys*.
  - **Vercel:** Promote previous deployment in Vercel Dashboard → *Deployments*.
  - **Neon:** Restore to a pre-change Neon branch/timestamp before running destructive migrations.

---

## 6. Dataset Attribution
See [datasets/ATTRIBUTION.md](datasets/ATTRIBUTION.md) for `ahruf/DrugFormDB` / `VidyaGude/DrugFormDB` attribution, MIT license notes, and non-clinical limitations.
