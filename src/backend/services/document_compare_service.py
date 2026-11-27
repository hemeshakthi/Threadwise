import difflib
import re
from typing import Any
from src.backend.database import get_db
from src.backend.models.evidence import EvidenceReferenceCreate
from src.backend.repositories.evidence_repo import EvidenceRepository


STATUS_TERMS = {"approved", "rejected", "blocked", "completed", "done", "pending", "cancelled", "deprecated", "final", "draft"}
DATE_PATTERN = re.compile(r"\b(?:\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|20\d{2}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\b", re.IGNORECASE)
NUMBER_PATTERN = re.compile(r"(?:\$|₹|€|£)?\b\d+(?:[.,]\d+)?%?\b")


def _format_location(blk: dict) -> str:
    parts: list[str] = []
    if blk.get("page_number"):
        parts.append(f"Page {blk['page_number']}")
    if blk.get("slide_number"):
        parts.append(f"Slide {blk['slide_number']}")
    if blk.get("sheet_name"):
        parts.append(f"Sheet {blk['sheet_name']}")
    if blk.get("cell_range"):
        parts.append(str(blk["cell_range"]))
    if blk.get("heading") and blk["heading"] not in parts:
        parts.append(str(blk["heading"]))
    return ", ".join(parts) if parts else f"Block ({blk.get('block_type', 'text')})"


def _block_key(blk: dict, idx: int) -> str:
    if blk.get("sheet_name") and blk.get("cell_range"):
        return f"sheet:{blk['sheet_name']}:{blk['cell_range']}"
    if blk.get("slide_number"):
        return f"slide:{blk['slide_number']}:{blk.get('block_type')}:{idx}"
    if blk.get("page_number"):
        return f"page:{blk['page_number']}:{blk.get('heading') or idx}"
    if blk.get("heading"):
        return f"heading:{blk['heading']}"
    return f"idx:{idx}"


def _detect_semantic_signals(old_text: str, new_text: str) -> list[str]:
    """Deterministically identifies inferred semantic changes between two revisions."""
    signals: list[str] = []
    old_nums = set(NUMBER_PATTERN.findall(old_text))
    new_nums = set(NUMBER_PATTERN.findall(new_text))
    if old_nums != new_nums:
        signals.append(f"Inferred semantic change: numeric values shifted ({', '.join(sorted(old_nums)) or 'none'} -> {', '.join(sorted(new_nums)) or 'none'})")

    old_dates = set(d.lower() for d in DATE_PATTERN.findall(old_text))
    new_dates = set(d.lower() for d in DATE_PATTERN.findall(new_text))
    if old_dates != new_dates:
        signals.append(f"Inferred semantic change: dates changed ({', '.join(sorted(old_dates)) or 'none'} -> {', '.join(sorted(new_dates)) or 'none'})")

    old_tokens = set(re.findall(r"[a-zA-Z0-9_]+", old_text.lower()))
    new_tokens = set(re.findall(r"[a-zA-Z0-9_]+", new_text.lower()))
    old_st = old_tokens.intersection(STATUS_TERMS)
    new_st = new_tokens.intersection(STATUS_TERMS)
    if old_st != new_st:
        signals.append(f"Inferred semantic change: status terms changed ({', '.join(sorted(old_st)) or 'none'} -> {', '.join(sorted(new_st)) or 'none'})")

    return signals


class DocumentCompareService:
    @staticmethod
    def search_documents(
        workspace_id: str,
        query: str,
        file_type: str | None = None,
        limit: int = 25,
    ) -> list[dict[str, Any]]:
        """Full-text FTS5/BM25 search across active authoritative document blocks with citation resolution."""
        clean_q = re.sub(r"[^\w\s-]", " ", query).strip()
        tokens = [t for t in clean_q.split() if len(t) >= 2]
        fts_expr = " OR ".join(f'"{t}"' for t in tokens[:10]) if tokens else None

        clauses = [
            "b.workspace_id = ?",
            "(s.current_version_id IS NULL OR b.source_version_id = s.current_version_id)",
            "s.interpretation_status = 'interpreted'",
        ]
        params: list[Any] = [workspace_id]
        if file_type:
            clauses.append("s.file_type = ?")
            params.append(file_type)
        where_sql = " AND ".join(clauses)

        rows = []
        with get_db() as conn:
            cursor = conn.cursor()
            if fts_expr:
                cursor.execute(
                    f"""
                    SELECT
                        b.id AS block_id, b.source_id, b.source_version_id,
                        s.filename, s.file_type, s.version AS version_number,
                        b.block_type, b.page_number, b.slide_number, b.sheet_name,
                        b.cell_range, b.heading, b.content, b.metadata_json,
                        bm25(fts_document_blocks) AS rank_score
                    FROM fts_document_blocks
                    JOIN document_blocks b ON b.id = fts_document_blocks.block_id
                    JOIN sources s ON s.id = b.source_id
                    WHERE fts_document_blocks MATCH ? AND {where_sql}
                    ORDER BY rank_score ASC
                    LIMIT ?
                    """,
                    [fts_expr] + params + [limit],
                )
                rows = [dict(r) for r in cursor.fetchall()]

            if not rows and query.strip():
                cursor.execute(
                    f"""
                    SELECT
                        b.id AS block_id, b.source_id, b.source_version_id,
                        s.filename, s.file_type, s.version AS version_number,
                        b.block_type, b.page_number, b.slide_number, b.sheet_name,
                        b.cell_range, b.heading, b.content, b.metadata_json,
                        -1.0 AS rank_score
                    FROM document_blocks b
                    JOIN sources s ON s.id = b.source_id
                    WHERE b.content LIKE ? AND {where_sql}
                    LIMIT ?
                    """,
                    [f"%{query.strip()}%"] + params + [limit],
                )
                rows = [dict(r) for r in cursor.fetchall()]

        results = []
        for row in rows:
            with get_db() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT id FROM evidence_references WHERE workspace_id = ? AND block_id = ? LIMIT 1",
                    (workspace_id, row["block_id"]),
                )
                ev_row = cur.fetchone()
            if ev_row:
                ev_id = ev_row["id"]
            else:
                ev = EvidenceRepository.create_evidence(
                    workspace_id,
                    EvidenceReferenceCreate(
                        source_id=row["source_id"],
                        block_id=row["block_id"],
                        excerpt=row["content"][:500],
                    ),
                )
                ev_id = ev.id
            cit = EvidenceRepository.resolve_citation(workspace_id, ev_id)
            results.append(
                {
                    **row,
                    "location": _format_location(row),
                    "evidence_id": ev_id,
                    "citation": cit.model_dump() if cit else None,
                }
            )
        return results

    @staticmethod
    def compare_versions(
        workspace_id: str,
        source_a_id: str,
        version_a_id: str | None = None,
        source_b_id: str | None = None,
        version_b_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Compares two source versions (of the same source or two different sources),
        returning added, removed, and changed sections with exact provenance and
        explicit distinction between textual diffs and inferred semantic changes.
        """
        target_source_b = source_b_id or source_a_id

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM sources WHERE id = ? AND workspace_id = ?", (source_a_id, workspace_id))
            src_a = cursor.fetchone()
            cursor.execute("SELECT * FROM sources WHERE id = ? AND workspace_id = ?", (target_source_b, workspace_id))
            src_b = cursor.fetchone()
            if not src_a or not src_b:
                raise ValueError("One or both sources were not found in this workspace.")

            if source_a_id == target_source_b and (not version_a_id or not version_b_id):
                cursor.execute(
                    "SELECT * FROM source_versions WHERE source_id = ? AND workspace_id = ? ORDER BY version_number DESC",
                    (source_a_id, workspace_id),
                )
                vers = cursor.fetchall()
                if len(vers) < 2:
                    raise ValueError("Source has fewer than 2 versions to compare.")
                ver_b = dict(vers[0]) if not version_b_id else next((dict(v) for v in vers if v["id"] == version_b_id), None)
                ver_a = dict(vers[1]) if not version_a_id else next((dict(v) for v in vers if v["id"] == version_a_id), None)
            else:
                va_id = version_a_id or src_a["current_version_id"]
                vb_id = version_b_id or src_b["current_version_id"]
                cursor.execute("SELECT * FROM source_versions WHERE id = ? AND source_id = ? AND workspace_id = ?", (va_id, source_a_id, workspace_id))
                r_a = cursor.fetchone()
                cursor.execute("SELECT * FROM source_versions WHERE id = ? AND source_id = ? AND workspace_id = ?", (vb_id, target_source_b, workspace_id))
                r_b = cursor.fetchone()
                ver_a = dict(r_a) if r_a else None
                ver_b = dict(r_b) if r_b else None

            if not ver_a or not ver_b:
                raise ValueError("Requested source version(s) not found.")

            cursor.execute(
                "SELECT * FROM document_blocks WHERE workspace_id = ? AND source_id = ? AND source_version_id = ?",
                (workspace_id, source_a_id, ver_a["id"]),
            )
            blocks_a = [dict(r) for r in cursor.fetchall()]
            cursor.execute(
                "SELECT * FROM document_blocks WHERE workspace_id = ? AND source_id = ? AND source_version_id = ?",
                (workspace_id, target_source_b, ver_b["id"]),
            )
            blocks_b = [dict(r) for r in cursor.fetchall()]

            # Fallback to messages if comparing plain chat/txt versions
            if not blocks_a and not blocks_b:
                cursor.execute(
                    "SELECT id, line_start AS page_number, sender AS heading, content, 'message' AS block_type FROM messages WHERE workspace_id = ? AND source_id = ? AND source_version_id = ? ORDER BY line_start ASC",
                    (workspace_id, source_a_id, ver_a["id"]),
                )
                blocks_a = [dict(r) for r in cursor.fetchall()]
                cursor.execute(
                    "SELECT id, line_start AS page_number, sender AS heading, content, 'message' AS block_type FROM messages WHERE workspace_id = ? AND source_id = ? AND source_version_id = ? ORDER BY line_start ASC",
                    (workspace_id, target_source_b, ver_b["id"]),
                )
                blocks_b = [dict(r) for r in cursor.fetchall()]

        map_a = {_block_key(b, i): b for i, b in enumerate(blocks_a)}
        map_b = {_block_key(b, i): b for i, b in enumerate(blocks_b)}

        added: list[dict[str, Any]] = []
        removed: list[dict[str, Any]] = []
        changed: list[dict[str, Any]] = []
        semantic_count = 0
        textual_count = 0

        for key, ba in map_a.items():
            if key not in map_b:
                removed.append(
                    {
                        "section_key": key,
                        "location": _format_location(ba),
                        "old_content": ba["content"],
                        "change_kind": "textual",
                    }
                )
            else:
                bb = map_b[key]
                if ba["content"].strip() != bb["content"].strip():
                    diff_lines = list(
                        difflib.unified_diff(
                            ba["content"].splitlines(),
                            bb["content"].splitlines(),
                            fromfile=f"{src_a['filename']} v{ver_a['version_number']}",
                            tofile=f"{src_b['filename']} v{ver_b['version_number']}",
                            lineterm="",
                        )
                    )
                    sem_signals = _detect_semantic_signals(ba["content"], bb["content"])
                    is_sem = len(sem_signals) > 0
                    if is_sem:
                        semantic_count += 1
                    else:
                        textual_count += 1
                    changed.append(
                        {
                            "section_key": key,
                            "location_a": _format_location(ba),
                            "location_b": _format_location(bb),
                            "old_content": ba["content"],
                            "new_content": bb["content"],
                            "diff_lines": diff_lines,
                            "change_kind": "semantic_inferred" if is_sem else "textual",
                            "semantic_signals": sem_signals,
                        }
                    )

        for key, bb in map_b.items():
            if key not in map_a:
                added.append(
                    {
                        "section_key": key,
                        "location": _format_location(bb),
                        "new_content": bb["content"],
                        "change_kind": "textual",
                    }
                )

        ambiguous_warning = None
        if ver_a.get("version_order_ambiguous") or ver_b.get("version_order_ambiguous"):
            ambiguous_warning = (
                "Version ordering is flagged ambiguous; confirm which version is authoritative before relying on one as final."
            )

        return {
            "workspace_id": workspace_id,
            "source_a": {
                "source_id": source_a_id,
                "filename": src_a["filename"],
                "version_id": ver_a["id"],
                "version_number": ver_a["version_number"],
                "content_hash": ver_a["content_hash"],
                "is_authoritative": bool(ver_a.get("is_authoritative", 1)),
            },
            "source_b": {
                "source_id": target_source_b,
                "filename": src_b["filename"],
                "version_id": ver_b["id"],
                "version_number": ver_b["version_number"],
                "content_hash": ver_b["content_hash"],
                "is_authoritative": bool(ver_b.get("is_authoritative", 1)),
            },
            "identical_content": ver_a["content_hash"] == ver_b["content_hash"],
            "ambiguous_version_warning": ambiguous_warning,
            "summary": {
                "added_count": len(added),
                "removed_count": len(removed),
                "changed_count": len(changed),
                "textual_change_count": textual_count,
                "semantic_inferred_change_count": semantic_count,
            },
            "added": added,
            "removed": removed,
            "changed": changed,
        }
