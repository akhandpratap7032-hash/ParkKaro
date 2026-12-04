from contextlib import asynccontextmanager
import os
from pathlib import Path
import queue
import re
import sys
import threading
import time

# Ensure backend directory is in sys.path for direct imports in any runtime environment
_CURRENT_DIR = str(Path(__file__).resolve().parent)
if _CURRENT_DIR not in sys.path:
    sys.path.insert(0, _CURRENT_DIR)

from fastapi import FastAPI, Depends, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
from datetime import datetime, timezone

from auth.dependencies import is_guard_portal_authorized, optional_auth
from auth.logging_utils import extract_client_ip, persist_server_log
from config import settings
from database import Base, get_db, get_engine, SessionLocal
from db_models import ParkingSpot, ActiveBooking, FeedbackSubmission, User, AuditLog, ServerLog, LoginAttempt
from schemas import HealthResponse

from routers.spots import router as spots_router
from routers.bookings import router as bookings_router
from routers.ai import router as ai_router
from routers.feedback import router as feedback_router
from routers.auth import router as auth_router
from routers.user import router as user_router
from routers.dev import router as dev_router
from routers.attendant import router as attendant_router

# In-memory dictionary for ML models loaded once on startup
models = {}

def _ensure_schema_ready() -> None:
    """Verify required tables/columns with a non-locking read before running DDL."""
    active_engine = get_engine()
    if active_engine is None:
        print("⚠️ DATABASE_URL not configured; skipping database schema initialization.")
        return

    required_columns = {
        "active_bookings": {"is_checked_in", "check_in_time", "user_id", "vehicle_number"},
        "parking_spots": {"occupied_car_slots", "occupied_bike_slots", "last_occupancy_update"},
        "users": {
            "avatar_url",
            "phone_number",
            "vehicle_number",
            "is_verified",
            "verification_code",
            "verification_expires_at",
            "verified_at",
            "is_phone_verified",
            "phone_verification_code",
            "phone_verification_expires_at",
            "phone_verified_at",
            "reset_code",
            "reset_expires_at",
            "last_login_at",
            "last_attempt_at",
            "last_attempt_status",
            "last_login_method",
            "last_login_ip",
            "login_attempt_count",
        },
        "login_attempts": {
            "user_id",
            "identifier",
            "full_name",
            "phone_number",
            "vehicle_number",
            "role",
            "auth_method",
            "status",
            "failure_reason",
            "user_agent",
            "rate_limit_key",
            "rate_limit_active",
            "recent_attempt_at",
        },
    }
    if active_engine.dialect.name != "postgresql":
        Base.metadata.create_all(bind=active_engine, checkfirst=True)
        return

    with active_engine.connect() as conn:
        existing_tables = {
            row[0]
            for row in conn.execute(text(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
            )).fetchall()
        }
        col_rows = conn.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name IN ('active_bookings', 'users', 'parking_spots', 'login_attempts')"
        )).fetchall()
        idx_rows = conn.execute(text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'login_attempts'"
        )).fetchall()
        phone_unique_cons = []
        phone_unique_idxs = []
        if "users" in existing_tables:
            phone_unique_cons = [
                row[0]
                for row in conn.execute(text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'public.users'::regclass "
                    "AND contype = 'u' "
                    "AND pg_get_constraintdef(oid) ILIKE '%phone_number%'"
                )).fetchall()
            ]
            phone_unique_idxs = [
                row[0]
                for row in conn.execute(text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = 'public' AND tablename = 'users' "
                    "AND indexdef ILIKE 'CREATE UNIQUE INDEX%' "
                    "AND indexdef ILIKE '%phone_number%'"
                )).fetchall()
            ]
        conn.rollback()

    existing_cols = {"active_bookings": set(), "users": set(), "parking_spots": set(), "login_attempts": set()}
    for tbl, col in col_rows:
        if tbl in existing_cols:
            existing_cols[tbl].add(col)

    existing_attempt_indexes = {row[0] for row in idx_rows}
    needed_attempt_indexes = {
        "ix_login_attempts_ip_active_created",
        "ix_login_attempts_recent_desc",
        "ix_login_attempts_user_id",
        "ix_login_attempts_rate_key",
    }

    missing_tables = set(Base.metadata.tables.keys()) - existing_tables
    need_alter_bookings = not required_columns["active_bookings"].issubset(existing_cols["active_bookings"])
    need_alter_spots = not required_columns["parking_spots"].issubset(existing_cols["parking_spots"])
    need_alter_users = not required_columns["users"].issubset(existing_cols["users"])
    need_alter_attempts = (
        "login_attempts" in existing_tables
        and not required_columns["login_attempts"].issubset(existing_cols["login_attempts"])
    )
    need_index_attempts = (
        "login_attempts" in existing_tables
        and not needed_attempt_indexes.issubset(existing_attempt_indexes)
    )
    need_drop_phone_unique = bool(phone_unique_cons or phone_unique_idxs)
    if (
        not missing_tables
        and not need_alter_bookings
        and not need_alter_spots
        and not need_alter_users
        and not need_alter_attempts
        and not need_index_attempts
        and not need_drop_phone_unique
    ):
        return

    if missing_tables:
        Base.metadata.create_all(bind=active_engine, checkfirst=True)
        need_index_attempts = True
    if not (
        need_alter_bookings
        or need_alter_spots
        or need_alter_users
        or need_alter_attempts
        or need_index_attempts
        or need_drop_phone_unique
    ):
        return

    with active_engine.begin() as conn:
        conn.execute(text("SET LOCAL lock_timeout = '2000ms'"))
        conn.execute(text("SET LOCAL statement_timeout = '5000ms'"))
        if need_alter_bookings:
            conn.execute(text(
                "ALTER TABLE active_bookings "
                "ADD COLUMN IF NOT EXISTS is_checked_in BOOLEAN DEFAULT FALSE, "
                "ADD COLUMN IF NOT EXISTS check_in_time TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE SET NULL, "
                "ADD COLUMN IF NOT EXISTS vehicle_number VARCHAR(30);"
            ))
        if need_alter_spots:
            conn.execute(text(
                "ALTER TABLE parking_spots "
                "ADD COLUMN IF NOT EXISTS occupied_car_slots INTEGER DEFAULT 0, "
                "ADD COLUMN IF NOT EXISTS occupied_bike_slots INTEGER DEFAULT 0, "
                "ADD COLUMN IF NOT EXISTS last_occupancy_update TIMESTAMPTZ DEFAULT NOW();"
            ))
        if need_alter_users:
            conn.execute(text(
                "ALTER TABLE users "
                "ADD COLUMN IF NOT EXISTS avatar_url VARCHAR(1024), "
                "ADD COLUMN IF NOT EXISTS phone_number VARCHAR(30), "
                "ADD COLUMN IF NOT EXISTS vehicle_number VARCHAR(30), "
                "ADD COLUMN IF NOT EXISTS is_verified BOOLEAN DEFAULT FALSE, "
                "ADD COLUMN IF NOT EXISTS verification_code VARCHAR(10), "
                "ADD COLUMN IF NOT EXISTS verification_expires_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS verified_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS is_phone_verified BOOLEAN DEFAULT FALSE, "
                "ADD COLUMN IF NOT EXISTS phone_verification_code VARCHAR(10), "
                "ADD COLUMN IF NOT EXISTS phone_verification_expires_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS phone_verified_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS reset_code VARCHAR(10), "
                "ADD COLUMN IF NOT EXISTS reset_expires_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS last_attempt_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS last_attempt_status VARCHAR(32), "
                "ADD COLUMN IF NOT EXISTS last_login_method VARCHAR(32), "
                "ADD COLUMN IF NOT EXISTS last_login_ip VARCHAR(64), "
                "ADD COLUMN IF NOT EXISTS login_attempt_count INTEGER DEFAULT 0;"
            ))
        if need_alter_attempts:
            conn.execute(text(
                "ALTER TABLE login_attempts "
                "ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE SET NULL, "
                "ADD COLUMN IF NOT EXISTS identifier VARCHAR(255), "
                "ADD COLUMN IF NOT EXISTS full_name VARCHAR(120), "
                "ADD COLUMN IF NOT EXISTS phone_number VARCHAR(30), "
                "ADD COLUMN IF NOT EXISTS vehicle_number VARCHAR(30), "
                "ADD COLUMN IF NOT EXISTS role VARCHAR(32), "
                "ADD COLUMN IF NOT EXISTS auth_method VARCHAR(32) DEFAULT 'password', "
                "ADD COLUMN IF NOT EXISTS status VARCHAR(32) DEFAULT 'failed', "
                "ADD COLUMN IF NOT EXISTS failure_reason VARCHAR(255), "
                "ADD COLUMN IF NOT EXISTS user_agent VARCHAR(255), "
                "ADD COLUMN IF NOT EXISTS rate_limit_key VARCHAR(255), "
                "ADD COLUMN IF NOT EXISTS rate_limit_active BOOLEAN DEFAULT TRUE, "
                "ADD COLUMN IF NOT EXISTS recent_attempt_at TIMESTAMPTZ DEFAULT NOW();"
            ))
        if need_index_attempts or need_alter_attempts:
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_login_attempts_ip_active_created "
                "ON login_attempts (ip_address, rate_limit_active, created_at DESC);"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_login_attempts_recent_desc "
                "ON login_attempts (recent_attempt_at DESC);"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_login_attempts_user_id "
                "ON login_attempts (user_id);"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_login_attempts_rate_key "
                "ON login_attempts (rate_limit_key);"
            ))
        if need_drop_phone_unique:
            for conname in phone_unique_cons:
                if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", conname):
                    conn.execute(text(f'ALTER TABLE users DROP CONSTRAINT IF EXISTS "{conname}";'))
            for idxname in phone_unique_idxs:
                if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", idxname):
                    conn.execute(text(f'DROP INDEX IF EXISTS "{idxname}";'))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_phone_number ON users (phone_number);"))


_LOG_QUEUE: queue.Queue = queue.Queue(maxsize=2000)
_LOG_WORKER_LOCK = threading.Lock()
_LOG_WORKER_THREAD: threading.Thread | None = None


def _flush_log_batch(batch: list[dict]) -> None:
    if not batch or get_engine() is None:
        return
    log_db = None
    try:
        log_db = SessionLocal()
        rows = [
            ServerLog(
                level=item["level"],
                method=item["method"][:12],
                path=item["path"][:255],
                status_code=item["status_code"],
                duration_ms=round(item["duration_ms"], 2),
                user_id=item["user_id"],
                user_role=item["user_role"],
                ip_address=item["ip_address"][:64] if item["ip_address"] else None,
                message=item["message"][:1000] if item["message"] else None,
            )
            for item in batch
        ]
        log_db.add_all(rows)
        log_db.commit()
    except Exception:
        if log_db is not None:
            try:
                log_db.rollback()
            except Exception:
                pass
    finally:
        if log_db is not None:
            log_db.close()


def _log_worker_loop() -> None:
    while True:
        item = _LOG_QUEUE.get()
        if item is None:
            _LOG_QUEUE.task_done()
            break
        batch = [item]
        stop_after = False
        while len(batch) < 25:
            try:
                nxt = _LOG_QUEUE.get_nowait()
            except queue.Empty:
                break
            if nxt is None:
                _LOG_QUEUE.task_done()
                stop_after = True
                break
            batch.append(nxt)
        try:
            _flush_log_batch(batch)
        finally:
            for _ in batch:
                _LOG_QUEUE.task_done()
        if stop_after:
            break


def _ensure_log_worker() -> None:
    global _LOG_WORKER_THREAD
    if _LOG_WORKER_THREAD and _LOG_WORKER_THREAD.is_alive():
        return
    with _LOG_WORKER_LOCK:
        if not (_LOG_WORKER_THREAD and _LOG_WORKER_THREAD.is_alive()):
            _LOG_WORKER_THREAD = threading.Thread(target=_log_worker_loop, daemon=True, name="parkkaro-log-writer")
            _LOG_WORKER_THREAD.start()


def _enqueue_server_log(**entry) -> None:
    _ensure_log_worker()
    try:
        _LOG_QUEUE.put_nowait(entry)
    except queue.Full:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    _ensure_log_worker()
    # Startup: Ensure RBAC & observability tables and columns exist without taking unnecessary DDL locks
    schema_ready = False
    if get_engine() is not None:
        try:
            _ensure_schema_ready()
            schema_ready = True
        except Exception as e:
            print(f"Schema check warning: {e}")
    else:
        print("⚠️ DATABASE_URL is not configured; starting API without database connection (/api/health will report 503 until DATABASE_URL is set).")

    # Trim login_attempts older than 2 days on startup so database storage stays bounded
    if schema_ready:
        try:
            from auth.security import prune_expired_login_attempts

            cleanup_db = SessionLocal()
            try:
                prune_expired_login_attempts(cleanup_db, commit=True)
            finally:
                cleanup_db.close()
        except Exception as e:
            print(f"Login attempt cleanup warning: {e}")

    # Load ML models in memory
    model_dir = os.path.join(os.path.dirname(__file__), "models")
    joblib_model_path = os.path.join(model_dir, "parking_occupancy_model.joblib")
    pkl_model_path = os.path.join(model_dir, "parking_model.pkl")

    # 1. Load Model 1: Rush Predictor (Pipeline or Random Forest)
    rush_loaded = False
    for path in [joblib_model_path, pkl_model_path]:
        if os.path.exists(path):
            try:
                import joblib
                models["rush"] = joblib.load(path)
                print(f" Loaded Model 1 (Rush Predictor): {os.path.basename(path)}")
                rush_loaded = True
                break
            except Exception as e:
                print(f"⚠️ Could not load {os.path.basename(path)}: {e}")

    if not rush_loaded:
        print("ℹ️ Rush model not found; using calibrated heuristic predictor.")
        models["rush"] = None

    app.state.models = models
    try:
        yield
    finally:
        models.clear()
        if _LOG_WORKER_THREAD and _LOG_WORKER_THREAD.is_alive():
            try:
                _LOG_QUEUE.put_nowait(None)
                _LOG_WORKER_THREAD.join(timeout=2.0)
            except Exception:
                pass


app = FastAPI(
    title="ParkKaro API",
    description="India-focused Smart Parking Intelligence API connecting to Supabase PostGIS & AI Models",
    version="2.0.0",
    lifespan=lifespan
)

# CORS Middleware (explicit origins required when allow_credentials=True for HttpOnly cookies)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def supabase_request_logger(request: Request, call_next):
    """Queue API latency and security telemetry without blocking the HTTP response."""
    start = time.perf_counter()
    status_code = 500
    err_message = None
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    except Exception as exc:
        err_message = f"{type(exc).__name__}: {str(exc)}"
        raise
    finally:
        path = request.url.path
        if (
            path.startswith("/api")
            and path not in ("/api/health", "/api/v1/health")
            and not path.startswith("/api/dev/logs")
            and not path.startswith("/api/v1/dev/logs")
        ):
            duration_ms = (time.perf_counter() - start) * 1000.0
            level = "ERROR" if status_code >= 500 else ("WARN" if status_code >= 400 else "INFO")
            _enqueue_server_log(
                level=level,
                method=request.method,
                path=path,
                status_code=status_code,
                duration_ms=duration_ms,
                ip_address=extract_client_ip(request),
                user_id=getattr(request.state, "auth_user_id", None),
                user_role=getattr(request.state, "auth_user_role", None),
                message=err_message or getattr(request.state, "log_message", None),
            )


# Include Routers under /api, /api/v1, and direct root compatibility prefix
app.include_router(spots_router, prefix="/api")
app.include_router(bookings_router, prefix="/api")
app.include_router(ai_router, prefix="/api")
app.include_router(feedback_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(user_router, prefix="/api")
app.include_router(dev_router, prefix="/api")
app.include_router(attendant_router, prefix="/api")

app.include_router(spots_router, prefix="/api/v1")
app.include_router(bookings_router, prefix="/api/v1")
app.include_router(ai_router, prefix="/api/v1")
app.include_router(feedback_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(user_router, prefix="/api/v1")
app.include_router(dev_router, prefix="/api/v1")
app.include_router(attendant_router, prefix="/api/v1")

app.include_router(spots_router)
app.include_router(bookings_router)
app.include_router(ai_router)
app.include_router(feedback_router)
app.include_router(auth_router)
app.include_router(user_router)
app.include_router(dev_router)
app.include_router(attendant_router)


@app.get("/api/health", response_model=HealthResponse, tags=["health"])
@app.get("/api/v1/health", response_model=HealthResponse, tags=["health"])
def health_check(db: Session = Depends(get_db)):
    """Health check endpoint that verifies Supabase PostgreSQL connection and ML models."""
    try:
        row = db.execute(
            text(
                "SELECT "
                "(SELECT COUNT(*) FROM parking_spots), "
                "(SELECT COUNT(*) FROM active_bookings WHERE status = 'active')"
            )
        ).fetchone()
        spots_count = int(row[0] or 0) if row else 0
        bookings_count = int(row[1] or 0) if row else 0
        return HealthResponse(
            status="ok",
            database="connected",
            total_spots=spots_count,
            active_bookings=bookings_count,
            models_loaded={
                "rush_predictor": models.get("rush") is not None
            },
            timestamp=datetime.now(timezone.utc)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database connection error: {str(e)}"
        )


# --- Static UI Mount & PWA Routing ---
STATIC_DIR = Path(__file__).resolve().parent / "static"
PRIVATE_PAGES_DIR = Path(__file__).resolve().parent / "private_pages"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
}


def _html_file_response(path: Path, media_type=None) -> FileResponse:
    return FileResponse(str(path), media_type=media_type, headers=_NO_STORE_HEADERS)


@app.get("/home", include_in_schema=False)
def serve_home():
    """Serves the ParkKaro marketing landing page."""
    home_file = STATIC_DIR / "home.html"
    if home_file.exists():
        return _html_file_response(home_file)
    return _html_file_response(STATIC_DIR / "index.html")


@app.get("/", include_in_schema=False)
@app.get("/app", include_in_schema=False)
def serve_ui():
    """Serves the main ParkKaro interactive web UI."""
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return _html_file_response(index_file)
    return {"message": "ParkKaro API is running. UI file not found in static folder."}


@app.get("/login", include_in_schema=False)
def serve_login_page():
    """Serves the login/signup UI page."""
    login_file = STATIC_DIR / "login.html"
    if login_file.exists():
        return _html_file_response(login_file)
    auth_file = STATIC_DIR / "auth.html"
    if auth_file.exists():
        return _html_file_response(auth_file)
    raise HTTPException(status_code=404, detail="login.html not found")


@app.get("/signup", include_in_schema=False)
@app.get("/auth", include_in_schema=False)
def serve_auth():
    """Serves the ParkKaro Verified Driver Signup & Login Page."""
    auth_file = STATIC_DIR / "auth.html"
    if auth_file.exists():
        return _html_file_response(auth_file)
    login_file = STATIC_DIR / "login.html"
    if login_file.exists():
        return _html_file_response(login_file)
    return _html_file_response(STATIC_DIR / "index.html")


@app.get("/dashboard", include_in_schema=False)
def serve_user_dashboard():
    """Serves the user dashboard UI page."""
    dash_file = STATIC_DIR / "dashboard.html"
    if dash_file.exists():
        return _html_file_response(dash_file)
    raise HTTPException(status_code=404, detail="dashboard.html not found")


@app.get("/dev-dashboard", include_in_schema=False)
def serve_dev_dashboard():
    """Serves the developer dashboard UI page (API calls strictly enforced server-side)."""
    dev_file = STATIC_DIR / "dev-dashboard.html"
    if dev_file.exists():
        return _html_file_response(dev_file)
    raise HTTPException(status_code=404, detail="dev-dashboard.html not found")


@app.get("/attendant", include_in_schema=False)
@app.get("/guard", include_in_schema=False)
def serve_attendant_portal(request: Request, db: Session = Depends(get_db)):
    """Serves the Guard Portal strictly to allowlisted authenticated operator accounts."""
    current_user = optional_auth(request, db)
    if not current_user:
        return RedirectResponse(
            url="/auth?tab=login&next=%2Fattendant",
            status_code=status.HTTP_302_FOUND,
            headers=_NO_STORE_HEADERS,
        )
    if not is_guard_portal_authorized(current_user):
        return HTMLResponse(
            content=(
                "<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1.0'>"
                "<title>Access Restricted — ParkKaro</title></head>"
                "<body style='font-family:system-ui,-apple-system,sans-serif;background:#fafbfd;color:#111827;"
                "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:24px;'>"
                "<div style='max-width:420px;background:#fff;border:1px solid #e5e7eb;border-radius:20px;padding:28px;text-align:center;"
                "box-shadow:0 12px 30px rgba(15,23,42,.06);'>"
                "<h1 style='margin:0 0 8px;font-size:20px;font-weight:800;'>Access Restricted</h1>"
                "<p style='margin:0 0 20px;font-size:14px;color:#5a6270;'>This operations portal is restricted to authorized ParkKaro operators.</p>"
                "<a href='/' style='display:inline-block;padding:10px 18px;border-radius:999px;background:#FFCA20;color:#111827;"
                "font-weight:800;font-size:13px;text-decoration:none;'>Back to Live Map</a>"
                "</div></body></html>"
            ),
            status_code=status.HTTP_403_FORBIDDEN,
            headers=_NO_STORE_HEADERS,
        )
    attendant_file = PRIVATE_PAGES_DIR / "attendant.html"
    if attendant_file.exists():
        return _html_file_response(attendant_file)
    raise HTTPException(status_code=404, detail="attendant.html not found")


@app.get("/favicon.ico", include_in_schema=False)
def serve_favicon():
    favicon_file = STATIC_DIR / "favicon.png"
    if favicon_file.exists():
        return FileResponse(str(favicon_file), media_type="image/png")
    raise HTTPException(status_code=404, detail="favicon not found")


@app.get("/manifest.json", include_in_schema=False)
def serve_manifest():
    manifest_file = STATIC_DIR / "manifest.json"
    if manifest_file.exists():
        return FileResponse(str(manifest_file), media_type="application/manifest+json")
    raise HTTPException(status_code=404, detail="manifest.json not found")


@app.get("/sw.js", include_in_schema=False)
def serve_sw():
    sw_file = STATIC_DIR / "sw.js"
    if sw_file.exists():
        return _html_file_response(sw_file, media_type="application/javascript")
    raise HTTPException(status_code=404, detail="sw.js not found")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=settings.api_host, port=settings.api_port, reload=True)
