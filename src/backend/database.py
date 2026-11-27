import sqlite3
import json
from pathlib import Path
from contextlib import contextmanager
from src.backend.config import settings

def get_db_connection() -> sqlite3.Connection:
    """Creates a connection to SQLite with foreign keys and WAL mode enabled."""
    conn = sqlite3.connect(
        settings.DATABASE_PATH,
        timeout=30.0,
        detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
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

def init_db():
    """Initializes schema tables and FTS5 search indexes."""
    with get_db() as conn:
        cursor = conn.cursor()
        
        # 1. Workspaces
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS workspaces (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """)

        # 2. Sources (uploaded files)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS sources (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            file_type TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            file_size INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'queued',
            error_message TEXT,
            warning_count INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sources_workspace ON sources(workspace_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sources_hash ON sources(content_hash);")

        # 3. Chat Messages
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            source_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            line_start INTEGER NOT NULL,
            line_end INTEGER NOT NULL,
            raw_timestamp TEXT NOT NULL,
            parsed_timestamp TEXT,
            sender TEXT,
            content TEXT NOT NULL,
            message_type TEXT NOT NULL,
            is_system INTEGER NOT NULL DEFAULT 0,
            is_media INTEGER NOT NULL DEFAULT 0,
            is_deleted INTEGER NOT NULL DEFAULT 0,
            is_edited INTEGER NOT NULL DEFAULT 0,
            reply_to TEXT,
            metadata_json TEXT,
            FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
            FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_source ON messages(source_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_workspace ON messages(workspace_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_timestamp ON messages(parsed_timestamp);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_sender ON messages(sender);")

        # 4. Document Blocks (PDF, DOCX, PPTX, XLSX, etc.)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS document_blocks (
            id TEXT PRIMARY KEY,
            source_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            block_type TEXT NOT NULL,
            page_number INTEGER,
            slide_number INTEGER,
            sheet_name TEXT,
            cell_range TEXT,
            heading TEXT,
            content TEXT NOT NULL,
            metadata_json TEXT,
            FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
            FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_docblocks_source ON document_blocks(source_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_docblocks_workspace ON document_blocks(workspace_id);")

        # 5. Ingestion Jobs
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS ingestion_jobs (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            status TEXT NOT NULL,
            total_records INTEGER DEFAULT 0,
            processed_records INTEGER DEFAULT 0,
            warnings_json TEXT,
            created_at TEXT NOT NULL,
            finished_at TEXT,
            FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
        );
        """)

        # 6. FTS5 Virtual Tables for full-text lexical search
        # Check if FTS5 tables exist
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='fts_messages';")
        if not cursor.fetchone():
            cursor.execute("""
            CREATE VIRTUAL TABLE fts_messages USING fts5(
                message_id UNINDEXED,
                source_id UNINDEXED,
                workspace_id UNINDEXED,
                sender,
                content,
                tokenize='unicode61 remove_diacritics 2'
            );
            """)

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='fts_document_blocks';")
        if not cursor.fetchone():
            cursor.execute("""
            CREATE VIRTUAL TABLE fts_document_blocks USING fts5(
                block_id UNINDEXED,
                source_id UNINDEXED,
                workspace_id UNINDEXED,
                heading,
                content,
                tokenize='unicode61 remove_diacritics 2'
            );
            """)
