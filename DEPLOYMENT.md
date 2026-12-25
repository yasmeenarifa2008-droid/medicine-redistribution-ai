# MedConnect Deployment & Multi-Device Operations Guide

## Why Localhost SQLite Is NOT Shared Across Laptops
Running `uvicorn` with `sqlite:///./medicine.db` on Laptop A and another instance on Laptop B creates two separate databases. Organizations will **not** see each other's requests or offers.

To coordinate across different laptops and devices, deploy **one shared FastAPI backend + one shared PostgreSQL database**.

## 1. Local Development Setup (Single Machine)
```powershell
# Terminal 1 — Backend
cd backend
..\venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Frontend
cd frontend
npm.cmd run dev
```

## 2. Production / Shared Multi-Device Setup (Docker + PostgreSQL)
1. Set secrets in your server environment (never commit real secrets to Git):
   - `POSTGRES_PASSWORD` (strong random value)
   - `ADMIN_API_KEY` (`python -c "import secrets; print(secrets.token_urlsafe(32))"`)
   - `ADMIN_EMAIL` & `ADMIN_PASSWORD` (12+ chars)
   - `GEMINI_API_KEY` (your Google Gemini key — backend only!)
   - `CORS_ORIGINS` (e.g. `https://app.yourdomain.org`)
   - `VITE_API_BASE_URL` (e.g. `https://api.yourdomain.org`)
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
3. Verify health: `GET http://<server>:8000/health`

## 3. Environment Variables Reference
See [backend/.env.example](backend/.env.example) and [frontend/.env.example](frontend/.env.example).

## 4. Database Backups & Safe Restore
- **SQLite (dev):** Copy `backend/medicine.db` to a timestamped `.db` backup before migrations.
- **PostgreSQL (prod):**
  ```bash
  # Backup
  docker compose exec db pg_dump -U medconnect medconnect > backup_$(date +%Y%m%d_%H%M).sql
  # Restore
  cat backup_file.sql | docker compose exec -T db psql -U medconnect medconnect
  ```

## 5. Gemini API Configuration
Add your key locally to `backend/.env`:
```env
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```
Restart the backend. Check `GET /api/ai/status` (authenticated) — it returns `configured: true` without exposing the key. If omitted, MedConnect uses its built-in rule-based help fallback.
