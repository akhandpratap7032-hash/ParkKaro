# ParkKaro – Production Readiness Checklist

## Database & Access Protection
- [x] RLS enabled on all 9 application tables (`users`, `active_bookings`, `attendant_events`, `audit_logs`, `feedback_submissions`, `login_attempts`, `parking_spots`, `parking_spots_staging`, `server_logs`)
- [x] `TRUNCATE`, `REFERENCES`, `TRIGGER` revoked from `anon` & `authenticated` (+ `ALTER DEFAULT PRIVILEGES`)
- [x] `parkkaro_ai_readonly` created (`NOBYPASSRLS`) and verified read-only on non-PII tables only
- [x] **698** verified spots in `public.parking_spots` with `0` invalid PostGIS geometries and `0` orphaned `active_bookings` / `attendant_events`

## Application & API Security
- [x] Hardcoded `DATABASE_URL` password fallback removed from `backend/config.py`
- [x] Hardcoded static `JWT_SECRET` fallback removed from `backend/config.py` & `backend/auth/security.py`
- [x] `POST /api/spots` and `GET /api/feedback` restricted to `developer` role (`401` when unauthenticated)
- [x] Booking concurrency (`SELECT ... FOR UPDATE`), Guard Portal allowlist, and HttpOnly JWT cookies verified

## Pending Owner Actions (Manual)
- [ ] **Rotate Supabase `postgres` password & `JWT_SECRET`** across Supabase Dashboard, Railway Variables, and `backend/.env`
- [ ] **Install `pg_dump` / PostgreSQL client tools** and complete one isolated test restore per [`RESTORE_TEST_PLAN.md`](RESTORE_TEST_PLAN.md) (`NOT VERIFIED` yet)
- [ ] **Enable GitHub Branch Protection + Secret Scanning** on `main` (per [`GITHUB_PROTECTION_CHECKLIST.md`](GITHUB_PROTECTION_CHECKLIST.md))
- [ ] **Verify Docker build/healthcheck** once Docker Desktop daemon is running (per [`DOCKER_SECURITY_CHECKLIST.md`](DOCKER_SECURITY_CHECKLIST.md))
- [ ] **Approve final Phase 2–7 Git commit & push** to `origin/main` and `akhand/main`
