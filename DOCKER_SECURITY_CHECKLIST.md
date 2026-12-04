# ParkKaro – Docker Security Checklist

## Container & Secret Hygiene
- [x] **`.dockerignore` verified:** Excludes `.git/`, `.env`, `.env.*`, `backend/.env`, `backend/.env.*`, `**/node_modules/`, `**/.next/`, `*.log` so secrets are never baked into image layers
- [x] **Secrets via runtime environment variables only:** Pass `--env-file backend/.env` or Railway platform variables at container runtime; never use `ENV DATABASE_URL=...` or `COPY backend/.env` in `Dockerfile`
- [x] **No destructive volume cleanup:** Never run `docker compose down -v` or delete named PostgreSQL/data volumes
- [ ] **Dockerfile alignment & hardening (Pending Docker Desktop start & review):**
  - Align root `requirements.txt` with `backend/requirements.txt` (includes pinned `fastapi==0.165.1`, `opentelemetry-api==1.45.3`, `scikit-learn==1.5.2`)
  - Add a container `HEALTHCHECK` calling `http://127.0.0.1:${PORT:-8000}/api/health`
  - Switch runtime `USER` in `Dockerfile` to a non-root user
- [ ] **Production image build & run verification:** Currently `NOT VERIFIED` (Docker Desktop daemon offline; image build/deploy requires explicit owner approval)
