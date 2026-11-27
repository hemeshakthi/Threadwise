import hashlib
import json
import uuid
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from src.backend.config import settings
from src.backend.database import get_db
from src.backend.models.source import SourceResponse, SourceVersionResponse, IngestionReport
from src.backend.models.message import ParserResult
from src.backend.parsers.whatsapp import WhatsAppParser
from src.backend.parsers.document import DocumentParser

PARSER_VERSION = "1.1"

class IngestionService:
    @staticmethod
    def _compute_hash(content: bytes) -> str:
        """Computes SHA-256 content hash."""
        return hashlib.sha256(content).hexdigest()

    @staticmethod
    def _detect_file_type(filename: str, content: bytes) -> str:
        """Detects whether file is a WhatsApp chat or a general document."""
        suffix = Path(filename).suffix.lower()
        if suffix == ".zip":
            return "zip"
        elif suffix in [".pdf"]:
            return "pdf"
        elif suffix in [".docx"]:
            return "docx"
        elif suffix in [".pptx"]:
            return "pptx"
        elif suffix in [".xlsx", ".xls"]:
            return "xlsx"
        elif suffix == ".csv":
            return "csv"
        elif suffix in [".md", ".markdown"]:
            return "markdown"
        elif suffix == ".txt":
            sample = content[:2000].decode("utf-8", errors="ignore")
            lines = sample.splitlines()
            for line in lines[:10]:
                if WhatsAppParser.ANDROID_PATTERN.match(line) or WhatsAppParser.IOS_PATTERN.match(line):
                    return "whatsapp"
            return "text"
        elif suffix in [".png", ".jpg", ".jpeg", ".webp"]:
            return "image"
        return "unknown"

    @classmethod
    def ingest_file(
        cls,
        workspace_id: str,
        filename: str,
        file_bytes: bytes,
        mime_type: str = "application/octet-stream"
    ) -> IngestionReport:
        """
        Validates, versions, saves, parses, and indexes a file into the workspace.
        Enforces idempotency: identical content_hash in workspace returns existing source.
        Changed content with same filename creates a new SourceVersion while preserving history.
        """
        # 1. Validation
        file_size = len(file_bytes)
        max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if file_size > max_bytes:
            raise ValueError(f"File size ({file_size} bytes) exceeds limit of {settings.MAX_UPLOAD_SIZE_MB}MB.")

        safe_filename = Path(filename).name
        suffix = Path(safe_filename).suffix.lower()
        if suffix not in settings.SUPPORTED_EXTENSIONS and suffix not in [".png", ".jpg", ".jpeg", ".webp"]:
            raise ValueError(f"Unsupported file extension: {suffix}")

        content_hash = cls._compute_hash(file_bytes)
        file_type = cls._detect_file_type(safe_filename, file_bytes)
        now = datetime.now(timezone.utc).isoformat()

        # 2. Idempotency Check (same workspace + same content_hash)
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT s.id, s.filename, s.current_version_id, s.version, s.status, s.file_type
                FROM sources s
                WHERE s.workspace_id = ? AND s.content_hash = ? AND s.status IN ('completed', 'partially_processed')
                """,
                (workspace_id, content_hash)
            )
            existing_dup = cursor.fetchone()
            if existing_dup:
                ver_id = existing_dup["current_version_id"]
                if ver_id:
                    cursor.execute("SELECT COUNT(*) FROM messages WHERE source_version_id = ?", (ver_id,))
                    m_count = cursor.fetchone()[0]
                    cursor.execute("SELECT COUNT(*) FROM document_blocks WHERE source_version_id = ?", (ver_id,))
                    b_count = cursor.fetchone()[0]
                    cursor.execute("SELECT DISTINCT sender FROM messages WHERE source_version_id = ? AND sender IS NOT NULL", (ver_id,))
                    parts = [r[0] for r in cursor.fetchall()]
                else:
                    cursor.execute("SELECT COUNT(*) FROM messages WHERE source_id = ?", (existing_dup["id"],))
                    m_count = cursor.fetchone()[0]
                    cursor.execute("SELECT COUNT(*) FROM document_blocks WHERE source_id = ?", (existing_dup["id"],))
                    b_count = cursor.fetchone()[0]
                    cursor.execute("SELECT DISTINCT sender FROM messages WHERE source_id = ? AND sender IS NOT NULL", (existing_dup["id"],))
                    parts = [r[0] for r in cursor.fetchall()]

                return IngestionReport(
                    source_id=existing_dup["id"],
                    source_version_id=ver_id,
                    version_number=existing_dup["version"],
                    filename=existing_dup["filename"],
                    file_type=existing_dup["file_type"],
                    status=existing_dup["status"],
                    total_messages=m_count,
                    total_blocks=b_count,
                    participants=parts,
                    is_duplicate=True,
                    warnings=["File already ingested in this workspace; skipping duplicate."]
                )

            # Check if a source with the same filename exists (version bump!)
            cursor.execute(
                "SELECT id, version FROM sources WHERE workspace_id = ? AND filename = ?",
                (workspace_id, safe_filename)
            )
            existing_by_name = cursor.fetchone()

        is_new_source = existing_by_name is None
        source_id = str(uuid.uuid4()) if is_new_source else existing_by_name["id"]
        version_number = 1 if is_new_source else existing_by_name["version"] + 1
        version_id = str(uuid.uuid4())
        job_id = str(uuid.uuid4())

        # 3. Store Original Immutable File on Disk under v{version_number}
        version_dir = settings.DATA_DIR / "workspaces" / workspace_id / "sources" / source_id / f"v{version_number}"
        version_dir.mkdir(parents=True, exist_ok=True)
        file_path = version_dir / safe_filename

        with open(file_path, "wb") as f:
            f.write(file_bytes)

        parse_target = file_path
        if file_type == "zip":
            with zipfile.ZipFile(file_path, "r") as zf:
                zf.extractall(version_dir)
                txt_candidates = list(version_dir.glob("*.txt"))
                if txt_candidates:
                    parse_target = txt_candidates[0]
                    file_type = "whatsapp"

        with get_db() as conn:
            cursor = conn.cursor()
            if is_new_source:
                cursor.execute(
                    """
                    INSERT INTO sources (
                        id, workspace_id, filename, file_type, mime_type, file_size,
                        content_hash, version, current_version_id, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'processing', ?, ?)
                    """,
                    (source_id, workspace_id, safe_filename, file_type, mime_type, file_size, content_hash, version_number, version_id, now, now)
                )
            else:
                cursor.execute(
                    """
                    UPDATE sources SET
                        file_type = ?, mime_type = ?, file_size = ?, content_hash = ?,
                        version = ?, current_version_id = ?, status = 'processing',
                        error_message = NULL, updated_at = ?
                    WHERE id = ? AND workspace_id = ?
                    """,
                    (file_type, mime_type, file_size, content_hash, version_number, version_id, now, source_id, workspace_id)
                )

            cursor.execute(
                """
                INSERT INTO source_versions (
                    id, source_id, workspace_id, version_number, content_hash,
                    file_size, storage_path, parser_version, status, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'processing', ?)
                """,
                (version_id, source_id, workspace_id, version_number, content_hash, file_size, str(file_path), PARSER_VERSION, now)
            )

            cursor.execute(
                """
                INSERT INTO ingestion_jobs (
                    id, workspace_id, source_id, source_version_id, status, parser_version, created_at
                ) VALUES (?, ?, ?, ?, 'processing', ?, ?)
                """,
                (job_id, workspace_id, source_id, version_id, PARSER_VERSION, now)
            )

        # 4. Parsing
        parse_result: ParserResult
        try:
            if file_type == "whatsapp":
                parser = WhatsAppParser()
                parse_result = parser.parse(parse_target)
            else:
                parser = DocumentParser()
                parse_result = parser.parse(parse_target)

            # 5. Store Immutable Messages / Blocks & Update FTS5
            recorded_at = datetime.now(timezone.utc).isoformat()
            total_records = len(parse_result.messages) + len(parse_result.blocks)

            with get_db() as conn:
                cursor = conn.cursor()

                # Remove older version entries from FTS5 active index so searches hit active version
                if not is_new_source:
                    cursor.execute("DELETE FROM fts_messages WHERE source_id = ? AND workspace_id = ?", (source_id, workspace_id))
                    cursor.execute("DELETE FROM fts_document_blocks WHERE source_id = ? AND workspace_id = ?", (source_id, workspace_id))

                for msg in parse_result.messages:
                    msg_id = str(uuid.uuid4())
                    occurred_at = msg.parsed_timestamp or msg.raw_timestamp
                    normalized_text = msg.content.lower().strip()
                    cursor.execute(
                        """
                        INSERT INTO messages (
                            id, source_id, source_version_id, workspace_id, line_start, line_end,
                            raw_timestamp, occurred_at, parsed_timestamp, recorded_at,
                            sender, content, normalized_content,
                            message_type, is_system, is_media, is_deleted, is_edited,
                            reply_to, metadata_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            msg_id, source_id, version_id, workspace_id, msg.line_start, msg.line_end,
                            msg.raw_timestamp, occurred_at, msg.parsed_timestamp, recorded_at,
                            msg.sender, msg.content, normalized_text,
                            msg.message_type, 1 if msg.is_system else 0, 1 if msg.is_media else 0,
                            1 if msg.is_deleted else 0, 1 if msg.is_edited else 0,
                            msg.reply_to, json.dumps(msg.metadata)
                        )
                    )
                    cursor.execute(
                        """
                        INSERT INTO fts_messages (message_id, source_id, workspace_id, sender, content)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (msg_id, source_id, workspace_id, msg.sender or "", msg.content)
                    )

                for blk in parse_result.blocks:
                    blk_id = str(uuid.uuid4())
                    cursor.execute(
                        """
                        INSERT INTO document_blocks (
                            id, source_id, source_version_id, workspace_id, block_type, page_number,
                            slide_number, sheet_name, cell_range, heading, content, recorded_at, metadata_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            blk_id, source_id, version_id, workspace_id, blk.block_type, blk.page_number,
                            blk.slide_number, blk.sheet_name, blk.cell_range, blk.heading,
                            blk.content, recorded_at, json.dumps(blk.metadata)
                        )
                    )
                    cursor.execute(
                        """
                        INSERT INTO fts_document_blocks (block_id, source_id, workspace_id, heading, content)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (blk_id, source_id, workspace_id, blk.heading or "", blk.content)
                    )

                status = "partially_processed" if parse_result.warnings else "completed"
                finished_at = datetime.now(timezone.utc).isoformat()

                cursor.execute(
                    """
                    UPDATE sources SET status = ?, warning_count = ?, updated_at = ?
                    WHERE id = ? AND workspace_id = ?
                    """,
                    (status, len(parse_result.warnings), finished_at, source_id, workspace_id)
                )
                cursor.execute(
                    """
                    UPDATE source_versions SET status = ?, warning_count = ?
                    WHERE id = ?
                    """,
                    (status, len(parse_result.warnings), version_id)
                )
                cursor.execute(
                    """
                    UPDATE ingestion_jobs
                    SET status = ?, total_records = ?, processed_records = ?, warnings_json = ?, finished_at = ?
                    WHERE id = ?
                    """,
                    (status, total_records, total_records, json.dumps(parse_result.warnings), finished_at, job_id)
                )

            return IngestionReport(
                source_id=source_id,
                source_version_id=version_id,
                version_number=version_number,
                filename=safe_filename,
                file_type=file_type,
                status=status,
                total_messages=len(parse_result.messages),
                total_blocks=len(parse_result.blocks),
                participants=parse_result.participants,
                date_range_start=parse_result.date_range_start,
                date_range_end=parse_result.date_range_end,
                warnings=parse_result.warnings,
                is_duplicate=False
            )

        except Exception as e:
            failed_at = datetime.now(timezone.utc).isoformat()
            with get_db() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE sources SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                    (str(e), failed_at, source_id)
                )
                cursor.execute(
                    "UPDATE source_versions SET status = 'failed', error_message = ? WHERE id = ?",
                    (str(e), version_id)
                )
                cursor.execute(
                    "UPDATE ingestion_jobs SET status = 'failed', error_message = ?, finished_at = ? WHERE id = ?",
                    (str(e), failed_at, job_id)
                )
            raise

    @staticmethod
    def list_sources(workspace_id: str) -> list[SourceResponse]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT 
                    s.id, s.workspace_id, s.filename, s.file_type, s.mime_type,
                    s.file_size, s.content_hash, s.version, s.current_version_id, s.status, s.error_message,
                    s.warning_count, s.created_at, s.updated_at,
                    (SELECT COUNT(*) FROM messages m WHERE m.source_id = s.id AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)) +
                    (SELECT COUNT(*) FROM document_blocks d WHERE d.source_id = s.id AND (s.current_version_id IS NULL OR d.source_version_id = s.current_version_id)) as record_count
                FROM sources s
                WHERE s.workspace_id = ?
                ORDER BY s.created_at DESC
                """,
                (workspace_id,)
            )
            rows = cursor.fetchall()

        return [SourceResponse(**dict(r)) for r in rows]

    @staticmethod
    def get_source(workspace_id: str, source_id: str) -> SourceResponse | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT 
                    s.id, s.workspace_id, s.filename, s.file_type, s.mime_type,
                    s.file_size, s.content_hash, s.version, s.current_version_id, s.status, s.error_message,
                    s.warning_count, s.created_at, s.updated_at,
                    (SELECT COUNT(*) FROM messages m WHERE m.source_id = s.id AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)) +
                    (SELECT COUNT(*) FROM document_blocks d WHERE d.source_id = s.id AND (s.current_version_id IS NULL OR d.source_version_id = s.current_version_id)) as record_count
                FROM sources s
                WHERE s.workspace_id = ? AND s.id = ?
                """,
                (workspace_id, source_id)
            )
            row = cursor.fetchone()
        return SourceResponse(**dict(row)) if row else None

    @staticmethod
    def list_source_versions(workspace_id: str, source_id: str) -> list[SourceVersionResponse]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM source_versions
                WHERE workspace_id = ? AND source_id = ?
                ORDER BY version_number DESC
                """,
                (workspace_id, source_id)
            )
            rows = cursor.fetchall()
        return [SourceVersionResponse(**dict(r)) for r in rows]

    @staticmethod
    def delete_source(workspace_id: str, source_id: str) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM fts_messages WHERE source_id = ? AND workspace_id = ?", (source_id, workspace_id))
            cursor.execute("DELETE FROM fts_document_blocks WHERE source_id = ? AND workspace_id = ?", (source_id, workspace_id))
            cursor.execute("DELETE FROM sources WHERE workspace_id = ? AND id = ?", (workspace_id, source_id))
            affected = cursor.rowcount > 0

        source_dir = settings.DATA_DIR / "workspaces" / workspace_id / "sources" / source_id
        if source_dir.exists():
            shutil.rmtree(source_dir, ignore_errors=True)
        return affected
