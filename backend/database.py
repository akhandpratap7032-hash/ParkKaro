import threading
import time
from fastapi import HTTPException, status
from sqlalchemy import create_engine, event
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.orm import sessionmaker, declarative_base
from config import settings

Base = declarative_base()
SessionLocal = sessionmaker(autocommit=False, autoflush=False)
engine = None
_ENGINE_LOCK = threading.Lock()
_CONFIGURED_URL: str | None = None


def _build_engine(db_url: str):
    engine_kwargs = {}
    if db_url.startswith("postgresql"):
        # Size pool for concurrent polling + auth traffic on Supabase Supavisor (:6543)
        engine_kwargs.update({
            "pool_size": 10,
            "max_overflow": 10,
            "pool_timeout": 15,
            "pool_recycle": 300,
            "connect_args": {"connect_timeout": 5},
        })

    new_engine = create_engine(db_url, **engine_kwargs)

    if db_url.startswith("postgresql"):
        @event.listens_for(new_engine, "checkin")
        def _mark_pool_checkin(dbapi_connection, connection_record):
            connection_record.info["last_checkin"] = time.monotonic()

        @event.listens_for(new_engine, "checkout")
        def _ping_only_if_idle(dbapi_connection, connection_record, connection_proxy):
            last = connection_record.info.get("last_checkin")
            if last is not None and (time.monotonic() - last) > 45.0:
                cursor = dbapi_connection.cursor()
                try:
                    cursor.execute("SELECT 1")
                except Exception as exc:
                    raise DisconnectionError("Stale Supabase connection") from exc
                finally:
                    cursor.close()

    return new_engine


def init_database(raise_if_missing: bool = False):
    """Lazily create the SQLAlchemy engine once DATABASE_URL is available."""
    global engine, _CONFIGURED_URL
    if not settings.has_database_url:
        if raise_if_missing:
            raise RuntimeError("DATABASE_URL environment variable is required; configure it in backend/.env or platform variables.")
        return None
    db_url = settings.sqlalchemy_database_url
    if engine is not None and _CONFIGURED_URL == db_url:
        return engine
    with _ENGINE_LOCK:
        if engine is None or _CONFIGURED_URL != db_url:
            new_engine = _build_engine(db_url)
            SessionLocal.configure(bind=new_engine)
            engine = new_engine
            _CONFIGURED_URL = db_url
    return engine


def get_engine():
    return init_database(raise_if_missing=False)


# Initialize immediately when configured so existing scripts importing `engine` work identically,
# while allowing import to succeed cleanly if DATABASE_URL isn't set yet (e.g. cold PaaS boot).
init_database(raise_if_missing=False)


def get_db():
    active_engine = init_database(raise_if_missing=False)
    if active_engine is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection error: DATABASE_URL is not configured on this service.",
        )
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
