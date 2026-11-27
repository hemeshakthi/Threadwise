import uuid
from datetime import datetime, timezone
from src.backend.database import get_db
from src.backend.models.evidence import (
    EvidenceReferenceCreate,
    EvidenceReferenceResponse,
    ResolvedCitation,
)

class EvidenceRepository:
    @staticmethod
    def create_evidence(workspace_id: str, payload: EvidenceReferenceCreate) -> EvidenceReferenceResponse:
        """
        Creates a foreign-key backed EvidenceReference.
        Strictly enforces workspace isolation and verifies that the target message or block
        exists in the specified workspace and source.
        """
        with get_db() as conn:
            cursor = conn.cursor()

            # 1. Verify source belongs to workspace
            cursor.execute(
                "SELECT id, current_version_id FROM sources WHERE id = ? AND workspace_id = ?",
                (payload.source_id, workspace_id)
            )
            src_row = cursor.fetchone()
            if not src_row:
                raise ValueError(f"Source '{payload.source_id}' does not exist in workspace '{workspace_id}'.")

            source_version_id = src_row["current_version_id"]
            excerpt = payload.excerpt

            # 2. Verify target message or block exists and belongs to the same source & workspace
            if payload.message_id:
                cursor.execute(
                    """
                    SELECT id, content, source_version_id FROM messages
                    WHERE id = ? AND source_id = ? AND workspace_id = ?
                    """,
                    (payload.message_id, payload.source_id, workspace_id)
                )
                msg_row = cursor.fetchone()
                if not msg_row:
                    raise ValueError(
                        f"Message '{payload.message_id}' not found in source '{payload.source_id}' and workspace '{workspace_id}'."
                    )
                if msg_row["source_version_id"]:
                    source_version_id = msg_row["source_version_id"]
                full_content = msg_row["content"]
            else:
                cursor.execute(
                    """
                    SELECT id, content, source_version_id FROM document_blocks
                    WHERE id = ? AND source_id = ? AND workspace_id = ?
                    """,
                    (payload.block_id, payload.source_id, workspace_id)
                )
                blk_row = cursor.fetchone()
                if not blk_row:
                    raise ValueError(
                        f"DocumentBlock '{payload.block_id}' not found in source '{payload.source_id}' and workspace '{workspace_id}'."
                    )
                if blk_row["source_version_id"]:
                    source_version_id = blk_row["source_version_id"]
                full_content = blk_row["content"]

            # 3. Validate spans or extract exact excerpt
            if payload.char_start is not None and payload.char_end is not None:
                if payload.char_start < 0 or payload.char_end > len(full_content) or payload.char_start >= payload.char_end:
                    raise ValueError(f"Invalid character span [{payload.char_start}:{payload.char_end}] for content length {len(full_content)}.")
                computed_excerpt = full_content[payload.char_start:payload.char_end]
                if excerpt is None:
                    excerpt = computed_excerpt
            elif excerpt is None:
                excerpt = full_content

            ev_id = str(uuid.uuid4())
            now = datetime.now(timezone.utc).isoformat()

            cursor.execute(
                """
                INSERT INTO evidence_references (
                    id, workspace_id, source_id, source_version_id,
                    message_id, block_id, char_start, char_end, excerpt, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev_id, workspace_id, payload.source_id, source_version_id,
                    payload.message_id, payload.block_id, payload.char_start, payload.char_end,
                    excerpt, now
                )
            )

            return EvidenceReferenceResponse(
                id=ev_id,
                workspace_id=workspace_id,
                source_id=payload.source_id,
                source_version_id=source_version_id,
                message_id=payload.message_id,
                block_id=payload.block_id,
                char_start=payload.char_start,
                char_end=payload.char_end,
                excerpt=excerpt,
                recorded_at=now
            )

    @staticmethod
    def resolve_citation(workspace_id: str, evidence_id: str) -> ResolvedCitation | None:
        """
        Server-side citation resolver.
        Enforces strict workspace isolation and resolves an evidence_id to exact
        provenance metadata (filename, version, sender, timestamp, line range, location, excerpt).
        """
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT
                    e.id AS evidence_id, e.workspace_id, e.source_id, e.source_version_id,
                    e.message_id, e.block_id, e.excerpt, e.recorded_at,
                    s.filename AS source_filename, s.file_type, s.version AS source_version,
                    sv.version_number AS sv_version_number,
                    m.sender, m.raw_timestamp, m.occurred_at, m.parsed_timestamp,
                    m.line_start, m.line_end, m.is_edited, m.is_deleted, m.is_media,
                    m.content AS message_content,
                    b.block_type, b.page_number, b.slide_number, b.sheet_name,
                    b.cell_range, b.heading, b.content AS block_content
                FROM evidence_references e
                JOIN sources s ON s.id = e.source_id AND s.workspace_id = e.workspace_id
                LEFT JOIN source_versions sv ON sv.id = e.source_version_id
                LEFT JOIN messages m ON m.id = e.message_id AND m.workspace_id = e.workspace_id
                LEFT JOIN document_blocks b ON b.id = e.block_id AND b.workspace_id = e.workspace_id
                WHERE e.id = ? AND e.workspace_id = ?
                """,
                (evidence_id, workspace_id)
            )
            row = cursor.fetchone()

        if not row:
            return None

        target_type = "message" if row["message_id"] else "document_block"
        version_num = row["sv_version_number"] if row["sv_version_number"] is not None else row["source_version"]

        return ResolvedCitation(
            evidence_id=row["evidence_id"],
            workspace_id=row["workspace_id"],
            source_id=row["source_id"],
            source_filename=row["source_filename"],
            source_version=version_num,
            file_type=row["file_type"],
            target_type=target_type,
            exact_excerpt=row["excerpt"],
            recorded_at=row["recorded_at"],
            message_id=row["message_id"],
            sender=row["sender"],
            raw_timestamp=row["raw_timestamp"],
            occurred_at=row["occurred_at"] or row["parsed_timestamp"],
            line_start=row["line_start"],
            line_end=row["line_end"],
            is_edited=bool(row["is_edited"]) if row["message_id"] else False,
            is_deleted=bool(row["is_deleted"]) if row["message_id"] else False,
            is_media=bool(row["is_media"]) if row["message_id"] else False,
            block_id=row["block_id"],
            block_type=row["block_type"],
            page_number=row["page_number"],
            slide_number=row["slide_number"],
            sheet_name=row["sheet_name"],
            cell_range=row["cell_range"],
            heading=row["heading"]
        )

    @staticmethod
    def list_evidence(workspace_id: str, source_id: str | None = None, limit: int = 50, offset: int = 0) -> tuple[int, list[EvidenceReferenceResponse]]:
        with get_db() as conn:
            cursor = conn.cursor()
            if source_id:
                cursor.execute(
                    "SELECT COUNT(*) FROM evidence_references WHERE workspace_id = ? AND source_id = ?",
                    (workspace_id, source_id)
                )
                total = cursor.fetchone()[0]
                cursor.execute(
                    """
                    SELECT * FROM evidence_references
                    WHERE workspace_id = ? AND source_id = ?
                    ORDER BY recorded_at DESC LIMIT ? OFFSET ?
                    """,
                    (workspace_id, source_id, limit, offset)
                )
            else:
                cursor.execute(
                    "SELECT COUNT(*) FROM evidence_references WHERE workspace_id = ?",
                    (workspace_id,)
                )
                total = cursor.fetchone()[0]
                cursor.execute(
                    """
                    SELECT * FROM evidence_references
                    WHERE workspace_id = ?
                    ORDER BY recorded_at DESC LIMIT ? OFFSET ?
                    """,
                    (workspace_id, limit, offset)
                )
            rows = cursor.fetchall()

        items = [
            EvidenceReferenceResponse(
                id=r["id"],
                workspace_id=r["workspace_id"],
                source_id=r["source_id"],
                source_version_id=r["source_version_id"],
                message_id=r["message_id"],
                block_id=r["block_id"],
                char_start=r["char_start"],
                char_end=r["char_end"],
                excerpt=r["excerpt"],
                recorded_at=r["recorded_at"]
            )
            for r in rows
        ]
        return total, items
