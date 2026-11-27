from typing import Any
from src.backend.database import get_db
from src.backend.models.retrieval import ParsedQuery, QueryIntent, TemporalMode

class StructuredRetriever:
    """
    Executes direct indexed SQL lookups against canonical Task, Decision,
    Milestone, and Timeline tables without expensive vector search or LLM overhead.
    """

    @staticmethod
    def retrieve(workspace_id: str, parsed_query: ParsedQuery) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        with get_db() as conn:
            cursor = conn.cursor()

            # 1. Task projections & history
            if parsed_query.intent in [QueryIntent.STRUCTURED_STATE, QueryIntent.TIMELINE]:
                clauses = ["workspace_id = ?"]
                params: list[Any] = [workspace_id]

                if parsed_query.senders:
                    placeholders = ",".join("?" for _ in parsed_query.senders)
                    clauses.append(f"current_owner_name IN ({placeholders})")
                    params.extend(parsed_query.senders)

                if parsed_query.date_range:
                    if parsed_query.date_range.start_iso:
                        clauses.append("occurred_at >= ?")
                        params.append(parsed_query.date_range.start_iso)
                    if parsed_query.date_range.end_iso:
                        clauses.append("occurred_at <= ?")
                        params.append(parsed_query.date_range.end_iso)

                cursor.execute(f"SELECT * FROM tasks WHERE {' AND '.join(clauses)} ORDER BY occurred_at DESC", params)
                for row in cursor.fetchall():
                    item = dict(row)
                    item["record_type"] = "task_projection"
                    results.append(item)

                if parsed_query.temporal_mode in [TemporalMode.HISTORICAL, TemporalMode.RANGE]:
                    ev_clauses = ["workspace_id = ?"]
                    ev_params: list[Any] = [workspace_id]
                    if parsed_query.date_range and parsed_query.date_range.start_iso:
                        ev_clauses.append("occurred_at >= ?")
                        ev_params.append(parsed_query.date_range.start_iso)
                    if parsed_query.date_range and parsed_query.date_range.end_iso:
                        ev_clauses.append("occurred_at <= ?")
                        ev_params.append(parsed_query.date_range.end_iso)
                    cursor.execute(f"SELECT * FROM task_events WHERE {' AND '.join(ev_clauses)} ORDER BY occurred_at ASC", ev_params)
                    for row in cursor.fetchall():
                        item = dict(row)
                        item["record_type"] = "task_event"
                        results.append(item)

            # 2. Decision projections & history
            if parsed_query.intent in [QueryIntent.DECISION_HISTORY, QueryIntent.STRUCTURED_STATE, QueryIntent.TIMELINE]:
                d_clauses = ["workspace_id = ?"]
                d_params: list[Any] = [workspace_id]
                if parsed_query.date_range:
                    if parsed_query.date_range.start_iso:
                        d_clauses.append("occurred_at >= ?")
                        d_params.append(parsed_query.date_range.start_iso)
                    if parsed_query.date_range.end_iso:
                        d_clauses.append("occurred_at <= ?")
                        d_params.append(parsed_query.date_range.end_iso)

                cursor.execute(f"SELECT * FROM decisions WHERE {' AND '.join(d_clauses)} ORDER BY occurred_at DESC", d_params)
                for row in cursor.fetchall():
                    item = dict(row)
                    item["record_type"] = "decision_projection"
                    results.append(item)

                if parsed_query.intent == QueryIntent.DECISION_HISTORY or parsed_query.temporal_mode != TemporalMode.CURRENT:
                    cursor.execute(f"SELECT * FROM decision_events WHERE {' AND '.join(d_clauses)} ORDER BY occurred_at ASC", d_params)
                    for row in cursor.fetchall():
                        item = dict(row)
                        item["record_type"] = "decision_event"
                        results.append(item)

            # 3. Milestones
            if parsed_query.intent in [QueryIntent.STRUCTURED_STATE, QueryIntent.TIMELINE]:
                cursor.execute("SELECT * FROM milestones WHERE workspace_id = ? ORDER BY occurred_at DESC", (workspace_id,))
                for row in cursor.fetchall():
                    item = dict(row)
                    item["record_type"] = "milestone"
                    results.append(item)

        return results
