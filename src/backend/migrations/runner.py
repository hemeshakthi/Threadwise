import sqlite3
from datetime import datetime, timezone
from typing import Callable

MIGRATIONS: list[tuple[int, str, Callable[[sqlite3.Cursor], None]]] = []

def migration(version: int, name: str):
    def decorator(func: Callable[[sqlite3.Cursor], None]):
        MIGRATIONS.append((version, name, func))
        return func
    return decorator

@migration(1, "initial_ingestion_tables")
def migrate_001_initial(cursor: sqlite3.Cursor):
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS workspaces (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    """)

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
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)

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

def _add_column_if_missing(cursor: sqlite3.Cursor, table: str, column_def: str):
    col_name = column_def.split()[0]
    cursor.execute(f"PRAGMA table_info({table});")
    existing = [row[1] for row in cursor.fetchall()]
    if col_name not in existing:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column_def};")

@migration(2, "canonical_evidence_and_temporal_foundation")
def migrate_002_canonical_foundation(cursor: sqlite3.Cursor):
    # 1. Workspace Settings
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS workspace_settings (
        workspace_id TEXT PRIMARY KEY,
        default_language TEXT NOT NULL DEFAULT 'auto',
        external_search_enabled INTEGER NOT NULL DEFAULT 0,
        llm_provider TEXT,
        embedding_model TEXT,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        updated_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)

    # 2. Source Versions (immutable version history per source file)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS source_versions (
        id TEXT PRIMARY KEY,
        source_id TEXT NOT NULL,
        workspace_id TEXT NOT NULL,
        version_number INTEGER NOT NULL,
        content_hash TEXT NOT NULL,
        file_size INTEGER NOT NULL,
        storage_path TEXT NOT NULL,
        parser_version TEXT NOT NULL DEFAULT '1.0',
        status TEXT NOT NULL DEFAULT 'queued',
        error_message TEXT,
        warning_count INTEGER DEFAULT 0,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        UNIQUE(source_id, version_number)
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_source_versions_source ON source_versions(source_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_source_versions_ws_hash ON source_versions(workspace_id, content_hash);")

    # Extend sources, messages, document_blocks, ingestion_jobs safely
    _add_column_if_missing(cursor, "sources", "current_version_id TEXT")
    _add_column_if_missing(cursor, "messages", "source_version_id TEXT")
    _add_column_if_missing(cursor, "messages", "occurred_at TEXT")
    _add_column_if_missing(cursor, "messages", "recorded_at TEXT")
    _add_column_if_missing(cursor, "messages", "normalized_content TEXT")
    _add_column_if_missing(cursor, "document_blocks", "source_version_id TEXT")
    _add_column_if_missing(cursor, "document_blocks", "recorded_at TEXT")
    _add_column_if_missing(cursor, "ingestion_jobs", "source_version_id TEXT")
    _add_column_if_missing(cursor, "ingestion_jobs", "error_message TEXT")
    _add_column_if_missing(cursor, "ingestion_jobs", "parser_version TEXT DEFAULT '1.0'")

    # 3. Extraction Runs
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS extraction_runs (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        source_id TEXT NOT NULL,
        source_version_id TEXT,
        extraction_method TEXT NOT NULL,
        model_version TEXT NOT NULL,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        status TEXT NOT NULL,
        items_extracted INTEGER DEFAULT 0,
        error_message TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (source_version_id) REFERENCES source_versions(id) ON DELETE CASCADE
    );
    """)

    # 4. Evidence References (strictly foreign-key backed to exact message or document block)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS evidence_references (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        source_id TEXT NOT NULL,
        source_version_id TEXT,
        message_id TEXT,
        block_id TEXT,
        char_start INTEGER,
        char_end INTEGER,
        excerpt TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (source_version_id) REFERENCES source_versions(id) ON DELETE CASCADE,
        FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
        FOREIGN KEY (block_id) REFERENCES document_blocks(id) ON DELETE CASCADE,
        CHECK ((message_id IS NOT NULL AND block_id IS NULL) OR (message_id IS NULL AND block_id IS NOT NULL))
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_evidence_workspace ON evidence_references(workspace_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_evidence_message ON evidence_references(message_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_evidence_block ON evidence_references(block_id);")

    # 5. Entities & Entity Mentions
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS entities (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        canonical_name TEXT NOT NULL,
        entity_type TEXT NOT NULL, -- person, technology, module, system, organization
        aliases_json TEXT NOT NULL DEFAULT '[]',
        extraction_method TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 1.0,
        validation_state TEXT NOT NULL DEFAULT 'validated',
        schema_version TEXT NOT NULL DEFAULT '1.0',
        occurred_at TEXT,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        UNIQUE(workspace_id, canonical_name, entity_type)
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_workspace ON entities(workspace_id);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS entity_mentions (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        mention_text TEXT NOT NULL,
        occurred_at TEXT,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (entity_id) REFERENCES entities(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_entity_mentions_entity ON entity_mentions(entity_id);")

    # 6. Tasks: Append-only TaskEvents + Materialized TaskProjection
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS task_events (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        task_id TEXT NOT NULL,
        event_type TEXT NOT NULL, -- CREATED, ASSIGNED, REASSIGNED, PROGRESS_UPDATED, COMPLETED, BLOCKED, UNASSIGNED, USER_CORRECTED
        title TEXT NOT NULL,
        owner_entity_id TEXT,
        owner_name TEXT,
        status_value TEXT NOT NULL, -- open, assigned, in_progress, completed, pending, blocked, unassigned, unknown
        commitment_date TEXT,
        description TEXT,
        occurred_at TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        valid_from TEXT NOT NULL,
        valid_to TEXT,
        superseded_by_event_id TEXT,
        extraction_method TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 1.0,
        validation_state TEXT NOT NULL DEFAULT 'unverified',
        is_user_confirmed INTEGER NOT NULL DEFAULT 0,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        source_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (owner_entity_id) REFERENCES entities(id) ON DELETE SET NULL,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_task_events_ws_task ON task_events(workspace_id, task_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_task_events_occurred ON task_events(occurred_at);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        title TEXT NOT NULL,
        normalized_title TEXT NOT NULL,
        current_owner_entity_id TEXT,
        current_owner_name TEXT,
        current_status TEXT NOT NULL,
        commitment_date TEXT,
        blocker_summary TEXT,
        latest_event_id TEXT,
        occurred_at TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        valid_from TEXT NOT NULL,
        valid_to TEXT,
        extraction_method TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 1.0,
        validation_state TEXT NOT NULL DEFAULT 'unverified',
        is_user_confirmed INTEGER NOT NULL DEFAULT 0,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (current_owner_entity_id) REFERENCES entities(id) ON DELETE SET NULL,
        FOREIGN KEY (latest_event_id) REFERENCES task_events(id) ON DELETE SET NULL
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_tasks_workspace ON tasks(workspace_id);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS task_evidence_links (
        task_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        workspace_id TEXT NOT NULL,
        PRIMARY KEY (task_id, evidence_id),
        FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)

    # 7. Decisions: Append-only DecisionEvents + Materialized DecisionProjection
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS decision_events (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        decision_id TEXT NOT NULL,
        event_type TEXT NOT NULL, -- PROPOSED, DISCUSSED, CONFIRMED, SUPERSEDED, REOPENED, REJECTED, USER_CORRECTED
        topic TEXT NOT NULL,
        decision_text TEXT NOT NULL,
        proposed_by TEXT,
        confirmed_by_json TEXT NOT NULL DEFAULT '[]',
        status_value TEXT NOT NULL, -- proposed, discussing, confirmed, superseded, rejected, reopened
        supersedes_decision_id TEXT,
        occurred_at TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        valid_from TEXT NOT NULL,
        valid_to TEXT,
        superseded_by_event_id TEXT,
        extraction_method TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 1.0,
        validation_state TEXT NOT NULL DEFAULT 'unverified',
        is_user_confirmed INTEGER NOT NULL DEFAULT 0,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        source_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_decision_events_ws_dec ON decision_events(workspace_id, decision_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_decision_events_occurred ON decision_events(occurred_at);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS decisions (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        topic TEXT NOT NULL,
        normalized_topic TEXT NOT NULL,
        current_decision_text TEXT NOT NULL,
        current_status TEXT NOT NULL,
        proposed_by TEXT,
        confirmed_by_json TEXT NOT NULL DEFAULT '[]',
        superseded_by_decision_id TEXT,
        latest_event_id TEXT,
        occurred_at TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        valid_from TEXT NOT NULL,
        valid_to TEXT,
        extraction_method TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 1.0,
        validation_state TEXT NOT NULL DEFAULT 'unverified',
        is_user_confirmed INTEGER NOT NULL DEFAULT 0,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (latest_event_id) REFERENCES decision_events(id) ON DELETE SET NULL
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_decisions_workspace ON decisions(workspace_id);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS decision_evidence_links (
        decision_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        workspace_id TEXT NOT NULL,
        PRIMARY KEY (decision_id, evidence_id),
        FOREIGN KEY (decision_id) REFERENCES decisions(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)

    # 8. Milestones, DependencyEdges, and Graph Relations
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS milestones (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        title TEXT NOT NULL,
        target_date_raw TEXT,
        target_date_iso TEXT,
        actual_date_iso TEXT,
        status TEXT NOT NULL, -- planned, confirmed, completed, missed, superseded
        occurred_at TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        valid_from TEXT NOT NULL,
        valid_to TEXT,
        extraction_method TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 1.0,
        validation_state TEXT NOT NULL DEFAULT 'unverified',
        is_user_confirmed INTEGER NOT NULL DEFAULT 0,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        source_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS dependency_edges (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        from_task_id TEXT NOT NULL,
        to_task_id TEXT NOT NULL,
        dependency_type TEXT NOT NULL, -- blocks, requires, informs
        rationale TEXT,
        occurred_at TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        valid_from TEXT NOT NULL,
        valid_to TEXT,
        extraction_method TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 1.0,
        validation_state TEXT NOT NULL DEFAULT 'unverified',
        schema_version TEXT NOT NULL DEFAULT '1.0',
        source_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (from_task_id) REFERENCES tasks(id) ON DELETE CASCADE,
        FOREIGN KEY (to_task_id) REFERENCES tasks(id) ON DELETE CASCADE,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS graph_relations (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        subject_entity_id TEXT NOT NULL,
        predicate TEXT NOT NULL,
        object_entity_id TEXT NOT NULL,
        occurred_at TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        valid_from TEXT NOT NULL,
        valid_to TEXT,
        extraction_method TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 1.0,
        validation_state TEXT NOT NULL DEFAULT 'unverified',
        schema_version TEXT NOT NULL DEFAULT '1.0',
        source_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (subject_entity_id) REFERENCES entities(id) ON DELETE CASCADE,
        FOREIGN KEY (object_entity_id) REFERENCES entities(id) ON DELETE CASCADE,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE
    );
    """)

    # 9. QuerySessions, QueryTurns, Answers, AnswerEvidence
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS query_sessions (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        title TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS query_turns (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        workspace_id TEXT NOT NULL,
        question TEXT NOT NULL,
        language TEXT NOT NULL DEFAULT 'en',
        route_selected TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (session_id) REFERENCES query_sessions(id) ON DELETE CASCADE,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS answers (
        id TEXT PRIMARY KEY,
        turn_id TEXT NOT NULL,
        workspace_id TEXT NOT NULL,
        answer_text TEXT NOT NULL,
        result_status TEXT NOT NULL, -- SUPPORTED, PARTIAL, NOT_FOUND, CONFLICTED, STALE
        language TEXT NOT NULL DEFAULT 'en',
        confidence REAL NOT NULL DEFAULT 0.0,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        created_at TEXT NOT NULL,
        FOREIGN KEY (turn_id) REFERENCES query_turns(id) ON DELETE CASCADE,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS answer_evidence (
        id TEXT PRIMARY KEY,
        answer_id TEXT NOT NULL,
        workspace_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        claim_text TEXT,
        relevance_score REAL DEFAULT 1.0,
        FOREIGN KEY (answer_id) REFERENCES answers(id) ON DELETE CASCADE,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE
    );
    """)

    # 10. User Feedback, Reports, and Audit Events
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS user_feedback (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        answer_id TEXT NOT NULL,
        evidence_id TEXT,
        rating INTEGER, -- -1, 0, 1
        correction_text TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (answer_id) REFERENCES answers(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE SET NULL
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS reports (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        report_type TEXT NOT NULL, -- state_of_project, onboarding, meeting_agenda, risk_audit
        title TEXT NOT NULL,
        content_markdown TEXT NOT NULL,
        evidence_ids_json TEXT NOT NULL DEFAULT '[]',
        schema_version TEXT NOT NULL DEFAULT '1.0',
        created_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS audit_events (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        actor TEXT NOT NULL,
        action TEXT NOT NULL,
        target_type TEXT NOT NULL,
        target_id TEXT NOT NULL,
        previous_state_json TEXT,
        new_state_json TEXT,
        reason TEXT,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_workspace ON audit_events(workspace_id);")


@migration(3, "retrieval_and_embeddings")
def migrate_003_retrieval_and_embeddings(cursor: sqlite3.Cursor):
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS message_embeddings (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        source_id TEXT NOT NULL,
        message_id TEXT,
        block_id TEXT,
        model_name TEXT NOT NULL,
        model_version TEXT NOT NULL,
        dim INTEGER NOT NULL,
        vector_blob BLOB NOT NULL,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
        FOREIGN KEY (block_id) REFERENCES document_blocks(id) ON DELETE CASCADE,
        CHECK ((message_id IS NOT NULL AND block_id IS NULL) OR (message_id IS NULL AND block_id IS NOT NULL)),
        UNIQUE(workspace_id, message_id, block_id, model_name, model_version)
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_emb_ws_model ON message_embeddings(workspace_id, model_name, model_version);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS retrieval_logs (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        route_selected TEXT NOT NULL,
        parse_ms REAL NOT NULL,
        structured_ms REAL NOT NULL,
        lexical_ms REAL NOT NULL,
        dense_ms REAL NOT NULL,
        fusion_ms REAL NOT NULL,
        rerank_ms REAL NOT NULL,
        total_ms REAL NOT NULL,
        candidate_count INTEGER NOT NULL,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ret_logs_ws ON retrieval_logs(workspace_id);")


@migration(4, "assistant_extensions")
def migrate_004_assistant_extensions(cursor: sqlite3.Cursor):
    _add_column_if_missing(cursor, "answers", "claims_json TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(cursor, "answers", "related_context_json TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(cursor, "answers", "missing_info_json TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(cursor, "answers", "as_of_date TEXT")
    _add_column_if_missing(cursor, "answers", "resolved_question TEXT")
    _add_column_if_missing(cursor, "user_feedback", "feedback_type TEXT NOT NULL DEFAULT 'helpful'")


@migration(5, "extraction_tracking")
def migrate_005_extraction_tracking(cursor: sqlite3.Cursor):
    _add_column_if_missing(cursor, "extraction_runs", "unresolved_records_json TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(cursor, "tasks", "has_conflict INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "tasks", "conflict_notes TEXT")
    _add_column_if_missing(cursor, "decisions", "has_conflict INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "decisions", "conflict_notes TEXT")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS extraction_processed_messages (
        workspace_id TEXT NOT NULL,
        message_id TEXT NOT NULL,
        extraction_run_id TEXT NOT NULL,
        schema_version TEXT NOT NULL DEFAULT '1.0',
        processed_at TEXT NOT NULL,
        PRIMARY KEY (workspace_id, message_id, schema_version),
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
        FOREIGN KEY (extraction_run_id) REFERENCES extraction_runs(id) ON DELETE CASCADE
    );
    """)


@migration(6, "multimodal_and_version_confirmation")
def migrate_006_multimodal_and_version_confirmation(cursor: sqlite3.Cursor):
    _add_column_if_missing(cursor, "sources", "version_order_ambiguous INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "sources", "interpretation_status TEXT NOT NULL DEFAULT 'interpreted'")
    _add_column_if_missing(cursor, "source_versions", "is_authoritative INTEGER NOT NULL DEFAULT 1")
    _add_column_if_missing(cursor, "source_versions", "version_order_ambiguous INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "source_versions", "confirmed_by_user INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "source_versions", "version_note TEXT")


@migration(7, "temporal_threads_reactions_multilingual")
def migrate_007_phase9(cursor: sqlite3.Cursor):
    _add_column_if_missing(cursor, "messages", "language TEXT NOT NULL DEFAULT 'unknown'")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS message_reactions (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        source_id TEXT NOT NULL,
        source_version_id TEXT,
        target_message_id TEXT,
        target_excerpt TEXT,
        reacting_user TEXT NOT NULL,
        emoji TEXT NOT NULL,
        occurred_at TEXT,
        raw_line TEXT,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (target_message_id) REFERENCES messages(id) ON DELETE SET NULL
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reactions_ws ON message_reactions(workspace_id);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS discussion_threads (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        title TEXT NOT NULL,
        relationship_type TEXT NOT NULL,
        grouping_method TEXT NOT NULL,
        confidence REAL NOT NULL,
        evidence_reason TEXT NOT NULL,
        start_at TEXT,
        end_at TEXT,
        participants_json TEXT NOT NULL DEFAULT '[]',
        key_changes_json TEXT NOT NULL DEFAULT '[]',
        user_status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_threads_ws ON discussion_threads(workspace_id);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS discussion_thread_messages (
        id TEXT PRIMARY KEY,
        thread_id TEXT NOT NULL,
        workspace_id TEXT NOT NULL,
        message_id TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'member',
        relationship_type TEXT NOT NULL,
        confidence REAL NOT NULL,
        reason TEXT,
        is_removed INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (thread_id) REFERENCES discussion_threads(id) ON DELETE CASCADE,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_thread_msgs_tid ON discussion_thread_messages(thread_id);")


@migration(8, "graph_and_architecture_extensions")
def migrate_008_phase10(cursor: sqlite3.Cursor):
    _add_column_if_missing(cursor, "entities", "status_label TEXT NOT NULL DEFAULT 'mentioned'")
    _add_column_if_missing(cursor, "entities", "description TEXT")
    _add_column_if_missing(cursor, "entities", "source_id TEXT")
    _add_column_if_missing(cursor, "entities", "source_version_id TEXT")
    _add_column_if_missing(cursor, "entities", "is_user_confirmed INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "entities", "merged_into_entity_id TEXT")

    _add_column_if_missing(cursor, "graph_relations", "source_version_id TEXT")
    _add_column_if_missing(cursor, "graph_relations", "is_user_confirmed INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "graph_relations", "rationale TEXT")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_graph_rel_ws ON graph_relations(workspace_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_graph_rel_subj ON graph_relations(subject_entity_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_graph_rel_obj ON graph_relations(object_entity_id);")


@migration(9, "dependencies_milestones_and_workload")
def migrate_009_phase11(cursor: sqlite3.Cursor):
    # Extend dependency_edges for explicit vs inferred distinction, user review, and soft removal
    _add_column_if_missing(cursor, "dependency_edges", "is_inferred INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "dependency_edges", "is_user_confirmed INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "dependency_edges", "is_removed INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(cursor, "dependency_edges", "removed_reason TEXT")
    _add_column_if_missing(cursor, "dependency_edges", "source_version_id TEXT")
    _add_column_if_missing(cursor, "dependency_edges", "module_name TEXT")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_dep_edges_ws ON dependency_edges(workspace_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_dep_edges_from ON dependency_edges(from_task_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_dep_edges_to ON dependency_edges(to_task_id);")

    # Extend milestones for logical milestone grouping, deliverables, status notes, and version tracking
    _add_column_if_missing(cursor, "milestones", "milestone_key TEXT")
    _add_column_if_missing(cursor, "milestones", "expected_deliverables TEXT")
    _add_column_if_missing(cursor, "milestones", "status_note TEXT")
    _add_column_if_missing(cursor, "milestones", "superseded_by_event_id TEXT")
    _add_column_if_missing(cursor, "milestones", "source_version_id TEXT")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_milestones_ws ON milestones(workspace_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_milestones_key ON milestones(workspace_id, milestone_key);")

    # Append-only milestone_events table for chronological target/actual date and status history
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS milestone_events (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        milestone_id TEXT NOT NULL,
        milestone_key TEXT NOT NULL,
        event_type TEXT NOT NULL, -- PLANNED, DATE_CHANGED, CONFIRMED, DELIVERABLE_UPDATED, COMPLETION_CLAIMED, COMPLETED, BLOCKED, AT_RISK, USER_CORRECTED
        title TEXT NOT NULL,
        target_date_raw TEXT,
        target_date_iso TEXT,
        actual_date_iso TEXT,
        expected_deliverables TEXT,
        status_value TEXT NOT NULL,
        note TEXT,
        actor TEXT,
        occurred_at TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        extraction_method TEXT NOT NULL DEFAULT 'deterministic_rule',
        confidence REAL NOT NULL DEFAULT 1.0,
        validation_state TEXT NOT NULL DEFAULT 'validated',
        is_user_confirmed INTEGER NOT NULL DEFAULT 0,
        source_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (milestone_id) REFERENCES milestones(id) ON DELETE CASCADE,
        FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE,
        FOREIGN KEY (evidence_id) REFERENCES evidence_references(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_milestone_events_ws ON milestone_events(workspace_id, milestone_id);")

    # Optional module & explicit effort metadata on tasks (effort defaults NULL => 'effort unknown')
    _add_column_if_missing(cursor, "tasks", "module_name TEXT")
    _add_column_if_missing(cursor, "tasks", "effort_label TEXT")


@migration(10, "proactive_signals_and_freshness")
def migrate_010_phase12(cursor: sqlite3.Cursor):
    _add_column_if_missing(cursor, "workspace_settings", "stale_source_threshold_days INTEGER")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS proactive_signals (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        dedup_key TEXT NOT NULL,
        signal_type TEXT NOT NULL,
        severity TEXT NOT NULL, -- high, medium, low
        title TEXT NOT NULL,
        explanation TEXT NOT NULL,
        affected_entities_json TEXT NOT NULL DEFAULT '[]',
        evidence_ids_json TEXT NOT NULL DEFAULT '[]',
        detection_method TEXT NOT NULL,
        scope_reviewed TEXT NOT NULL,
        detected_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        source_freshness TEXT,
        status TEXT NOT NULL DEFAULT 'new', -- new, acknowledged, dismissed, snoozed, resolved
        snoozed_until TEXT,
        owner_name TEXT,
        recommended_next_action TEXT NOT NULL,
        resolved_at TEXT,
        resolution_note TEXT,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        UNIQUE(workspace_id, dedup_key)
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_signals_ws_status ON proactive_signals(workspace_id, status);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS signal_events (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        signal_id TEXT NOT NULL,
        event_type TEXT NOT NULL, -- DETECTED, RECOMPUTED, ACKNOWLEDGED, DISMISSED, SNOOZED, RESOLVED, REOPENED
        previous_status TEXT,
        new_status TEXT NOT NULL,
        actor TEXT NOT NULL DEFAULT 'system',
        note TEXT,
        resolution_evidence_id TEXT,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (signal_id) REFERENCES proactive_signals(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_signal_events_sid ON signal_events(signal_id);")


@migration(11, "smart_replies_agenda_onboarding_workflows")
def migrate_011_phase13(cursor: sqlite3.Cursor):
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS workflow_runs (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        workflow_type TEXT NOT NULL, -- smart_reply, meeting_agenda, onboarding_brief
        status TEXT NOT NULL, -- queued, running, completed, failed
        provider_mode TEXT NOT NULL DEFAULT 'deterministic_grounded',
        inputs_snapshot_json TEXT NOT NULL DEFAULT '{}',
        output_id TEXT,
        error_message TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_workflow_runs_ws ON workflow_runs(workspace_id, workflow_type);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS reply_drafts (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        run_id TEXT NOT NULL,
        target_type TEXT NOT NULL, -- message, thread, answer, custom
        target_id TEXT,
        target_excerpt TEXT NOT NULL,
        intent TEXT NOT NULL DEFAULT 'clarify',
        tone TEXT NOT NULL DEFAULT 'concise_professional',
        length_pref TEXT NOT NULL DEFAULT 'medium',
        language TEXT NOT NULL DEFAULT 'en',
        draft_text TEXT NOT NULL,
        edited_text TEXT,
        version INTEGER NOT NULL DEFAULT 1,
        parent_draft_id TEXT,
        source_ids_json TEXT NOT NULL DEFAULT '[]',
        evidence_ids_json TEXT NOT NULL DEFAULT '[]',
        claims_review_json TEXT NOT NULL DEFAULT '[]',
        uncertain_points_json TEXT NOT NULL DEFAULT '[]',
        contradictions_json TEXT NOT NULL DEFAULT '[]',
        insufficient_context INTEGER NOT NULL DEFAULT 0,
        is_copied INTEGER NOT NULL DEFAULT 0,
        copied_at TEXT,
        is_sent INTEGER NOT NULL DEFAULT 0, -- invariant: never auto-sent
        provider_notice TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (run_id) REFERENCES workflow_runs(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reply_drafts_ws ON reply_drafts(workspace_id);")

    # Extend existing reports table cleanly for versioned meeting agendas and onboarding briefs
    _add_column_if_missing(cursor, "reports", "run_id TEXT")
    _add_column_if_missing(cursor, "reports", "version INTEGER NOT NULL DEFAULT 1")
    _add_column_if_missing(cursor, "reports", "parent_report_id TEXT")
    _add_column_if_missing(cursor, "reports", "inputs_snapshot_json TEXT NOT NULL DEFAULT '{}'")
    _add_column_if_missing(cursor, "reports", "sections_json TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(cursor, "reports", "edited_markdown TEXT")
    _add_column_if_missing(cursor, "reports", "provider_notice TEXT")
    _add_column_if_missing(cursor, "reports", "updated_at TEXT")


@migration(12, "phase14_reports_exports_and_jobs")
def migrate_012_phase14(cursor: sqlite3.Cursor):
    _add_column_if_missing(cursor, "reports", "source_scope_json TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(cursor, "reports", "date_range_start TEXT")
    _add_column_if_missing(cursor, "reports", "date_range_end TEXT")
    _add_column_if_missing(cursor, "reports", "cutoff_date TEXT")
    _add_column_if_missing(cursor, "reports", "generator_version TEXT NOT NULL DEFAULT 'report-engine-1.0'")
    _add_column_if_missing(cursor, "reports", "data_snapshot_json TEXT NOT NULL DEFAULT '{}'")
    _add_column_if_missing(cursor, "reports", "status TEXT NOT NULL DEFAULT 'completed'")
    _add_column_if_missing(cursor, "reports", "tables_json TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(cursor, "reports", "recommendations_json TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(cursor, "reports", "missing_evidence_note TEXT")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reports_ws_type ON reports(workspace_id, report_type);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS report_jobs (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        report_type TEXT NOT NULL,
        report_id TEXT,
        status TEXT NOT NULL DEFAULT 'queued', -- queued, running, completed, failed
        total_steps INTEGER NOT NULL DEFAULT 4,
        completed_steps INTEGER NOT NULL DEFAULT 0,
        current_step TEXT,
        error_message TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_report_jobs_ws ON report_jobs(workspace_id);")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS report_exports (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        report_id TEXT NOT NULL,
        report_version INTEGER NOT NULL DEFAULT 1,
        format TEXT NOT NULL, -- md, pdf, csv
        filename TEXT NOT NULL,
        file_path TEXT NOT NULL,
        file_size INTEGER NOT NULL,
        content_hash TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
        FOREIGN KEY (report_id) REFERENCES reports(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_report_exports_rid ON report_exports(report_id);")


@migration(13, "phase16_hardening_cache_and_indexes")
def migrate_013_phase16(cursor: sqlite3.Cursor):
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS workspace_cache_state (
        workspace_id TEXT PRIMARY KEY,
        data_version INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_ws_active_ts ON messages(workspace_id, is_deleted, occurred_at);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_embeddings_ws_model ON message_embeddings(workspace_id, model_name, model_version);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_ws_status ON ingestion_jobs(workspace_id, status, created_at);")
    _add_column_if_missing(cursor, "ingestion_jobs", "error_code TEXT")
    _add_column_if_missing(cursor, "ingestion_jobs", "last_checkpoint INTEGER NOT NULL DEFAULT 0")


@migration(14, "phase16_embedding_join_indexes")
def migrate_014_phase16_indexes(cursor: sqlite3.Cursor):
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_embeddings_msg_id ON message_embeddings(message_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_embeddings_blk_id ON message_embeddings(block_id);")


def run_migrations(conn: sqlite3.Connection) -> list[str]:
    """Executes all pending migrations in order inside a transaction."""
    cursor = conn.cursor()
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        applied_at TEXT NOT NULL
    );
    """)
    cursor.execute("SELECT version FROM schema_migrations;")
    applied_versions = {row[0] for row in cursor.fetchall()}

    newly_applied: list[str] = []
    for version, name, func in sorted(MIGRATIONS, key=lambda x: x[0]):
        if version not in applied_versions:
            func(cursor)
            now = datetime.now(timezone.utc).isoformat()
            cursor.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?);",
                (version, name, now)
            )
            newly_applied.append(f"{version:03d}_{name}")
    return newly_applied
