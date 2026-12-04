# ParkKaro – Docker & Deployment Configuration

## 1. Existing Container Setup
- Root container definition: [`Dockerfile`](Dockerfile) (`python:3.11-slim`, `WORKDIR /app`, installs `requirements.txt`, starts `uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}`).
- Docker ignore exclusions: [`.dockerignore`](.dockerignore) excludes `.git/`, `.env`, `.env.*`, `backend/.env`, `backend/.env.*`, `**/node_modules/`, `**/.next/`, `**/__pycache__/`, `.venv/`, `*.log`.
- No `docker-compose.yml` / `compose.yaml` is currently used; deployment platforms ([`railway.json`](railway.json), [`nixpacks.toml`](nixpacks.toml), [`Procfile`](Procfile), [`render.yaml`](render.yaml)) run the FastAPI + static UI entrypoint via `uvicorn main:app`.

## 2. Build & Run Locally (Requires Docker Desktop Running)
```bash
docker build -t parkkaro-app:latest .
docker run --rm -p 8000:8000 --env-file backend/.env parkkaro-app:latest
```
> **Security Note:** Never bake `backend/.env` or database credentials into an image layer. Always pass secrets at runtime via `--env-file` or platform environment variables.

## 3. Required Environment Variables (Values Not Included)
See [`backend/.env.example`](backend/.env.example) for the complete template:
- `DATABASE_URL` — Supabase PostgreSQL/PostGIS connection URI
- `JWT_SECRET`, `JWT_EXPIRE_MINUTES`, `COOKIE_SECURE`, `COOKIE_SAMESITE`
- `CORS_ORIGINS`
- `LOGIN_RATE_LIMIT_MAX`, `LOGIN_RATE_LIMIT_WINDOW_SEC`
- `MAIL_FROM`, `SMTP_*` / `BREVO_API_KEY` / `RESEND_API_KEY` / `EMAIL_WEBHOOK_URL`
- Optional SMS OTP: `TWILIO_*` / `FAST2SMS_API_KEY` / `SMS_WEBHOOK_URL`
- Optional Google OAuth: `SUPABASE_URL`, `SUPABASE_ANON_KEY`
- `GUARD_PORTAL_ALLOWED_EMAILS`

## 4. Verification Status (2026-12-05)
- Local Docker image build & container verification: **NOT VERIFIED** (skipped per user approval; Docker Desktop Engine daemon was not running on the host during release).
