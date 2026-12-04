# ParkKaro – Phase 1 Security Audit Report (Read-Only)

**Audit Date:** 2026-12-05
**Scope:** Supabase PostgreSQL/PostGIS (`aws-1-ap-southeast-1.pooler.supabase.com:6543/postgres`), FastAPI backend (`backend/`), Next.js frontend (`frontend/`), GitHub repositories, and Docker configuration.
**Mode:** Strictly Read-Only (zero database writes, zero permission changes, zero secret values exposed).

---

## 1. Executive Summary
ParkKaro's application authentication and role-based access control (RBAC) layer in FastAPI (`bcrypt` password hashing, `HS256` `HttpOnly` JWT cookies, DB-backed rate limiting, `require_role`, `require_guard_access`, and booking row-locks) is well-structured, **but the underlying Supabase database layer and configuration defaults currently have critical gaps** that must be fixed via approval-gated phases:

1. **CRITICAL — Hardcoded Production Secrets in `backend/config.py`:** Default fallback `DATABASE_URL` (containing a live PostgreSQL password) and default fallback `JWT_SECRET` are committed in source code ([`backend/config.py`](backend/config.py)).
2. **CRITICAL — Row Level Security (RLS) Disabled on 10 of 12 `public` Tables:** `users`, `active_bookings`, `attendant_events`, `audit_logs`, `feedback_submissions`, `login_attempts`, `parking_spots`, `parking_spots_staging`, `server_logs`, and `spatial_ref_sys` have `relrowsecurity = false`.
3. **CRITICAL — Unauthenticated Public Write & Feedback Read Endpoints:**
   - `POST /api/spots` ([`backend/routers/spots.py`](backend/routers/spots.py)) accepts unauthenticated `INSERT` requests into `public.parking_spots` from anyone on the internet.
   - `GET /api/feedback` ([`backend/routers/feedback.py`](backend/routers/feedback.py)) publicly exposes saved feedback rows including `sender_email` without authentication.
4. **HIGH — Over-Privileged Runtime DB Role & No AI Read-Only Role:** Both the web backend and development scripts connect as `postgres` (which has `CREATEROLE`, `CREATEDB`, `BYPASSRLS`). No restricted read-only AI/inspection role (`NOBYPASSRLS`) exists yet.
5. **HIGH — Unsafe `TRUNCATE` / Default ACL Grants:** `anon`, `authenticated`, and `service_role` currently hold `REFERENCES, TRIGGER, TRUNCATE` on all 11 application tables in `public`, and `PUBLIC` holds `USAGE` (`=U`) on schema `public` plus `DEFAULT ACL` grants `TRUNCATE` on newly created tables.
6. **MEDIUM — Leftover & Unprotected Staging Tables + Missing Local Backup CLI:** `staging_chandigarh_parking` and `staging_goa_parking` have RLS enabled with **0 policies** (unused leftovers); `parking_spots_staging` has RLS disabled. Neither `pg_dump`, `psql`, nor `supabase` CLI is installed locally on Windows.
7. **MEDIUM — Docker Configuration Discrepancies:** [`Dockerfile`](Dockerfile) builds from root [`requirements.txt`](requirements.txt) (missing `opentelemetry-api==1.45.3` pinned in [`backend/requirements.txt`](backend/requirements.txt)), has no `HEALTHCHECK`, and Docker Desktop Engine is currently offline on the host.

---

## 2. Live PostgreSQL Inspection Findings

### A. Roles Observed (`pg_roles`)
- Application connects as **`postgres`** (`rolsuper=False`, `rolcreaterole=True`, `rolcreatedb=True`, `rolbypassrls=True`).
- Supabase system roles present: `anon`, `authenticated`, `service_role` (`rolbypassrls=True`), `authenticator`, `dashboard_user`, `supabase_admin` (`rolsuper=True`), `supabase_auth_admin`, `supabase_storage_admin`, `supabase_read_only_user` (`rolbypassrls=True`).
- **Gap:** Built-in `supabase_read_only_user` has `rolbypassrls=True` and broad schema read visibility (including sensitive `users` password hashes & OTP codes). An isolated `parkkaro_ai_readonly` role with `NOBYPASSRLS` and explicit non-PII `SELECT` grants is needed.

### B. Row Level Security (RLS) & Policies (`public` schema)
| Table | RLS Enabled | RLS Forced | Policies | Risk Note |
|---|---|---|---|---|
| `users` | **False** | False | 0 | Holds emails, phone numbers, `password_hash`, OTP & reset codes |
| `active_bookings` | **False** | False | 0 | Holds `user_id`, `user_name`, `vehicle_number`, booking times |
| `attendant_events` | **False** | False | 0 | Holds guard entry/exit logs & `vehicle_plate` |
| `login_attempts` | **False** | False | 0 | Holds login emails, IPs, `user_agent`, failure reasons |
| `audit_logs` | **False** | False | 0 | Holds developer audit trail & actor emails/IPs |
| `server_logs` | **False** | False | 0 | Holds API paths, client IPs, error messages |
| `feedback_submissions` | **False** | False | 0 | Holds user messages & `sender_email` |
| `parking_spots` | **False** | False | 0 | Core spatial catalog (**698** production spots) |
| `parking_spots_staging` | **False** | False | 0 | Staging validation table (**679** rows) |
| `staging_chandigarh_parking` | True | False | 0 | Leftover staging table |
| `staging_goa_parking` | True | False | 0 | Leftover staging table |
| `spatial_ref_sys` | False | False | 0 | PostGIS system metadata (low risk; read-only needed) |

- **Current Mitigation:** `anon` and `authenticated` currently lack `SELECT/INSERT/UPDATE/DELETE` privileges on application tables, so PostgREST queries fail with permission errors today—**however**, they DO currently hold `TRUNCATE`, `TRIGGER`, and `REFERENCES`, and `DEFAULT ACL` grants `TRUNCATE` on future `postgres`-owned tables (`supabase_admin` default ACL even grants `arwdDxtm`). Enabling RLS + explicit `REVOKE TRUNCATE` closes both gaps permanently.

### C. Functions, Triggers, Views, Extensions & Storage
- **Extensions:** `postgis (3.3.7)`, `pgcrypto (1.3)`, `pg_stat_statements (1.11)`, `plpgsql (1.0)`, `supabase_vault (0.3.2)`, `uuid-ossp (1.1)`.
- **Triggers in `public`:** None (`0`).
- **Custom Functions:** Only PostGIS built-in functions (`st_*`, `geography*`, `geometry*`) and Supabase wrappers (`addauth`, `checkauth`) observed (`prosecdef = false`).
- **PostGIS Views:** `geometry_columns`, `geography_columns` grant `SELECT..DELETE` to `anon/authenticated` (standard PostGIS catalog views, though underlying write requires view owner/rules).
- **Supabase Storage Buckets (`storage.buckets`):** Empty (`[]` — no storage buckets currently configured).

---

## 3. Application & Secret Security Findings

### What Is Currently Protected ✅
- Passwords hashed with `bcrypt` (`rounds=12`) + constant-time `dummy_password_check`.
- `HS256` JWT stored strictly in `HttpOnly`, `SameSite=lax`, `Secure` cookie (`pk_access_token`).
- Google Sign-In OAuth verifies Supabase access tokens server-side via `/auth/v1/user` using only `SUPABASE_URL` + publishable `SUPABASE_ANON_KEY` (no `service_role` key used anywhere in repo).
- `dev.py` protected by `Depends(require_role("developer"))`; `attendant.py` & `/attendant` HTML protected by `require_guard_access` allowlist (`GUARD_PORTAL_ALLOWED_EMAILS`).
- `bookings.py` enforces `Depends(auth)`, verified phone, valid vehicle number, owner/developer check, and `SELECT ... FOR UPDATE` row locking.
- `.gitignore` excludes `.env*`, `data/backups/`, `data/cleaned/*.csv`, `data/cleaned/*.json`; `.dockerignore` excludes `.env*` and `backend/.env*`.

### What Is NOT Protected 🔴
1. **`backend/config.py` hardcoded fallback credentials (`DATABASE_URL` password & `JWT_SECRET`):** Anyone with repository access can read the fallback DB password and JWT secret.
2. **Unauthenticated `POST /api/spots`:** Open to anonymous `INSERT` into `public.parking_spots`.
3. **Unauthenticated `GET /api/feedback`:** Exposes `sender_email` and feedback history publicly.
4. **Database `postgres` connection shared across web API & developer/AI sessions + no RLS + `TRUNCATE` privilege on `anon/authenticated`.**
5. **No automated backup CLI (`pg_dump` / `supabase`) installed locally** (and Free Plan lacks automated point-in-time recovery backups).
