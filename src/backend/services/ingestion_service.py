import hashlib
import json
import time
import uuid
import shutil
from datetime import datetime, timezone
from pathlib import Path
from src.backend.config import settings
from src.backend.database import get_db
from src.backend.security import redact_secrets, safe_extract_zip, validate_upload_security
from src.backend.telemetry import telemetry, workspace_cache
from src.backend.models.source import SourceResponse, SourceVersionResponse, IngestionReport
from src.backend.models.message import ParserResult
from src.backend.parsers.whatsapp import WhatsAppParser
from src.backend.parsers.multilingual import detect_message_language, normalize_multilingual_text
from src.backend.parsers.document import (
    DocumentParser,
    AUDIO_EXTENSIONS,
    VIDEO_EXTENSIONS,
    IMAGE_EXTENSIONS,
)

PARSER_VERSION = "1.2"


def _extract_version_hints(text: str) -> tuple[tuple[int, ...] | None, str | None]:
    """Extracts explicit version tuple (e.g. v2.1 -> (2,1)) or ISO date from document header."""
    import re
    head = text[:1500]
    ver_match = re.search(r"\b(?:version|ver|v)\s*[:=#]?\s*(\d+(?:\.\d+)*)\b", head, re.IGNORECASE)
    ver_tuple = tuple(int(p) for p in ver_match.group(1).split(".")) if ver_match else None
    date_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", head)
    date_str = date_match.group(1) if date_match else None
    return ver_tuple, date_str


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
        elif suffix == ".pdf":
            return "pdf"
        elif suffix == ".docx":
            return "docx"
        elif suffix == ".pptx":
            return "pptx"
        elif suffix in [".xlsx", ".xls"]:
            return "xlsx"
        elif suffix == ".csv":
            return "csv"
        elif suffix in [".md", ".markdown"]:
            return "markdown"
        elif suffix == ".json":
            return "json"
        elif suffix == ".txt":
            sample = content[:2000].decode("utf-8", errors="ignore")
            lines = sample.splitlines()
            for line in lines[:10]:
                if WhatsAppParser.ANDROID_PATTERN.match(line) or WhatsAppParser.IOS_PATTERN.match(line):
                    return "whatsapp"
            return "text"
        elif suffix in IMAGE_EXTENSIONS:
            return "image"
        elif suffix in AUDIO_EXTENSIONS:
            return "audio"
        elif suffix in VIDEO_EXTENSIONS:
            return "video"
        return "unknown"

    @classmethod
    def _detect_ambiguous_version_order(
        cls,
        new_bytes: bytes,
        old_version_path: str | None,
        explicit_ambiguous: bool = False,
    ) -> bool:
        """Returns True if version order conflicts with the currently authoritative version."""
        if explicit_ambiguous:
            return True
        if not old_version_path or not Path(old_version_path).exists():
            return False
        try:
            old_text = Path(old_version_path).read_bytes()[:2000].decode("utf-8", errors="ignore")
            new_text = new_bytes[:2000].decode("utf-8", errors="ignore")
            old_ver, old_date = _extract_version_hints(old_text)
            new_ver, new_date = _extract_version_hints(new_text)
            if old_ver and new_ver and new_ver < old_ver:
                return True
            if old_date and new_date and new_date < old_date:
                return True
        except Exception:
            pass
        return False

    @classmethod
    def ingest_file(
        cls,
        workspace_id: str,
        filename: str,
        file_bytes: bytes,
        mime_type: str = "application/octet-stream",
        version_order_ambiguous: bool = False,
    ) -> IngestionReport:
        """
        Validates, versions, saves, parses, and indexes a file into the workspace.
        Enforces idempotency: identical content_hash in workspace returns existing source.
        Changed content with same filename creates a new SourceVersion while preserving history.
        If version order is ambiguous, retains the previous authoritative version until user confirms.
        """
        # 1. Validation (extension, size, MIME, magic-byte signature, traversal)
        t_ingest_start = time.perf_counter()
        telemetry.incr("ingestion_count")
        safe_filename = validate_upload_security(filename, file_bytes, mime_type)
        file_size = len(file_bytes)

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
                "SELECT id, version, current_version_id FROM sources WHERE workspace_id = ? AND filename = ?",
                (workspace_id, safe_filename)
            )
            existing_by_name = cursor.fetchone()
            old_ver_path = None
            if existing_by_name and existing_by_name["current_version_id"]:
                cursor.execute("SELECT storage_path FROM source_versions WHERE id = ?", (existing_by_name["current_version_id"],))
                ov = cursor.fetchone()
                old_ver_path = ov["storage_path"] if ov else None

        is_new_source = existing_by_name is None
        source_id = str(uuid.uuid4()) if is_new_source else existing_by_name["id"]
        prev_authoritative_ver_id = None if is_new_source else existing_by_name["current_version_id"]
        version_number = 1 if is_new_source else existing_by_name["version"] + 1
        version_id = str(uuid.uuid4())
        job_id = str(uuid.uuid4())
        is_ambiguous = (
            cls._detect_ambiguous_version_order(file_bytes, old_ver_path, version_order_ambiguous)
            if not is_new_source
            else False
        )
        make_authoritative = is_new_source or not is_ambiguous
        active_ver_to_set = version_id if make_authoritative else prev_authoritative_ver_id

        # 3. Store Original Immutable File on Disk under v{version_number}
        version_dir = settings.DATA_DIR / "workspaces" / workspace_id / "sources" / source_id / f"v{version_number}"
        version_dir.mkdir(parents=True, exist_ok=True)
        file_path = version_dir / safe_filename

        with open(file_path, "wb") as f:
            f.write(file_bytes)

        parse_target = file_path
        if file_type == "zip":
            try:
                extracted_txt = safe_extract_zip(file_path, version_dir)
                if extracted_txt:
                    parse_target = extracted_txt
                    file_type = "whatsapp"
            except Exception:
                shutil.rmtree(version_dir, ignore_errors=True)
                raise

        with get_db() as conn:
            cursor = conn.cursor()
            if is_new_source:
                cursor.execute(
                    """
                    INSERT INTO sources (
                        id, workspace_id, filename, file_type, mime_type, file_size,
                        content_hash, version, current_version_id, status,
                        version_order_ambiguous, interpretation_status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'processing', 0, 'interpreted', ?, ?)
                    """,
                    (source_id, workspace_id, safe_filename, file_type, mime_type, file_size, content_hash, version_number, version_id, now, now)
                )
            else:
                if make_authoritative:
                    cursor.execute(
                        "UPDATE source_versions SET is_authoritative = 0 WHERE source_id = ? AND workspace_id = ?",
                        (source_id, workspace_id)
                    )
                cursor.execute(
                    """
                    UPDATE sources SET
                        file_type = ?, mime_type = ?, file_size = ?, content_hash = ?,
                        version = ?, current_version_id = ?, status = 'processing',
                        version_order_ambiguous = ?, error_message = NULL, updated_at = ?
                    WHERE id = ? AND workspace_id = ?
                    """,
                    (file_type, mime_type, file_size, content_hash, version_number, active_ver_to_set, 1 if is_ambiguous else 0, now, source_id, workspace_id)
                )

            cursor.execute(
                """
                INSERT INTO source_versions (
                    id, source_id, workspace_id, version_number, content_hash,
                    file_size, storage_path, parser_version, status,
                    is_authoritative, version_order_ambiguous, confirmed_by_user, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'processing', ?, ?, 0, ?)
                """,
                (
                    version_id, source_id, workspace_id, version_number, content_hash,
                    file_size, str(file_path), PARSER_VERSION,
                    1 if make_authoritative else 0, 1 if is_ambiguous else 0, now
                )
            )

            cursor.execute(
                """
                INSERT INTO ingestion_jobs (
                    id, workspace_id, source_id, source_version_id, status, parser_version, created_at
                ) VALUES (?, ?, ?, ?, 'processing', ?, ?)
                """,
                (job_id, workspace_id, source_id, version_id, PARSER_VERSION, now)
            )

        # 4. Parsing & Timing
        parse_result: ParserResult
        try:
            t_parse_start = time.perf_counter()
            if file_type == "whatsapp":
                parser = WhatsAppParser()
                parse_result = parser.parse(parse_target)
            else:
                parser = DocumentParser()
                parse_result = parser.parse(parse_target)
            parse_ms = round((time.perf_counter() - t_parse_start) * 1000, 3)
            telemetry.record_timing("parse_ms", parse_ms)

            warnings_list = list(parse_result.warnings)
            if is_ambiguous:
                warnings_list.append(
                    f"Version order is ambiguous between v{version_number - 1} and v{version_number}; "
                    f"retained v{version_number - 1} as authoritative until user confirmation."
                )

            # 5. Store Immutable Messages / Blocks & Update FTS5 in batches
            t_db_start = time.perf_counter()
            recorded_at = datetime.now(timezone.utc).isoformat()
            total_records = len(parse_result.messages) + len(parse_result.blocks)

            msg_rows: list[tuple] = []
            fts_msg_rows: list[tuple] = []
            inserted_msgs: list[tuple[str, str, str | None]] = []
            for msg in parse_result.messages:
                msg_id = str(uuid.uuid4())
                occurred_at = msg.parsed_timestamp or msg.raw_timestamp
                lang = detect_message_language(msg.content)
                normalized_text = normalize_multilingual_text(msg.content)
                msg_rows.append((
                    msg_id, source_id, version_id, workspace_id, msg.line_start, msg.line_end,
                    msg.raw_timestamp, occurred_at, msg.parsed_timestamp, recorded_at,
                    msg.sender, msg.content, normalized_text, lang,
                    msg.message_type, 1 if msg.is_system else 0, 1 if msg.is_media else 0,
                    1 if msg.is_deleted else 0, 1 if msg.is_edited else 0,
                    msg.reply_to, json.dumps(msg.metadata)
                ))
                inserted_msgs.append((msg_id, msg.content, occurred_at))
                if make_authoritative:
                    fts_msg_rows.append((msg_id, source_id, workspace_id, msg.sender or "", normalized_text))

            rx_rows: list[tuple] = []
            for msg in parse_result.messages:
                rx = msg.metadata.get("reaction_event")
                if rx:
                    t_excerpt = rx.get("target_excerpt", "")
                    target_msg_id = next(
                        (mid for mid, mtxt, _ in inserted_msgs if t_excerpt and t_excerpt.lower() in mtxt.lower() and mid != ""),
                        None,
                    )
                    rx_rows.append((
                        str(uuid.uuid4()), workspace_id, source_id, version_id, target_msg_id,
                        t_excerpt, rx["reacting_user"], rx["emoji"],
                        msg.parsed_timestamp or msg.raw_timestamp, msg.content, recorded_at,
                    ))

            blk_rows: list[tuple] = []
            fts_blk_rows: list[tuple] = []
            for blk in parse_result.blocks:
                blk_id = str(uuid.uuid4())
                blk_rows.append((
                    blk_id, source_id, version_id, workspace_id, blk.block_type, blk.page_number,
                    blk.slide_number, blk.sheet_name, blk.cell_range, blk.heading,
                    blk.content, recorded_at, json.dumps(blk.metadata)
                ))
                if make_authoritative:
                    fts_blk_rows.append((blk_id, source_id, workspace_id, blk.heading or "", blk.content))

            with get_db() as conn:
                cursor = conn.cursor()

                if not is_new_source and make_authoritative:
                    cursor.execute("DELETE FROM fts_messages WHERE source_id = ? AND workspace_id = ?", (source_id, workspace_id))
                    cursor.execute("DELETE FROM fts_document_blocks WHERE source_id = ? AND workspace_id = ?", (source_id, workspace_id))

                if msg_rows:
                    cursor.executemany(
                        """
                        INSERT INTO messages (
                            id, source_id, source_version_id, workspace_id, line_start, line_end,
                            raw_timestamp, occurred_at, parsed_timestamp, recorded_at,
                            sender, content, normalized_content, language,
                            message_type, is_system, is_media, is_deleted, is_edited,
                            reply_to, metadata_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        msg_rows,
                    )
                if fts_msg_rows:
                    cursor.executemany(
                        "INSERT INTO fts_messages (message_id, source_id, workspace_id, sender, content) VALUES (?, ?, ?, ?, ?)",
                        fts_msg_rows,
                    )
                if rx_rows:
                    cursor.executemany(
                        """
                        INSERT INTO message_reactions (
                            id, workspace_id, source_id, source_version_id, target_message_id,
                            target_excerpt, reacting_user, emoji, occurred_at, raw_line, recorded_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        rx_rows,
                    )
                if blk_rows:
                    cursor.executemany(
                        """
                        INSERT INTO document_blocks (
                            id, source_id, source_version_id, workspace_id, block_type, page_number,
                            slide_number, sheet_name, cell_range, heading, content, recorded_at, metadata_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        blk_rows,
                    )
                if fts_blk_rows:
                    cursor.executemany(
                        "INSERT INTO fts_document_blocks (block_id, source_id, workspace_id, heading, content) VALUES (?, ?, ?, ?, ?)",
                        fts_blk_rows,
                    )

                status = "partially_processed" if warnings_list else "completed"
                interp_status = parse_result.interpretation_status
                finished_at = datetime.now(timezone.utc).isoformat()

                cursor.execute(
                    """
                    UPDATE sources SET status = ?, interpretation_status = ?, warning_count = ?, updated_at = ?
                    WHERE id = ? AND workspace_id = ?
                    """,
                    (status, interp_status, len(warnings_list), finished_at, source_id, workspace_id)
                )
                cursor.execute(
                    """
                    UPDATE source_versions SET status = ?, warning_count = ?
                    WHERE id = ?
                    """,
                    (status, len(warnings_list), version_id)
                )
                cursor.execute(
                    """
                    UPDATE ingestion_jobs
                    SET status = ?, total_records = ?, processed_records = ?, last_checkpoint = ?, warnings_json = ?, finished_at = ?
                    WHERE id = ?
                    """,
                    (status, total_records, total_records, total_records, json.dumps(warnings_list), finished_at, job_id)
                )

            db_ingest_ms = round((time.perf_counter() - t_db_start) * 1000, 3)
            telemetry.record_timing("db_ingest_ms", db_ingest_ms)
            workspace_cache.invalidate_workspace(workspace_id)

            # Recompute extraction & proactive signals if this workspace already tracks intelligence
            with get_db() as conn:
                c2 = conn.cursor()
                c2.execute("SELECT COUNT(*) FROM proactive_signals WHERE workspace_id = ?", (workspace_id,))
                has_signals = c2.fetchone()[0] > 0
                c2.execute("SELECT COUNT(*) FROM extraction_runs WHERE workspace_id = ?", (workspace_id,))
                has_extractions = c2.fetchone()[0] > 0
            if has_signals or has_extractions:
                try:
                    from src.backend.services.extraction_service import ExtractionService
                    from src.backend.services.signal_service import SignalService
                    ExtractionService.run_incremental(workspace_id, source_id=source_id)
                    if has_signals:
                        SignalService.recompute_signals(workspace_id)
                except Exception:
                    pass

            total_ingest_ms = round((time.perf_counter() - t_ingest_start) * 1000, 3)
            telemetry.record_timing("ingestion_total_ms", total_ingest_ms)
            telemetry.log_event(
                "ingestion_completed",
                workspace_id=workspace_id,
                source_id=source_id,
                status=status,
                timings_ms={"parse_ms": parse_ms, "db_ingest_ms": db_ingest_ms, "total_ms": total_ingest_ms},
                meta={"file_type": file_type, "version": version_number, "records": total_records, "warnings": len(warnings_list)},
            )

            return IngestionReport(
                source_id=source_id,
                source_version_id=version_id,
                version_number=version_number,
                filename=safe_filename,
                file_type=file_type,
                status=status,
                interpretation_status=interp_status,
                version_order_ambiguous=is_ambiguous,
                total_messages=len(parse_result.messages),
                total_blocks=len(parse_result.blocks),
                participants=parse_result.participants,
                date_range_start=parse_result.date_range_start,
                date_range_end=parse_result.date_range_end,
                warnings=warnings_list,
                is_duplicate=False
            )

        except Exception as e:
            failed_at = datetime.now(timezone.utc).isoformat()
            safe_err = redact_secrets(str(e))
            err_code = "UNSUPPORTED_FILE" if "Unsupported" in safe_err else "INGESTION_FAILED"
            telemetry.incr("ingestion_failures")
            telemetry.log_event(
                "ingestion_failed",
                level="ERROR",
                workspace_id=workspace_id,
                source_id=source_id,
                status="failed",
                meta={"error_code": err_code, "error": safe_err},
            )
            with get_db() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE sources SET status = 'failed', interpretation_status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                    (safe_err, failed_at, source_id)
                )
                cursor.execute(
                    "UPDATE source_versions SET status = 'failed', error_message = ? WHERE id = ?",
                    (safe_err, version_id)
                )
                cursor.execute(
                    "UPDATE ingestion_jobs SET status = 'failed', error_code = ?, error_message = ?, finished_at = ? WHERE id = ?",
                    (err_code, safe_err, failed_at, job_id)
                )
            workspace_cache.invalidate_workspace(workspace_id)
            raise

    @staticmethod
    def _rebuild_active_fts_for_source(workspace_id: str, source_id: str, version_id: str) -> None:
        """Rebuilds FTS5 index entries for the authoritative version of a source."""
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM fts_messages WHERE source_id = ? AND workspace_id = ?", (source_id, workspace_id))
            cursor.execute("DELETE FROM fts_document_blocks WHERE source_id = ? AND workspace_id = ?", (source_id, workspace_id))
            cursor.execute(
                "SELECT id, sender, content FROM messages WHERE workspace_id = ? AND source_id = ? AND source_version_id = ?",
                (workspace_id, source_id, version_id),
            )
            for m in cursor.fetchall():
                cursor.execute(
                    "INSERT INTO fts_messages (message_id, source_id, workspace_id, sender, content) VALUES (?, ?, ?, ?, ?)",
                    (m["id"], source_id, workspace_id, m["sender"] or "", m["content"]),
                )
            cursor.execute(
                "SELECT id, heading, content FROM document_blocks WHERE workspace_id = ? AND source_id = ? AND source_version_id = ?",
                (workspace_id, source_id, version_id),
            )
            for b in cursor.fetchall():
                cursor.execute(
                    "INSERT INTO fts_document_blocks (block_id, source_id, workspace_id, heading, content) VALUES (?, ?, ?, ?, ?)",
                    (b["id"], source_id, workspace_id, b["heading"] or "", b["content"]),
                )

    @classmethod
    def confirm_authoritative_version(cls, workspace_id: str, source_id: str, version_id: str) -> SourceResponse:
        """User explicitly confirms which SourceVersion is authoritative, updating FTS5 index."""
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM source_versions WHERE id = ? AND source_id = ? AND workspace_id = ?",
                (version_id, source_id, workspace_id),
            )
            ver = cursor.fetchone()
            if not ver:
                raise ValueError("Source version not found in this workspace.")

            cursor.execute(
                "UPDATE source_versions SET is_authoritative = 0 WHERE source_id = ? AND workspace_id = ?",
                (source_id, workspace_id),
            )
            cursor.execute(
                "UPDATE source_versions SET is_authoritative = 1, version_order_ambiguous = 0, confirmed_by_user = 1 WHERE id = ?",
                (version_id,),
            )
            cursor.execute(
                """
                UPDATE sources SET
                    current_version_id = ?, content_hash = ?, file_size = ?,
                    version_order_ambiguous = 0, updated_at = ?
                WHERE id = ? AND workspace_id = ?
                """,
                (version_id, ver["content_hash"], ver["file_size"], now, source_id, workspace_id),
            )
        cls._rebuild_active_fts_for_source(workspace_id, source_id, version_id)
        workspace_cache.invalidate_workspace(workspace_id)
        src = cls.get_source(workspace_id, source_id)
        assert src is not None
        return src

    @classmethod
    def retry_source(cls, workspace_id: str, source_id: str, version_id: str | None = None) -> IngestionReport:
        """Re-runs parsing and indexing on a stored source version (e.g. after OCR/transcription configuration or transient failure)."""
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM sources WHERE id = ? AND workspace_id = ?", (source_id, workspace_id))
            src = cursor.fetchone()
            if not src:
                raise ValueError("Source not found in workspace.")
            target_vid = version_id or src["current_version_id"]
            cursor.execute(
                "SELECT * FROM source_versions WHERE id = ? AND source_id = ? AND workspace_id = ?",
                (target_vid, source_id, workspace_id),
            )
            ver = cursor.fetchone()
            if not ver:
                raise ValueError("Target source version not found.")

        storage_path = Path(ver["storage_path"])
        if not storage_path.exists():
            raise ValueError(f"Stored file missing at '{storage_path}'.")

        parse_target = storage_path
        file_type = src["file_type"]
        if storage_path.suffix.lower() == ".zip":
            extracted_txt = safe_extract_zip(storage_path, storage_path.parent)
            if extracted_txt:
                parse_target = extracted_txt
                file_type = "whatsapp"

        parse_result = WhatsAppParser().parse(parse_target) if file_type == "whatsapp" else DocumentParser().parse(parse_target)
        recorded_at = datetime.now(timezone.utc).isoformat()
        status = "partially_processed" if parse_result.warnings else "completed"
        interp_status = parse_result.interpretation_status

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM messages WHERE source_id = ? AND source_version_id = ? AND workspace_id = ?", (source_id, ver["id"], workspace_id))
            cursor.execute("DELETE FROM document_blocks WHERE source_id = ? AND source_version_id = ? AND workspace_id = ?", (source_id, ver["id"], workspace_id))

            for msg in parse_result.messages:
                cursor.execute(
                    """
                    INSERT INTO messages (
                        id, source_id, source_version_id, workspace_id, line_start, line_end,
                        raw_timestamp, occurred_at, parsed_timestamp, recorded_at,
                        sender, content, normalized_content, message_type,
                        is_system, is_media, is_deleted, is_edited, reply_to, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), source_id, ver["id"], workspace_id, msg.line_start, msg.line_end,
                        msg.raw_timestamp, msg.parsed_timestamp or msg.raw_timestamp, msg.parsed_timestamp, recorded_at,
                        msg.sender, msg.content, msg.content.lower().strip(), msg.message_type,
                        1 if msg.is_system else 0, 1 if msg.is_media else 0,
                        1 if msg.is_deleted else 0, 1 if msg.is_edited else 0,
                        msg.reply_to, json.dumps(msg.metadata),
                    ),
                )

            for blk in parse_result.blocks:
                cursor.execute(
                    """
                    INSERT INTO document_blocks (
                        id, source_id, source_version_id, workspace_id, block_type, page_number,
                        slide_number, sheet_name, cell_range, heading, content, recorded_at, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), source_id, ver["id"], workspace_id, blk.block_type, blk.page_number,
                        blk.slide_number, blk.sheet_name, blk.cell_range, blk.heading, blk.content,
                        recorded_at, json.dumps(blk.metadata),
                    ),
                )

            cursor.execute(
                "UPDATE source_versions SET status = ?, warning_count = ?, error_message = NULL, parser_version = ? WHERE id = ?",
                (status, len(parse_result.warnings), PARSER_VERSION, ver["id"]),
            )
            cursor.execute(
                "UPDATE sources SET status = ?, interpretation_status = ?, warning_count = ?, error_message = NULL, updated_at = ? WHERE id = ?",
                (status, interp_status, len(parse_result.warnings), recorded_at, source_id),
            )

        if src["current_version_id"] == ver["id"]:
            cls._rebuild_active_fts_for_source(workspace_id, source_id, ver["id"])
        workspace_cache.invalidate_workspace(workspace_id)

        return IngestionReport(
            source_id=source_id,
            source_version_id=ver["id"],
            version_number=ver["version_number"],
            filename=src["filename"],
            file_type=file_type,
            status=status,
            interpretation_status=interp_status,
            version_order_ambiguous=bool(src["version_order_ambiguous"]),
            total_messages=len(parse_result.messages),
            total_blocks=len(parse_result.blocks),
            participants=parse_result.participants,
            date_range_start=parse_result.date_range_start,
            date_range_end=parse_result.date_range_end,
            warnings=parse_result.warnings,
            is_duplicate=False,
        )

    @staticmethod
    def list_sources(workspace_id: str) -> list[SourceResponse]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT 
                    s.id, s.workspace_id, s.filename, s.file_type, s.mime_type,
                    s.file_size, s.content_hash, s.version, s.current_version_id, s.status,
                    s.interpretation_status, s.version_order_ambiguous, s.error_message,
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
                    s.file_size, s.content_hash, s.version, s.current_version_id, s.status,
                    s.interpretation_status, s.version_order_ambiguous, s.error_message,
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
        if affected:
            workspace_cache.invalidate_workspace(workspace_id)
        return affected
