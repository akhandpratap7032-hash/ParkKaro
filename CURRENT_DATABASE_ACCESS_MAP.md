# ParkKaro – Current Database Access Map (Phase 1 Audit)

## 1. PostgreSQL Connection & Role Topology

| Path / Component | Mechanism | PostgreSQL Role Used | Effective Capabilities |
|---|---|---|---|
| **FastAPI Backend (`backend/database.py`)** | SQLAlchemy `psycopg2` via `DATABASE_URL` (Supavisor pooler `:6543`) | `postgres` | Full read/write (`SELECT, INSERT, UPDATE, DELETE, TRUNCATE`), `CREATEDB`, `CREATEROLE`, `BYPASSRLS` |
| **Data & Migration Scripts (`data/*.py`)** | SQLAlchemy / `psycopg2` via `backend/.env` `DATABASE_URL` | `postgres` | Full DDL & DML + schema ownership |
| **Next.js Frontend (`frontend/src/lib/supabaseClient.ts`)** | `@supabase/supabase-js` client with `SUPABASE_ANON_KEY` | `anon` / `authenticated` (Supabase Auth only) | Used only for Google OAuth sign-in; does **not** query `public.*` tables directly via PostgREST |
| **AI Development Tools (Current)** | Currently shares `backend/.env` `DATABASE_URL` | `postgres` | Full privileged access (needs isolation to `parkkaro_ai_readonly`) |

*Note: Zero `service_role` keys exist in source code or `backend/.env`.*

---

## 2. Schema & Table Privilege Matrix (`public`)

| Table | RLS | `postgres` | `anon` / `authenticated` | `service_role` |
|---|---|---|---|---|
| `users` | OFF | `SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` (+ `BYPASSRLS`) |
| `parking_spots` | OFF | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |
| `parking_spots_staging` | OFF | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |
| `active_bookings` | OFF | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |
| `attendant_events` | OFF | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |
| `login_attempts` | OFF | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |
| `audit_logs` | OFF | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |
| `server_logs` | OFF | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |
| `feedback_submissions` | OFF | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |
| `staging_chandigarh_parking` | ON (0 policies) | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |
| `staging_goa_parking` | ON (0 policies) | Full DML + DDL owner | `TRUNCATE, REFERENCES, TRIGGER` | `TRUNCATE, REFERENCES, TRIGGER` |

---

## 3. FastAPI Endpoints That Mutate Supabase Data (`INSERT` / `UPDATE` / `DELETE`)

| Endpoint | File | Operations | Current Auth / Authorization | Status |
|---|---|---|---|---|
| `POST /api/spots` | `backend/routers/spots.py` | `INSERT INTO parking_spots` | **NONE (Public!)** | **CRITICAL RISK 🔴** |
| `POST /api/feedback` | `backend/routers/feedback.py` | `INSERT INTO feedback_submissions` | Public (intentional feedback form; lacks rate limit) | Review ⚠️ |
| `GET /api/feedback` | `backend/routers/feedback.py` | `SELECT * FROM feedback_submissions` (returns `sender_email`) | **NONE (Public!)** | **HIGH RISK 🔴** |
| `POST /api/book`, `POST /api/bookings` | `backend/routers/bookings.py` | `INSERT active_bookings`, `UPDATE users.vehicle_number`, `auto_release_no_shows` | `Depends(auth)` + verified phone + `FOR UPDATE` | Protected ✅ |
| `POST /api/bookings/{id}/checkin`, `leave-early`, `end` | `backend/routers/bookings.py` | `UPDATE active_bookings` | `Depends(auth)` + owner or `developer` check | Protected ✅ |
| `POST /api/user/bookings/{id}/end` | `backend/routers/user.py` | `UPDATE active_bookings` | `require_role("user", "developer")` + owner check | Protected ✅ |
| `POST /api/attendant/*` (`entry`, `exit`, `set-occupancy`, `check-in-booking`) | `backend/routers/attendant.py` | `UPDATE parking_spots`, `UPDATE active_bookings`, `INSERT attendant_events` | Router-level `require_guard_access` allowlist | Protected ✅ |
| `POST /api/auth/*` (`signup`, `verify`, `login`, `reset-password`, `phone/*`, `oauth/supabase`) | `backend/routers/auth.py` | `INSERT/UPDATE users`, `INSERT/DELETE login_attempts` | Rate-limited + `bcrypt` + OTP/OAuth + forced `role="user"` | Protected ✅ |
| `PATCH /api/dev/users/{id}/status` | `backend/routers/dev.py` | `UPDATE users.is_active`, `INSERT audit_logs` | `require_role("developer")` | Protected ✅ |
| Middleware `supabase_request_logger` | `backend/main.py` | `INSERT INTO server_logs` | Background server middleware | Internal ✅ |
