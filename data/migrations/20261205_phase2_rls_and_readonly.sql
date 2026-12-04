-- =============================================================================
-- ParkKaro Phase 2: Database Protection, RLS & Dedicated Read-Only AI Role
-- Non-destructive: No rows deleted, truncated, or altered.
-- NOTE: Run via apply_phase2_security.py or replace the placeholder password
--       if executing directly in Supabase SQL Editor.
-- =============================================================================

BEGIN;

-- 1. Create dedicated non-privileged read-only AI/analytics role (NOBYPASSRLS)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'parkkaro_ai_readonly') THEN
        CREATE ROLE parkkaro_ai_readonly WITH
            NOLOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOREPLICATION
            NOBYPASSRLS;
    END IF;
END $$;

REVOKE ALL ON SCHEMA public FROM parkkaro_ai_readonly;
GRANT USAGE ON SCHEMA public TO parkkaro_ai_readonly;

GRANT SELECT ON TABLE
    public.parking_spots,
    public.parking_spots_staging,
    public.attendant_events,
    public.feedback_submissions,
    public.spatial_ref_sys
TO parkkaro_ai_readonly;

REVOKE ALL ON TABLE
    public.users,
    public.login_attempts,
    public.audit_logs,
    public.server_logs,
    public.active_bookings
FROM parkkaro_ai_readonly;

-- 2. Revoke dangerous TRUNCATE / REFERENCES / TRIGGER grants from anon & authenticated
REVOKE TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE TRUNCATE, REFERENCES, TRIGGER ON TABLES FROM anon, authenticated;

-- 3. Enable Row Level Security (RLS) across all application tables
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.active_bookings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.attendant_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.feedback_submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.login_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.parking_spots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.parking_spots_staging ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.server_logs ENABLE ROW LEVEL SECURITY;

-- 4. Explicit safe read policy for public parking catalog (private PII tables remain default-deny)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'parking_spots'
          AND policyname = 'parking_spots_public_read'
    ) THEN
        CREATE POLICY "parking_spots_public_read" ON public.parking_spots
            FOR SELECT TO anon, authenticated
            USING (true);
    END IF;
END $$;

COMMIT;
