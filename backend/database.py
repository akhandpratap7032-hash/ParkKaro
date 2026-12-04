import time
from sqlalchemy import create_engine, event
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.orm import sessionmaker, declarative_base
from config import settings

db_url = settings.sqlalchemy_database_url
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

engine = create_engine(db_url, **engine_kwargs)

if db_url.startswith("postgresql"):
    @event.listens_for(engine, "checkin")
    def _mark_pool_checkin(dbapi_connection, connection_record):
        connection_record.info["last_checkin"] = time.monotonic()

    @event.listens_for(engine, "checkout")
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

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
