# ParkKaro – Phased Database & Application Protection Plan

This plan defines the exact non-destructive security improvements proposed across **Phases 2–7**. **Nothing below has been executed yet.** Every database change requires your explicit approval.

---

## 1. Immediate Secret Rotation & Code Hygiene (Phase 2 / Pre-Deploy)
1. **Rotate Exposed Production Credentials:**
   - Because fallback `DATABASE_URL` (with DB password) and fallback `JWT_SECRET` were committed in [`backend/config.py`](backend/config.py) and its Git history, **reset the Supabase database password** in Supabase Dashboard and generate a fresh 64-char `JWT_SECRET` across `backend/.env` and Railway Variables.
2. **Remove Hardcoded Credential Fallbacks in Code:**
   - Update [`backend/config.py`](backend/config.py) so `DATABASE_URL` and `JWT_SECRET` are loaded strictly from environment variables (fail fast at startup if missing in production; never hardcode live passwords or keys).

---

## 2. Database Access Protection & Read-Only AI Role (Phase 2 — Proposed SQL)
Create a dedicated, non-privileged read-only PostgreSQL role for AI tools and read-only analytics:

```sql
-- Run ONLY after explicit user approval (replace placeholder password in Supabase SQL Editor)
CREATE ROLE parkkaro_ai_readonly WITH
    LOGIN
    PASSWORD 'REPLACE_WITH_STRONG_RANDOM_PASSWORD'
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION
    NOBYPASSRLS;

REVOKE ALL ON SCHEMA public FROM parkkaro_ai_readonly;
GRANT USAGE ON SCHEMA public TO parkkaro_ai_readonly;

-- Allow read-only inspection of non-PII catalog, operational & observability counts
GRANT SELECT ON TABLE
    public.parking_spots,
    public.parking_spots_staging,
    public.attendant_events,
    public.feedback_submissions,
    public.spatial_ref_sys
TO parkkaro_ai_readonly;

-- Explicitly exclude PII / secret tables: users (password_hash/OTPs), login_attempts, audit_logs, server_logs, active_bookings
REVOKE ALL ON TABLE
    public.users,
    public.login_attempts,
    public.audit_logs,
    public.server_logs,
    public.active_bookings
FROM parkkaro_ai_readonly;
```

### Revoke Excessive `TRUNCATE` Privileges & Harden Default ACLs + RLS (Phase 2 — Proposed SQL)
Since FastAPI connects via `postgres` (not PostgREST `anon`/`authenticated`), enabling RLS on `public` tables with explicit policies will **not break FastAPI**, while preventing any future PostgREST exposure:

```sql
-- 1. Remove dangerous TRUNCATE/TRIGGER/REFERENCES privileges from anon & authenticated
REVOKE TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE TRUNCATE, REFERENCES, TRIGGER ON TABLES FROM anon, authenticated;

-- 2. Enable RLS on all application tables
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.active_bookings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.attendant_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.feedback_submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.login_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.parking_spots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.parking_spots_staging ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.server_logs ENABLE ROW LEVEL SECURITY;

-- 3. Minimal safe RLS policies (FastAPI uses postgres/backend RBAC; browser anon stays locked down)
-- Allow read-only public PostgREST access ONLY to public parking catalog if ever enabled via GRANT SELECT:
CREATE POLICY "parking_spots_public_read" ON public.parking_spots
    FOR SELECT TO anon, authenticated
    USING (true);

-- Explicitly deny all direct PostgREST access to private/PII/staging tables (default-deny when RLS is ON and no policy exists, plus explicit service_role server-only note).
```

> **Impact & Risk Assessment:**
> - Because `backend/static/*` and `frontend/src/*` ONLY use Supabase Auth for Google OAuth (never PostgREST table queries) and all app queries go through FastAPI (`postgres` role), enabling RLS and revoking `TRUNCATE` from `anon`/`authenticated` has **zero breaking impact** on ParkKaro.
> - **Warning:** Rotating the `postgres` DB password **will** temporarily disconnect Railway/local apps until `DATABASE_URL` is updated in Railway Variables & `backend/.env` simultaneously.

---

## 3. Application Endpoint Protection (Phase 2/3)
1. Protect `POST /api/spots` in [`backend/routers/spots.py`](backend/routers/spots.py) with `Depends(require_role("developer"))` so anonymous users cannot insert spots.
2. Protect `GET /api/feedback` in [`backend/routers/feedback.py`](backend/routers/feedback.py) with `Depends(require_role("developer"))` so user emails (`sender_email`) are not publicly listed.
3. Optional: Add lightweight rate-limiting on `POST /api/feedback`.

---

## 4. Backup, Migration Workflow, GitHub & Docker Roadmap (Phases 3–6)
- **Phase 3 (Backup & Restore):** Install PostgreSQL 15+ client tools (`pg_dump` / `psql`) or use Docker `postgres:15-alpine` for schema+data dumps stored **outside the repo** (e.g. encrypted local/off-site folder), with dry-run restore verification into an isolated local PostgreSQL test DB (never production).
- **Phase 4 (Migration Approval Workflow):** Formalize `MIGRATION_APPROVAL_WORKFLOW.md`, `DATABASE_MIGRATION_CHECKLIST.md`, `ROLLBACK_PLAN.md` requiring staging + backup + FK/booking verification + explicit user approval.
- **Phase 5 (GitHub Protection):** Enable GitHub Branch Protection rules on `main` (require PR reviews, disallow force-push, enable Secret Scanning & Push Protection in GitHub Settings).
- **Phase 6 (Docker Security):** Sync root `requirements.txt` with `backend/requirements.txt`, add `HEALTHCHECK` & non-root container user in `Dockerfile`, verify zero embedded secrets.
