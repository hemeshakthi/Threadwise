import re
import calendar
from datetime import datetime
from src.backend.database import get_db
from src.backend.models.retrieval import (
    QueryIntent,
    TemporalMode,
    DateRangeFilter,
    ParsedQuery,
)

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

HINGLISH_MARKERS = {
    "kaun", "kya", "kab", "kaise", "kyu", "kyun", "kiska", "kiski", "kisko", "kaunsa", "kaunse",
    "khatam", "khatm", "bacha", "baaki", "abhi", "pehle", "baad", "karna", "karega", "karunga",
    "karti", "karte", "hua", "hui", "hue", "nahi", "nahin", "mat", "hai", "hain", "tha",
    "mein", "par", "pe", "wala", "wali", "wale", "lena", "dena", "batao", "bata", "kisne", "kisi",
    "ke", "ki", "ka", "ko", "se", "aur", "yaar", "pakka", "kal", "raat", "chalta", "chal", "raha",
}

NEGATION_WORDS = {"not", "no", "never", "nahi", "nahin", "mat", "without", "bina", "nobody", "none", "unassigned", "koi nahi", "kisi ke paas nahi"}
UNCERTAINTY_WORDS = {"maybe", "might", "shayad", "uncertain", "confirm", "confirmed", "pending", "planned", "target", "probably"}

class QueryParser:
    @staticmethod
    def _get_workspace_context(workspace_id: str) -> tuple[list[str], int]:
        """Dynamically fetches workspace participant names and primary year from DB."""
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT DISTINCT sender FROM messages WHERE workspace_id = ? AND sender IS NOT NULL",
                (workspace_id,)
            )
            senders = [r["sender"] for r in cursor.fetchall()]

            cursor.execute(
                "SELECT MIN(occurred_at) as min_ts FROM messages WHERE workspace_id = ? AND occurred_at IS NOT NULL",
                (workspace_id,)
            )
            row = cursor.fetchone()
            year = datetime.now().year
            if row and row["min_ts"]:
                m = re.match(r"^(\d{4})-", row["min_ts"])
                if m:
                    year = int(m.group(1))
        return senders, year

    @staticmethod
    def _extract_date_range(text: str, default_year: int) -> DateRangeFilter | None:
        lower = text.lower()
        month_names_regex = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))

        # 0. Explicit ISO range: "between 2026-10-01 and 2026-10-15" or "2026-10-01 to 2026-10-15"
        iso_range = re.search(r"\b(20\d{2}-\d{2}-\d{2})\s+(?:and|to|-)\s+(20\d{2}-\d{2}-\d{2})\b", lower)
        if iso_range:
            d1_s, d2_s = iso_range.groups()
            try:
                s_iso = f"{d1_s}T00:00:00"
                e_iso = f"{d2_s}T23:59:59"
                datetime.fromisoformat(s_iso)
                datetime.fromisoformat(e_iso)
                return DateRangeFilter(start_iso=s_iso, end_iso=e_iso, raw_expression=iso_range.group(0))
            except ValueError:
                pass

        # 1. Explicit range: "between 20 October and 10 November" or "20 Oct to 10 Nov"
        range_pat = re.compile(
            rf"(?:between\s+)?(\d{{1,2}})\s+({month_names_regex})(?:\s+(\d{{4}}))?\s+(?:and|to|-)\s+(\d{{1,2}})\s+({month_names_regex})(?:\s+(\d{{4}}))?",
            re.IGNORECASE
        )
        m = range_pat.search(lower)
        if m:
            d1, m1, y1, d2, m2, y2 = m.groups()
            yr1 = int(y1) if y1 else default_year
            yr2 = int(y2) if y2 else yr1
            mo1 = MONTH_MAP[m1.lower()]
            mo2 = MONTH_MAP[m2.lower()]
            try:
                s_iso = datetime(yr1, mo1, int(d1), 0, 0, 0).isoformat()
                e_iso = datetime(yr2, mo2, int(d2), 23, 59, 59).isoformat()
                return DateRangeFilter(start_iso=s_iso, end_iso=e_iso, raw_expression=m.group(0))
            except ValueError:
                pass

        # 2. Numeric range on same month: "between 5 and 10 November"
        same_month_pat = re.compile(
            rf"(?:between\s+)?(\d{{1,2}})\s+(?:and|to|-)\s+(\d{{1,2}})\s+({month_names_regex})(?:\s+(\d{{4}}))?",
            re.IGNORECASE
        )
        m = same_month_pat.search(lower)
        if m:
            d1, d2, mo_str, yr_str = m.groups()
            yr = int(yr_str) if yr_str else default_year
            mo = MONTH_MAP[mo_str.lower()]
            try:
                s_iso = datetime(yr, mo, int(d1), 0, 0, 0).isoformat()
                e_iso = datetime(yr, mo, int(d2), 23, 59, 59).isoformat()
                return DateRangeFilter(start_iso=s_iso, end_iso=e_iso, raw_expression=m.group(0))
            except ValueError:
                pass

        # 3. Single specific day: "20 October", "2 Nov", "14 November"
        # Skip single dates preceded by target/change words ("change to 26 Nov", "due 23 Nov") so content mentions aren't mistaken for send-date filters
        single_day_pat = re.compile(
            rf"\b(\d{{1,2}})\s+({month_names_regex})(?:\s+(\d{{4}}))?\b",
            re.IGNORECASE
        )
        m = single_day_pat.search(lower)
        if m:
            prefix = lower[max(0, m.start() - 25):m.start()]
            is_target_date_mention = bool(
                re.search(r"\b(change(?:d)?\s+to|move(?:d)?\s+to|prepone(?:d)?(?:\s+to)?|postpone(?:d)?(?:\s+to)?|due(?:\s+on)?|target|deadline|until|by|before|to)\s*$", prefix)
            )
            if not is_target_date_mention:
                d1, mo_str, yr_str = m.groups()
                yr = int(yr_str) if yr_str else default_year
                mo = MONTH_MAP[mo_str.lower()]
                try:
                    s_iso = datetime(yr, mo, int(d1), 0, 0, 0).isoformat()
                    e_iso = datetime(yr, mo, int(d1), 23, 59, 59).isoformat()
                    return DateRangeFilter(start_iso=s_iso, end_iso=e_iso, raw_expression=m.group(0))
                except ValueError:
                    pass

        # 4. Whole month mention: "in November", "November mein"
        month_only_pat = re.compile(rf"\b({month_names_regex})\b(?:\s+(\d{{4}}))?", re.IGNORECASE)
        m = month_only_pat.search(lower)
        if m:
            mo_str, yr_str = m.groups()
            # Avoid false positive on English word "may" unless capitalized or followed by year/context
            if mo_str.lower() == "may" and "may " not in text and "in may" not in lower and "may mein" not in lower:
                return None
            yr = int(yr_str) if yr_str else default_year
            mo = MONTH_MAP[mo_str.lower()]
            last_day = calendar.monthrange(yr, mo)[1]
            s_iso = datetime(yr, mo, 1, 0, 0, 0).isoformat()
            e_iso = datetime(yr, mo, last_day, 23, 59, 59).isoformat()
            return DateRangeFilter(start_iso=s_iso, end_iso=e_iso, raw_expression=m.group(0))

        return None

    @classmethod
    def parse(
        cls,
        workspace_id: str,
        question: str,
        source_ids: list[str] | None = None,
        source_type: str | None = None,
        explicit_sender: str | None = None,
        explicit_start_date: str | None = None,
        explicit_end_date: str | None = None,
    ) -> ParsedQuery:
        raw = question.strip()
        lower = raw.lower()
        tokens = set(re.findall(r"[a-zA-Z0-9_'-]+", lower))

        # 1. Dynamic workspace participants & year
        senders_in_ws, default_year = cls._get_workspace_context(workspace_id)
        matched_senders: list[str] = []
        if explicit_sender:
            matched_senders.append(explicit_sender)
        for s in senders_in_ws:
            if re.search(rf"\b{re.escape(s.lower())}\b", lower) and s not in matched_senders:
                matched_senders.append(s)

        # 2. Language detection (English vs Hinglish/Mixed)
        hinglish_hits = tokens.intersection(HINGLISH_MARKERS)
        if len(hinglish_hits) >= 2:
            language = "hinglish"
        elif len(hinglish_hits) == 1:
            language = "mixed"
        else:
            language = "en"

        # 3. Quoted phrases
        quoted = re.findall(r'"([^"]+)"|\'([^\']+)\'', raw)
        quoted_phrases = [q[0] or q[1] for q in quoted if (q[0] or q[1]).strip()]

        # 4. Negation & uncertainty preservation
        has_negation = bool(tokens.intersection(NEGATION_WORDS)) or any(p in lower for p in ["koi nahi", "kisi ke paas nahi"])
        has_uncertainty = bool(tokens.intersection(UNCERTAINTY_WORDS))

        # 5. Date range resolution
        if explicit_start_date or explicit_end_date:
            date_range = DateRangeFilter(
                start_iso=explicit_start_date,
                end_iso=explicit_end_date,
                raw_expression="explicit_filter"
            )
        else:
            date_range = cls._extract_date_range(raw, default_year)

        # 6. Temporal Mode & Intent Routing
        temporal_mode = TemporalMode.CURRENT
        if date_range and date_range.start_iso and date_range.end_iso and date_range.start_iso[:10] != date_range.end_iso[:10]:
            temporal_mode = TemporalMode.RANGE
        elif any(w in lower for w in ["original", "before", "pehle", "earlier", "previously", "history", "changed", "badla", "was the"]):
            temporal_mode = TemporalMode.HISTORICAL

        needs_reranking = False

        if any(p in lower for p in ["depends on", "dependency", "dependencies", "blocks", "blocked by", "relationship between"]):
            intent = QueryIntent.GRAPH_RELATION
        elif quoted_phrases:
            intent = QueryIntent.LEXICAL_EXACT
        elif date_range is not None and any(w in lower for w in ["what happened", "changes", "kya hua", "between", "timeline", "activity", "on "]):
            intent = QueryIntent.TIMELINE
            needs_reranking = True
        elif any(w in lower for w in ["decide", "decided", "decision", "changed", "reversed", "scrap", "final", "faisla", "badla", "instead"]):
            intent = QueryIntent.DECISION_HISTORY
            needs_reranking = True
        elif any(w in lower for w in ["who owns", "who is", "responsible", "assigned", "unassigned", "nobody", "status", "finish", "finished", "completed", "done", "pending", "kaun", "kiska", "kiski", "bacha", "baaki", "khatam", "koi nahi"]):
            intent = QueryIntent.STRUCTURED_STATE
        elif any(w in lower for w in ["why", "summarize", "summary", "explain", "discussion", "how did", "kyu", "kyun"]):
            intent = QueryIntent.SEMANTIC_DISCUSSION
            needs_reranking = True
        else:
            intent = QueryIntent.SEMANTIC_DISCUSSION
            needs_reranking = True

        # Preserve negation, uncertainty, names, and dates while cleaning punctuation noise
        normalized_query = re.sub(r"\s+", " ", re.sub(r"[?!.,;]+", " ", lower)).strip()

        # Entities = matched senders + significant non-stopword nouns/identifiers
        stopwords = {"what", "who", "when", "where", "why", "how", "is", "are", "was", "were", "the", "a", "an", "for", "of", "in", "on", "to", "and", "or", "did", "does", "do", "we", "they", "there", "anything", "about", "status", "current", "still", "kya", "kaun", "hai", "hain", "mein", "ka", "ki", "ke", "ko", "se", "aur", "abhi"}
        entities = list(matched_senders)
        for tok in re.findall(r"[a-zA-Z0-9_-]+", raw):
            if tok.lower() not in stopwords and len(tok) > 2 and tok not in entities:
                entities.append(tok)

        return ParsedQuery(
            raw_question=raw,
            normalized_query=normalized_query,
            intent=intent,
            temporal_mode=temporal_mode,
            language=language,
            entities=entities[:15],
            senders=matched_senders,
            date_range=date_range,
            quoted_phrases=quoted_phrases,
            has_negation=has_negation,
            has_uncertainty=has_uncertainty,
            needs_reranking=needs_reranking,
            source_ids=source_ids,
            source_type=source_type
        )
