import sqlite3
from contextlib import contextmanager
from src.backend.config import settings
from src.backend.migrations.runner import run_migrations

def get_db_connection() -> sqlite3.Connection:
    """Creates a connection to SQLite with foreign keys, WAL mode, and memory/timeout pragmas."""
    conn = sqlite3.connect(
        settings.DATABASE_PATH,
        timeout=30.0,
        detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 30000;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute("PRAGMA cache_size = -64000;")
    return conn

@contextmanager
def get_db():
    """Context manager for SQLite transactions."""
    conn = get_db_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db() -> list[str]:
    """Runs versioned database migrations and initializes schema."""
    with get_db() as conn:
        return run_migrations(conn)
