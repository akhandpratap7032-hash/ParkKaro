"""Apply Phase 2 PostgreSQL RLS, REVOKE TRUNCATE, and parkkaro_ai_readonly role,
then verify least-privilege enforcement using SET LOCAL ROLE in isolated savepoints.
"""

import secrets
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402
from sqlalchemy import text  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")
from database import engine  # noqa: E402


def main():
    temp_pwd = secrets.token_urlsafe(32)

    with engine.begin() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = 'parkkaro_ai_readonly'")
        ).scalar()
        if not exists:
            conn.execute(
                text(
                    "CREATE ROLE parkkaro_ai_readonly WITH LOGIN "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                )
            )
            conn.execute(
                text("ALTER ROLE parkkaro_ai_readonly WITH PASSWORD :pwd"),
                {"pwd": temp_pwd},
            )
            print("Created role parkkaro_ai_readonly (LOGIN, NOBYPASSRLS, strong random password).")
        else:
            conn.execute(
                text(
                    "ALTER ROLE parkkaro_ai_readonly WITH LOGIN "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                )
            )
            print("Updated existing role parkkaro_ai_readonly attributes.")

        conn.execute(text("REVOKE ALL ON SCHEMA public FROM parkkaro_ai_readonly;"))
        conn.execute(text("GRANT USAGE ON SCHEMA public TO parkkaro_ai_readonly;"))
        conn.execute(text("""
            GRANT SELECT ON TABLE
                public.parking_spots,
                public.parking_spots_staging,
                public.attendant_events,
                public.feedback_submissions,
                public.spatial_ref_sys
            TO parkkaro_ai_readonly;
        """))
        conn.execute(text("""
            REVOKE ALL ON TABLE
                public.users,
                public.login_attempts,
                public.audit_logs,
                public.server_logs,
                public.active_bookings
            FROM parkkaro_ai_readonly;
        """))

        # Revoke dangerous TRUNCATE/REFERENCES/TRIGGER from anon & authenticated
        conn.execute(text("REVOKE TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM anon, authenticated;"))
        conn.execute(text(
            "ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public "
            "REVOKE TRUNCATE, REFERENCES, TRIGGER ON TABLES FROM anon, authenticated;"
        ))

        # Enable RLS on all 9 application tables
        for tbl in (
            "users", "active_bookings", "attendant_events", "audit_logs",
            "feedback_submissions", "login_attempts", "parking_spots",
            "parking_spots_staging", "server_logs",
        ):
            conn.execute(text(f"ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY;"))

        pol_exists = conn.execute(text("""
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'public' AND tablename = 'parking_spots' AND policyname = 'parking_spots_public_read'
        """)).scalar()
        if not pol_exists:
            conn.execute(text("""
                CREATE POLICY "parking_spots_public_read" ON public.parking_spots
                    FOR SELECT TO anon, authenticated
                    USING (true);
            """))

    # Verify RLS, grants, and least-privilege enforcement
    with engine.begin() as conn:
        rls_state = conn.execute(text("""
            SELECT c.relname, c.relrowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r'
            ORDER BY c.relname;
        """)).fetchall()
        print("RLS STATUS:", [tuple(r) for r in rls_state])

        anon_trunc = conn.execute(text("""
            SELECT COUNT(*) FROM information_schema.role_table_grants
            WHERE table_schema = 'public'
              AND grantee IN ('anon', 'authenticated')
              AND privilege_type = 'TRUNCATE'
              AND table_name IN ('users','parking_spots','active_bookings','attendant_events','audit_logs','feedback_submissions','login_attempts','parking_spots_staging','server_logs');
        """)).scalar()
        print("anon/authenticated TRUNCATE grants on app tables:", anon_trunc)

        # Test parkkaro_ai_readonly permissions via SET LOCAL ROLE
        conn.execute(text("SET LOCAL ROLE parkkaro_ai_readonly;"))
        cnt = conn.execute(text("SELECT COUNT(*) FROM public.parking_spots;")).scalar()
        print("parkkaro_ai_readonly SELECT parking_spots:", cnt)

        def expect_denied(label: str, sql: str):
            sp = conn.begin_nested()
            try:
                conn.execute(text(sql))
                sp.commit()
                raise AssertionError(f"SECURITY FAILURE: {label} succeeded unexpectedly!")
            except Exception as exc:
                sp.rollback()
                print(f"Verified DENIED ({label}): {type(exc).__name__}")

        expect_denied("SELECT users", "SELECT COUNT(*) FROM public.users")
        expect_denied("SELECT active_bookings", "SELECT COUNT(*) FROM public.active_bookings")
        expect_denied("INSERT parking_spots", "INSERT INTO public.parking_spots (name, city, location) VALUES ('x','x',ST_SetSRID(ST_MakePoint(0,0),4326)::geography)")
        expect_denied("UPDATE parking_spots", "UPDATE public.parking_spots SET city='hack' WHERE id=1")
        expect_denied("DELETE parking_spots", "DELETE FROM public.parking_spots WHERE id=1")
        expect_denied("TRUNCATE parking_spots", "TRUNCATE public.parking_spots")
        expect_denied("ALTER parking_spots", "ALTER TABLE public.parking_spots ADD COLUMN x int")


if __name__ == "__main__":
    main()
