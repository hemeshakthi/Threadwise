import hashlib
import json
import uuid
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from src.backend.config import settings
from src.backend.database import get_db
from src.backend.models.source import SourceResponse, IngestionReport, IngestionJobResponse
from src.backend.models.message import ParserResult, ChatMessage, DocumentBlock
from src.backend.parsers.whatsapp import WhatsAppParser
from src.backend.parsers.document import DocumentParser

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
            # Inspect first 1000 bytes for WhatsApp timestamp patterns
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
        Validates, saves, parses, and indexes a file into the workspace.
        Enforces idempotency: identical files are not re-parsed.
        """
        # 1. Validation
        file_size = len(file_bytes)
        max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if file_size > max_bytes:
            raise ValueError(f"File size ({file_size} bytes) exceeds limit of {settings.MAX_UPLOAD_SIZE_MB}MB.")

        suffix = Path(filename).suffix.lower()
        if suffix not in settings.SUPPORTED_EXTENSIONS and suffix not in [".png", ".jpg", ".jpeg", ".webp"]:
            raise ValueError(f"Unsupported file extension: {suffix}")

        content_hash = cls._compute_hash(file_bytes)
        file_type = cls._detect_file_type(filename, file_bytes)

        # 2. Idempotency Check
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, filename, status, warning_count FROM sources
                WHERE workspace_id = ? AND content_hash = ? AND status = 'completed'
                """,
                (workspace_id, content_hash)
            )
            existing = cursor.fetchone()
            if existing:
                # Return existing report
                cursor.execute("SELECT COUNT(*) FROM messages WHERE source_id = ?", (existing["id"],))
                m_count = cursor.fetchone()[0]
                cursor.execute("SELECT COUNT(*) FROM document_blocks WHERE source_id = ?", (existing["id"],))
                b_count = cursor.fetchone()[0]
                cursor.execute("SELECT DISTINCT sender FROM messages WHERE source_id = ? AND sender IS NOT NULL", (existing["id"],))
                parts = [r[0] for r in cursor.fetchall()]

                return IngestionReport(
                    source_id=existing["id"],
                    filename=existing["filename"],
                    file_type=file_type,
                    status="completed",
                    total_messages=m_count,
                    total_blocks=b_count,
                    participants=parts,
                    is_duplicate=True,
                    warnings=["File already ingested in this workspace; skipping duplicate."]
                )

        # 3. Create Source Record & Store Original File
        source_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        source_dir = settings.DATA_DIR / "workspaces" / workspace_id / "sources" / source_id
        source_dir.mkdir(parents=True, exist_ok=True)
        file_path = source_dir / filename

        with open(file_path, "wb") as f:
            f.write(file_bytes)

        # Handle ZIP exports (e.g. WhatsApp export with media)
        parse_target = file_path
        if file_type == "zip":
            with zipfile.ZipFile(file_path, "r") as zf:
                zf.extractall(source_dir)
                txt_candidates = [p for p in source_dir.glob("*.txt")]
                if txt_candidates:
                    parse_target = txt_candidates[0]
                    file_type = "whatsapp"
                else:
                    file_type = "zip"

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO sources (
                    id, workspace_id, filename, file_type, mime_type, file_size,
                    content_hash, version, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'processing', ?, ?)
                """,
                (source_id, workspace_id, filename, file_type, mime_type, file_size, content_hash, 1, now, now)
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

            # 5. Database Insertion in Transaction
            with get_db() as conn:
                cursor = conn.cursor()

                # Insert chat messages
                for msg in parse_result.messages:
                    msg_id = str(uuid.uuid4())
                    cursor.execute(
                        """
                        INSERT INTO messages (
                            id, source_id, workspace_id, line_start, line_end,
                            raw_timestamp, parsed_timestamp, sender, content,
                            message_type, is_system, is_media, is_deleted, is_edited,
                            reply_to, metadata_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            msg_id, source_id, workspace_id, msg.line_start, msg.line_end,
                            msg.raw_timestamp, msg.parsed_timestamp, msg.sender, msg.content,
                            msg.message_type, 1 if msg.is_system else 0, 1 if msg.is_media else 0,
                            1 if msg.is_deleted else 0, 1 if msg.is_edited else 0,
                            msg.reply_to, json.dumps(msg.metadata)
                        )
                    )
                    # Index in FTS5
                    cursor.execute(
                        """
                        INSERT INTO fts_messages (message_id, source_id, workspace_id, sender, content)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (msg_id, source_id, workspace_id, msg.sender or "", msg.content)
                    )

                # Insert document blocks
                for blk in parse_result.blocks:
                    blk_id = str(uuid.uuid4())
                    cursor.execute(
                        """
                        INSERT INTO document_blocks (
                            id, source_id, workspace_id, block_type, page_number,
                            slide_number, sheet_name, cell_range, heading, content, metadata_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            blk_id, source_id, workspace_id, blk.block_type, blk.page_number,
                            blk.slide_number, blk.sheet_name, blk.cell_range, blk.heading,
                            blk.content, json.dumps(blk.metadata)
                        )
                    )
                    # Index in FTS5
                    cursor.execute(
                        """
                        INSERT INTO fts_document_blocks (block_id, source_id, workspace_id, heading, content)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (blk_id, source_id, workspace_id, blk.heading or "", blk.content)
                    )

                # Update source status to completed
                status = "partially_processed" if parse_result.warnings else "completed"
                cursor.execute(
                    """
                    UPDATE sources
                    SET status = ?, warning_count = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (status, len(parse_result.warnings), datetime.now(timezone.utc).isoformat(), source_id)
                )

            return IngestionReport(
                source_id=source_id,
                filename=filename,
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
            # Mark source as failed
            with get_db() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE sources
                    SET status = 'failed', error_message = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (str(e), datetime.now(timezone.utc).isoformat(), source_id)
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
                    s.file_size, s.content_hash, s.version, s.status, s.error_message,
                    s.warning_count, s.created_at, s.updated_at,
                    (SELECT COUNT(*) FROM messages m WHERE m.source_id = s.id) +
                    (SELECT COUNT(*) FROM document_blocks d WHERE d.source_id = s.id) as record_count
                FROM sources s
                WHERE s.workspace_id = ?
                ORDER BY s.created_at DESC
                """,
                (workspace_id,)
            )
            rows = cursor.fetchall()

        return [
            SourceResponse(
                id=r["id"],
                workspace_id=r["workspace_id"],
                filename=r["filename"],
                file_type=r["file_type"],
                mime_type=r["mime_type"],
                file_size=r["file_size"],
                content_hash=r["content_hash"],
                version=r["version"],
                status=r["status"],
                error_message=r["error_message"],
                warning_count=r["warning_count"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
                record_count=r["record_count"]
            )
            for r in rows
        ]

    @staticmethod
    def get_source(workspace_id: str, source_id: str) -> SourceResponse | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT 
                    s.id, s.workspace_id, s.filename, s.file_type, s.mime_type,
                    s.file_size, s.content_hash, s.version, s.status, s.error_message,
                    s.warning_count, s.created_at, s.updated_at,
                    (SELECT COUNT(*) FROM messages m WHERE m.source_id = s.id) +
                    (SELECT COUNT(*) FROM document_blocks d WHERE d.source_id = s.id) as record_count
                FROM sources s
                WHERE s.workspace_id = ? AND s.id = ?
                """,
                (workspace_id, source_id)
            )
            row = cursor.fetchone()

        if not row:
            return None

        return SourceResponse(
            id=row["id"],
            workspace_id=row["workspace_id"],
            filename=row["filename"],
            file_type=row["file_type"],
            mime_type=row["mime_type"],
            file_size=row["file_size"],
            content_hash=row["content_hash"],
            version=row["version"],
            status=row["status"],
            error_message=row["error_message"],
            warning_count=row["warning_count"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            record_count=row["record_count"]
        )

    @staticmethod
    def delete_source(workspace_id: str, source_id: str) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            # Clean up FTS tables first
            cursor.execute("DELETE FROM fts_messages WHERE source_id = ?", (source_id,))
            cursor.execute("DELETE FROM fts_document_blocks WHERE source_id = ?", (source_id,))
            cursor.execute("DELETE FROM sources WHERE workspace_id = ? AND id = ?", (workspace_id, source_id))
            affected = cursor.rowcount > 0

        # Remove file on disk
        source_dir = settings.DATA_DIR / "workspaces" / workspace_id / "sources" / source_id
        if source_dir.exists():
            shutil.rmtree(source_dir, ignore_errors=True)

        return affected
