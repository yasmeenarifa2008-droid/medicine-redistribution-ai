# MedConnect Production Deployment Guide (Neon + Render + Vercel)

> **Important:** Local development uses **SQLite** (`sqlite:///./medicine.db`). Localhost SQLite is **not** shared across laptops. Production uses **one Neon PostgreSQL database**, **one Render FastAPI backend**, and **one Vercel React/Vite frontend**.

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
- **Runtime (Render):** Use Neon's **POOLED** connection string (`-pooler` hostname) as `DATABASE_URL`. Keep `AUTO_CREATE_TABLES=false`, `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5`, `DB_POOL_RECYCLE_SECONDS=300`, `DB_CONNECT_TIMEOUT=15`.
- **Migrations (manual only — never auto-run on Render startup):**
  Use Neon's **DIRECT** (non-pooler) connection string as `TARGET_DATABASE_URL`:
  ```powershell
  cd backend
  $env:TARGET_DATABASE_URL = "<your-neon-direct-url>"
  ..\venv\Scripts\python.exe -m alembic upgrade head
  ```
- **SSL:** `app/database.py` automatically normalizes `postgres://` / `postgresql://` → `postgresql+psycopg://` and enforces `sslmode=require` on remote PostgreSQL hosts.
- **Backup & Restore:**
  - Use Neon **branching / point-in-time restore** (confirm retention plan in your Neon dashboard before cutover).
  - For logical backups from a machine with PostgreSQL client tools: `pg_dump "$TARGET_DATABASE_URL" > medconnect_backup.sql`.
  - Keep local SQLite backups under `backend/backups/` (gitignored).

---

## 3. Render Backend Deployment Checklist
- Blueprint file: [render.yaml](render.yaml)
- **Root Directory:** `backend`
- **Runtime:** Python (`3.12.10` configured in `render.yaml`)
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path:** `/health` (public, returns strictly `{"status":"healthy"}` with no sensitive metadata)
- **Secrets to enter manually in Render Dashboard (`sync: false`):**
  - `DATABASE_URL` — Neon **POOLED** runtime URL (`sslmode=require`)
  - `GEMINI_API_KEY` — backend-only Google Gemini API key
  - `CORS_ORIGINS` — exact production frontend origin (e.g., `https://<your-project>.vercel.app`, **no trailing slash, no `*`**)
  - `ADMIN_API_KEY` — random 32+ char secret (`python -c "import secrets; print(secrets.token_urlsafe(32))"`)
  - `ADMIN_EMAIL` / `ADMIN_PASSWORD` (12+ chars)
- **Storage Note:** Render web-service disks are ephemeral unless a Persistent Disk is attached. For durable certificate uploads in production, attach a Render Disk and point `PRIVATE_UPLOAD_DIR` to its mount path (or migrate certificate blobs to object storage).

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

## 5. Operational Readiness, Monitoring & Rollback
- **Security Headers:** FastAPI adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, and `Strict-Transport-Security` when `ENV=production` or `ENABLE_HSTS=true`.
- **Rate Limits:** Gemini AI (`AI_RATE_LIMIT_PER_MINUTE=20`) and login endpoints (`LOGIN_RATE_LIMIT_PER_MINUTE=30`) use in-process sliding-window limiters. *(Note: for multi-worker/multi-instance scaling, back these with Redis or edge WAF limits.)*
- **Logging Hygiene:** Never log `DATABASE_URL`, `TARGET_DATABASE_URL`, `GEMINI_API_KEY`, bearer tokens, password hashes, or full request bodies.
- **Uptime Monitoring:** Configure an external monitor (e.g., UptimeRobot / Render alerts) polling `GET /health` every 1–5 minutes (not yet configured externally).
- **Rollback Procedure:**
  - **Render:** Roll back to previous deploy in Render Dashboard → *Deploys*.
  - **Vercel:** Promote previous deployment in Vercel Dashboard → *Deployments*.
  - **Neon:** Restore to a pre-change Neon branch/timestamp before running destructive migrations.

---

## 6. Dataset Attribution
See [datasets/ATTRIBUTION.md](datasets/ATTRIBUTION.md) for `ahruf/DrugFormDB` / `VidyaGude/DrugFormDB` attribution, MIT license notes, and non-clinical limitations.
