import re
from typing import Any
from src.backend.database import get_db
from src.backend.models.retrieval import ParsedQuery, RetrievedCandidate

# General domain-agnostic English <-> Hinglish equivalence groups
LEXICAL_EQUIVALENCES: list[set[str]] = [
    {"done", "finished", "finish", "completed", "complete", "merged", "ready", "khatam", "khatm"},
    {"pending", "remaining", "incomplete", "left", "bacha", "baaki", "ruka"},
    {"unassigned", "nobody", "none", "open", "orphan", "nahi"},
    {"cancelled", "canceled", "dropped", "drop", "scrapped", "scrap", "rejected"},
    {"decision", "decided", "decide", "final", "agreed", "confirmed", "faisla", "pakka"},
    {"changed", "reversed", "reversal", "switched", "swapped", "badla", "replace", "replaced"},
    {"auth", "authentication", "login", "signup"},
    {"db", "database", "schema", "postgres", "postgresql", "sqlite", "tables", "table"},
    {"deploy", "deployment", "deployed", "hosting", "host", "server", "live"},
    {"report", "documentation", "docs", "ppt", "presentation", "slides"},
    {"meeting", "meet", "call", "standup", "agenda"},
    {"deadline", "deadlines", "due", "date", "target", "prepone", "preponed", "postponed"},
    {"owner", "responsible", "assigned", "handling", "owns", "kaun", "kiska", "kiski", "paas"},
    {"payment", "payments", "checkout", "webhook", "kyc", "upi", "qr"},
]

STOPWORDS = {
    "what", "who", "when", "where", "why", "how", "is", "are", "was", "were", "the", "a", "an",
    "for", "of", "in", "on", "to", "and", "or", "did", "does", "do", "we", "they", "there",
    "anything", "about", "status", "current", "still", "has", "that", "this", "from", "with",
    "kya", "kaun", "kisne", "kisko", "kiska", "kiski", "kaunsa", "kaunse", "kaise", "kyu", "kyun", "kab", "kahan",
    "hai", "hain", "mein", "ka", "ki", "ke", "ko", "se", "aur", "abhi", "tha",
    "the", "hua", "hui", "hue", "batao", "bata", "kar", "karna", "kiya", "kuch", "koi",
    "between", "during", "after", "before", "pehle", "baad", "happened", "occurred", "timeline",
    "activity", "events", "updates", "summary", "summarize", "team", "project", "group",
}

class LexicalRetriever:
    @staticmethod
    def _expand_tokens(tokens: list[str]) -> list[str]:
        """Expands tokens with general English/Hinglish lexical synonyms for FTS5 OR matching."""
        expanded: list[str] = []
        seen: set[str] = set()
        for tok in tokens:
            low = tok.lower()
            if low not in seen:
                expanded.append(low)
                seen.add(low)
            for group in LEXICAL_EQUIVALENCES:
                if low in group:
                    for syn in group:
                        if syn not in seen:
                            expanded.append(syn)
                            seen.add(syn)
        return expanded

    @staticmethod
    def _build_fts_query(parsed_query: ParsedQuery) -> str | None:
        parts: list[str] = []

        # Exact quoted phrases first
        for phrase in parsed_query.quoted_phrases:
            clean_p = re.sub(r'["\'\\]', "", phrase).strip()
            if clean_p:
                parts.append(f'"{clean_p}"')

        # Content tokens
        raw_tokens = re.findall(r"[a-zA-Z0-9_]+", parsed_query.normalized_query)
        meaningful = [t for t in raw_tokens if t.lower() not in STOPWORDS and len(t) >= 2]

        # Remove month names if a date range filter already captured them
        if parsed_query.date_range and parsed_query.date_range.raw_expression:
            dr_tokens = set(re.findall(r"[a-zA-Z0-9]+", parsed_query.date_range.raw_expression.lower()))
            meaningful = [t for t in meaningful if t.lower() not in dr_tokens]

        expanded = LexicalRetriever._expand_tokens(meaningful)
        for tok in expanded:
            safe_tok = re.sub(r"[^a-zA-Z0-9_]", "", tok)
            if safe_tok:
                parts.append(f'"{safe_tok}"')

        if not parts:
            return None
        return " OR ".join(parts)

    @staticmethod
    def retrieve(workspace_id: str, parsed_query: ParsedQuery, top_k: int = 20) -> list[RetrievedCandidate]:
        candidates: list[RetrievedCandidate] = []
        fts_query = LexicalRetriever._build_fts_query(parsed_query)

        # Build common metadata filters
        msg_clauses = ["m.workspace_id = ?", "m.is_deleted = 0", "(s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)"]
        msg_params: list[Any] = [workspace_id]

        blk_clauses = ["b.workspace_id = ?", "(s.current_version_id IS NULL OR b.source_version_id = s.current_version_id)"]
        blk_params: list[Any] = [workspace_id]

        if parsed_query.source_ids:
            ph = ",".join("?" for _ in parsed_query.source_ids)
            msg_clauses.append(f"m.source_id IN ({ph})")
            msg_params.extend(parsed_query.source_ids)
            blk_clauses.append(f"b.source_id IN ({ph})")
            blk_params.extend(parsed_query.source_ids)

        if parsed_query.source_type:
            msg_clauses.append("s.file_type = ?")
            msg_params.append(parsed_query.source_type)
            blk_clauses.append("s.file_type = ?")
            blk_params.append(parsed_query.source_type)

        if parsed_query.senders:
            ph = ",".join("?" for _ in parsed_query.senders)
            msg_clauses.append(f"m.sender IN ({ph})")
            msg_params.extend(parsed_query.senders)

        if parsed_query.date_range:
            if parsed_query.date_range.start_iso:
                msg_clauses.append("m.occurred_at >= ?")
                msg_params.append(parsed_query.date_range.start_iso)
            if parsed_query.date_range.end_iso:
                msg_clauses.append("m.occurred_at <= ?")
                msg_params.append(parsed_query.date_range.end_iso)

        msg_where = " AND ".join(msg_clauses)
        blk_where = " AND ".join(blk_clauses)

        with get_db() as conn:
            cursor = conn.cursor()

            if fts_query:
                # Search messages via FTS5 BM25
                cursor.execute(
                    f"""
                    SELECT
                        m.id AS message_id, m.source_id, s.filename AS source_filename,
                        m.sender, m.occurred_at, m.raw_timestamp, m.line_start, m.line_end,
                        m.content, bm25(fts_messages) AS bm25_rank
                    FROM fts_messages
                    JOIN messages m ON m.id = fts_messages.message_id
                    JOIN sources s ON s.id = m.source_id
                    WHERE fts_messages MATCH ? AND {msg_where}
                    ORDER BY bm25_rank ASC
                    LIMIT ?
                    """,
                    [fts_query] + msg_params + [top_k]
                )
                msg_rows = cursor.fetchall()

                # Fallback if exact quoted phrase didn't match FTS tokenization (e.g. punctuation)
                if not msg_rows and parsed_query.quoted_phrases:
                    phrase = parsed_query.quoted_phrases[0]
                    cursor.execute(
                        f"""
                        SELECT
                            m.id AS message_id, m.source_id, s.filename AS source_filename,
                            m.sender, m.occurred_at, m.raw_timestamp, m.line_start, m.line_end,
                            m.content, -5.0 AS bm25_rank
                        FROM messages m
                        JOIN sources s ON s.id = m.source_id
                        WHERE m.content LIKE ? AND {msg_where}
                        ORDER BY m.occurred_at ASC
                        LIMIT ?
                        """,
                        [f"%{phrase}%"] + msg_params + [top_k]
                    )
                    msg_rows = cursor.fetchall()

                for r in msg_rows:
                    # SQLite BM25 returns negative numbers (more negative = better match)
                    raw_bm25 = abs(float(r["bm25_rank"]))
                    norm_score = raw_bm25 / (1.0 + raw_bm25)
                    candidates.append(RetrievedCandidate(
                        target_type="message",
                        source_id=r["source_id"],
                        source_filename=r["source_filename"],
                        message_id=r["message_id"],
                        sender=r["sender"],
                        occurred_at=r["occurred_at"],
                        raw_timestamp=r["raw_timestamp"],
                        line_start=r["line_start"],
                        line_end=r["line_end"],
                        excerpt=r["content"],
                        lexical_score=round(norm_score, 4),
                        final_score=round(norm_score, 4),
                        matched_routes=["lexical_fts5"]
                    ))

                # Search document blocks via FTS5 (only when no sender filter is restricting to chat)
                if not parsed_query.senders and not parsed_query.date_range:
                    cursor.execute(
                        f"""
                        SELECT
                            b.id AS block_id, b.source_id, s.filename AS source_filename,
                            b.page_number, b.slide_number, b.sheet_name, b.cell_range, b.heading,
                            b.content, bm25(fts_document_blocks) AS bm25_rank
                        FROM fts_document_blocks
                        JOIN document_blocks b ON b.id = fts_document_blocks.block_id
                        JOIN sources s ON s.id = b.source_id
                        WHERE fts_document_blocks MATCH ? AND {blk_where}
                        ORDER BY bm25_rank ASC
                        LIMIT ?
                        """,
                        [fts_query] + blk_params + [top_k]
                    )
                    for r in cursor.fetchall():
                        raw_bm25 = abs(float(r["bm25_rank"]))
                        norm_score = raw_bm25 / (1.0 + raw_bm25)
                        candidates.append(RetrievedCandidate(
                            target_type="document_block",
                            source_id=r["source_id"],
                            source_filename=r["source_filename"],
                            block_id=r["block_id"],
                            page_number=r["page_number"],
                            slide_number=r["slide_number"],
                            sheet_name=r["sheet_name"],
                            cell_range=r["cell_range"],
                            heading=r["heading"],
                            excerpt=r["content"],
                            lexical_score=round(norm_score, 4),
                            final_score=round(norm_score, 4),
                            matched_routes=["lexical_fts5"]
                        ))

            if (parsed_query.date_range or parsed_query.senders) and not candidates:
                # Pure chronological / sender filter scan (e.g. "What happened in November?")
                cursor.execute(
                    f"""
                    SELECT
                        m.id AS message_id, m.source_id, s.filename AS source_filename,
                        m.sender, m.occurred_at, m.raw_timestamp, m.line_start, m.line_end,
                        m.content
                    FROM messages m
                    JOIN sources s ON s.id = m.source_id
                    WHERE m.is_system = 0 AND {msg_where}
                    ORDER BY m.occurred_at ASC, m.line_start ASC
                    LIMIT ?
                    """,
                    msg_params + [top_k]
                )
                for r in cursor.fetchall():
                    candidates.append(RetrievedCandidate(
                        target_type="message",
                        source_id=r["source_id"],
                        source_filename=r["source_filename"],
                        message_id=r["message_id"],
                        sender=r["sender"],
                        occurred_at=r["occurred_at"],
                        raw_timestamp=r["raw_timestamp"],
                        line_start=r["line_start"],
                        line_end=r["line_end"],
                        excerpt=r["content"],
                        lexical_score=0.5,
                        final_score=0.5,
                        matched_routes=["metadata_filter_scan"]
                    ))

        candidates.sort(key=lambda c: c.lexical_score, reverse=True)
        return candidates[:top_k]
