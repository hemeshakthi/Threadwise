import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from src.backend.database import get_db
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.retrieval.lexical import STOPWORDS


CLUSTER_TOPIC_GROUPS: list[tuple[str, set[str]]] = [
    ("Tech Stack & Database", {"stack", "django", "react", "firebase", "postgres", "postgresql", "sqlite", "cockroachdb", "mongodb", "schema", "database", "db"}),
    ("Payments & Checkout", {"payment", "payments", "razorpay", "upi", "qr", "kyc", "webhook", "checkout", "billing"}),
    ("Auth & User Flow", {"auth", "login", "signup", "oauth", "auth-wip"}),
    ("UI, Dashboard & Search", {"listings", "dashboard", "seller", "filters", "search", "logo", "ui"}),
    ("Deployment & Hosting", {"deploy", "deployment", "deployed", "render", "railway", "aws", "localhost", "domain", "godaddy"}),
    ("Testing & QA", {"test", "tests", "testing"}),
    ("Deadlines, Demo & Report", {"demo", "prepone", "deadline", "report", "ppt", "nov", "dec", "typo", "date"}),
    ("Team Meet & Agenda", {"meet", "meeting", "library", "agenda", "saturday", "call"}),
]


def _normalize_cutoff(ts_str: str, end_of_day: bool = True) -> str:
    raw = (ts_str or "").strip()
    if not raw:
        raise ValueError("Timestamp/date cannot be empty.")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        datetime.strptime(raw, "%Y-%m-%d")
        return f"{raw}T23:59:59" if end_of_day else f"{raw}T00:00:00"
    try:
        datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"Invalid ISO date/time format '{ts_str}': {exc}") from exc
    return raw


class TemporalService:
    @staticmethod
    def reconstruct_state_as_of(workspace_id: str, as_of: str) -> dict[str, Any]:
        """
        Reconstructs task and decision state strictly as of `as_of` by replaying
        task_events and decision_events up to that timestamp (never reading today's projections).
        """
        cutoff = _normalize_cutoff(as_of, end_of_day=True)

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT te.*, t.title AS task_title, t.normalized_title
                FROM task_events te
                JOIN tasks t ON t.id = te.task_id
                WHERE te.workspace_id = ? AND te.occurred_at <= ?
                ORDER BY te.occurred_at ASC, te.recorded_at ASC
                """,
                (workspace_id, cutoff),
            )
            t_events = [dict(r) for r in cursor.fetchall()]

            cursor.execute(
                """
                SELECT * FROM decision_events
                WHERE workspace_id = ? AND occurred_at <= ?
                ORDER BY occurred_at ASC, recorded_at ASC
                """,
                (workspace_id, cutoff),
            )
            d_events = [dict(r) for r in cursor.fetchall()]

        # Replay TaskEvents cleanly up to cutoff
        tasks_map: dict[str, dict[str, Any]] = {}
        for ev in t_events:
            tid = ev["task_id"]
            blocker = ev["description"] if ev["status_value"] == "blocked" else None
            if tid not in tasks_map:
                tasks_map[tid] = {
                    "task_id": tid,
                    "title": ev["task_title"],
                    "normalized_title": ev["normalized_title"],
                    "owner_name": ev["owner_name"],
                    "status": ev["status_value"] or "proposed",
                    "due_date": ev["commitment_date"],
                    "blocker_summary": blocker,
                    "last_event_type": ev["event_type"],
                    "last_actor": ev["owner_name"],
                    "occurred_at": ev["occurred_at"],
                    "evidence_ids": [ev["evidence_id"]],
                    "event_count": 1,
                }
            else:
                st = tasks_map[tid]
                if ev["owner_name"] is not None or ev["event_type"] == "TASK_UNASSIGNED":
                    st["owner_name"] = ev["owner_name"]
                if ev["status_value"]:
                    st["status"] = ev["status_value"]
                if ev["commitment_date"] is not None:
                    st["due_date"] = ev["commitment_date"]
                if blocker is not None:
                    st["blocker_summary"] = blocker
                st["last_event_type"] = ev["event_type"]
                st["last_actor"] = ev["owner_name"]
                st["occurred_at"] = ev["occurred_at"]
                st["event_count"] += 1
                if ev["evidence_id"] not in st["evidence_ids"]:
                    st["evidence_ids"].append(ev["evidence_id"])

        # Replay DecisionEvents cleanly up to cutoff
        decs_map: dict[str, dict[str, Any]] = {}
        for ev in d_events:
            did = ev["decision_id"]
            if ev["supersedes_decision_id"] and ev["supersedes_decision_id"] in decs_map:
                decs_map[ev["supersedes_decision_id"]]["status"] = "superseded"
                decs_map[ev["supersedes_decision_id"]]["superseded_by"] = did

            if did not in decs_map:
                decs_map[did] = {
                    "decision_id": did,
                    "topic": ev["topic"],
                    "decision_text": ev["decision_text"],
                    "status": ev["status_value"],
                    "proposed_by": ev["proposed_by"],
                    "confirmed_by": json.loads(ev["confirmed_by_json"] or "[]"),
                    "superseded_by": None,
                    "occurred_at": ev["occurred_at"],
                    "evidence_ids": [ev["evidence_id"]],
                }
            else:
                d = decs_map[did]
                if ev["decision_text"]:
                    d["decision_text"] = ev["decision_text"]
                if ev["status_value"]:
                    d["status"] = ev["status_value"]
                d["occurred_at"] = ev["occurred_at"]
                if ev["evidence_id"] not in d["evidence_ids"]:
                    d["evidence_ids"].append(ev["evidence_id"])

        return {
            "workspace_id": workspace_id,
            "as_of": as_of,
            "cutoff_iso": cutoff,
            "tasks": list(tasks_map.values()),
            "decisions": list(decs_map.values()),
            "task_events_replayed": len(t_events),
            "decision_events_replayed": len(d_events),
        }

    @classmethod
    def compare_dates(cls, workspace_id: str, date_a: str, date_b: str) -> dict[str, Any]:
        """Before/after state reconstruction and chronological change summary between two dates."""
        cutoff_a = _normalize_cutoff(date_a, end_of_day=True)
        cutoff_b = _normalize_cutoff(date_b, end_of_day=True)
        if cutoff_a > cutoff_b:
            date_a, date_b = date_b, date_a
            cutoff_a, cutoff_b = cutoff_b, cutoff_a

        state_a = cls.reconstruct_state_as_of(workspace_id, date_a)
        state_b = cls.reconstruct_state_as_of(workspace_id, date_b)

        tasks_a = {t["task_id"]: t for t in state_a["tasks"]}
        tasks_b = {t["task_id"]: t for t in state_b["tasks"]}
        decs_a = {d["decision_id"]: d for d in state_a["decisions"]}
        decs_b = {d["decision_id"]: d for d in state_b["decisions"]}

        tasks_added = [tb for tid, tb in tasks_b.items() if tid not in tasks_a]
        tasks_changed = []
        for tid, tb in tasks_b.items():
            if tid in tasks_a:
                ta = tasks_a[tid]
                diffs = []
                if ta["owner_name"] != tb["owner_name"]:
                    diffs.append(f"Owner: {ta['owner_name'] or 'Unassigned'} -> {tb['owner_name'] or 'Unassigned'}")
                if ta["status"] != tb["status"]:
                    diffs.append(f"Status: {ta['status']} -> {tb['status']}")
                if ta["due_date"] != tb["due_date"]:
                    diffs.append(f"Due: {ta['due_date'] or 'None'} -> {tb['due_date'] or 'None'}")
                if diffs:
                    tasks_changed.append({
                        "task_id": tid,
                        "title": tb["title"],
                        "changes": diffs,
                        "before": ta,
                        "after": tb,
                    })

        decisions_added = [db_item for did, db_item in decs_b.items() if did not in decs_a]
        decisions_changed = []
        for did, db_item in decs_b.items():
            if did in decs_a:
                da_item = decs_a[did]
                if da_item["status"] != db_item["status"] or da_item["decision_text"] != db_item["decision_text"]:
                    decisions_changed.append({
                        "decision_id": did,
                        "topic": db_item["topic"],
                        "before_status": da_item["status"],
                        "after_status": db_item["status"],
                        "before_text": da_item["decision_text"],
                        "after_text": db_item["decision_text"],
                    })

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT 'task' AS kind, te.event_type, t.title AS label, te.owner_name AS actor,
                       COALESCE(te.description, te.status_value) AS new_value, te.occurred_at, te.evidence_id
                FROM task_events te
                JOIN tasks t ON t.id = te.task_id
                WHERE te.workspace_id = ? AND te.occurred_at > ? AND te.occurred_at <= ?
                UNION ALL
                SELECT 'decision' AS kind, de.event_type, de.topic AS label, de.proposed_by AS actor,
                       de.decision_text AS new_value, de.occurred_at, de.evidence_id
                FROM decision_events de
                WHERE de.workspace_id = ? AND de.occurred_at > ? AND de.occurred_at <= ?
                ORDER BY occurred_at ASC
                """,
                (workspace_id, cutoff_a, cutoff_b, workspace_id, cutoff_a, cutoff_b),
            )
            delta_events = [dict(r) for r in cursor.fetchall()]

        for ev in delta_events:
            cit = EvidenceRepository.resolve_citation(workspace_id, ev["evidence_id"])
            ev["citation"] = cit.model_dump() if cit else None

        return {
            "workspace_id": workspace_id,
            "date_a": date_a,
            "date_b": date_b,
            "state_a": state_a,
            "state_b": state_b,
            "tasks_added": tasks_added,
            "tasks_changed": tasks_changed,
            "decisions_added": decisions_added,
            "decisions_changed": decisions_changed,
            "chronological_events": delta_events,
        }

    @staticmethod
    def get_reactions_summary(workspace_id: str) -> dict[str, Any]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT mr.*, s.filename AS source_filename
                FROM message_reactions mr
                JOIN sources s ON s.id = mr.source_id
                WHERE mr.workspace_id = ?
                  AND (s.current_version_id IS NULL OR mr.source_version_id = s.current_version_id)
                ORDER BY mr.occurred_at ASC
                """,
                (workspace_id,),
            )
            items = [dict(r) for r in cursor.fetchall()]

        present = len(items) > 0
        return {
            "workspace_id": workspace_id,
            "reactions_present": present,
            "message": (
                f"{len(items)} explicit reaction event(s) extracted."
                if present
                else "Reactions are not present in this export"
            ),
            "items": items,
        }

    @classmethod
    def reconstruct_threads(cls, workspace_id: str, force: bool = False) -> list[dict[str, Any]]:
        """
        Reconstructs discussion threads separating explicit reply/quote links
        from inferred topic clusters. Never labels inferred clusters as WhatsApp reply chains.
        Preserves existing user-confirmed / ignored threads unless force=True.
        """
        with get_db() as conn:
            cursor = conn.cursor()
            if not force:
                cursor.execute("SELECT COUNT(*) FROM discussion_threads WHERE workspace_id = ?", (workspace_id,))
                if cursor.fetchone()[0] > 0:
                    return cls.list_threads(workspace_id)
            else:
                cursor.execute("DELETE FROM discussion_threads WHERE workspace_id = ?", (workspace_id,))

            cursor.execute(
                """
                SELECT m.id, m.source_id, s.filename AS source_filename, m.line_start, m.line_end,
                       m.raw_timestamp, m.occurred_at, m.sender, m.content, m.language,
                       m.reply_to, m.metadata_json
                FROM messages m
                JOIN sources s ON s.id = m.source_id
                WHERE m.workspace_id = ? AND m.is_system = 0 AND m.is_deleted = 0
                  AND m.message_type != 'reaction'
                  AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)
                ORDER BY m.occurred_at ASC, m.line_start ASC
                """,
                (workspace_id,),
            )
            messages = [dict(r) for r in cursor.fetchall()]

        if not messages:
            return []

        now = datetime.now(timezone.utc).isoformat()
        used_in_explicit: set[str] = set()
        threads_to_save: list[dict[str, Any]] = []

        # 1. Explicit replies & quoted references (when present in source)
        parent_to_children: dict[str, list[tuple[dict, str, float, str]]] = {}
        for idx, msg in enumerate(messages):
            meta = json.loads(msg["metadata_json"] or "{}")
            explicit_info = meta.get("explicit_reply_to")
            reply_q = (msg.get("reply_to") or "").strip()
            if reply_q:
                # Find earliest matching parent message before idx
                parent = next(
                    (
                        pm for pm in reversed(messages[:idx])
                        if reply_q.lower() in pm["content"].lower()
                    ),
                    None,
                )
                if parent:
                    rel_type = "explicit_reply" if explicit_info else "quoted_reference"
                    conf = 1.0 if rel_type == "explicit_reply" else 0.9
                    reason = (
                        f"Explicit reply quoting {parent['sender'] or 'message'} at Line {parent['line_start']}: \"{reply_q[:60]}\""
                    )
                    parent_to_children.setdefault(parent["id"], []).append((msg, rel_type, conf, reason))

        msg_by_id = {m["id"]: m for m in messages}
        for pid, children in parent_to_children.items():
            parent = msg_by_id[pid]
            members = [(parent, "root", children[0][1], children[0][2], "Thread root referenced by explicit reply/quote.")]
            used_in_explicit.add(parent["id"])
            for child_msg, rel_type, conf, reason in children:
                members.append((child_msg, "reply", rel_type, conf, reason))
                used_in_explicit.add(child_msg["id"])

            participants = sorted({m["sender"] for m, _, _, _, _ in members if m["sender"]})
            ts_list = [m["occurred_at"] for m, _, _, _, _ in members if m["occurred_at"]]
            threads_to_save.append({
                "id": str(uuid.uuid4()),
                "title": f"Reply Thread: {parent['content'][:60]}",
                "relationship_type": children[0][1],
                "grouping_method": "explicit_reply_parser" if children[0][1] == "explicit_reply" else "quoted_text_match",
                "confidence": children[0][2],
                "evidence_reason": children[0][3],
                "start_at": min(ts_list) if ts_list else parent["raw_timestamp"],
                "end_at": max(ts_list) if ts_list else parent["raw_timestamp"],
                "participants": participants,
                "key_changes": [f"{m['sender']}: {m['content'][:90]}" for m, _, _, _, _ in members[:3]],
                "members": members,
            })

        # 2. Inferred topic clusters for ungrouped messages (explicitly labeled 'inferred_topic_cluster')
        topic_buckets: dict[str, list[dict]] = {}
        for msg in messages:
            if msg["id"] in used_in_explicit:
                continue
            toks = set(re.findall(r"[a-zA-Z0-9_-]+", msg["content"].lower())) - STOPWORDS
            for topic_label, keywords in CLUSTER_TOPIC_GROUPS:
                if toks.intersection(keywords):
                    topic_buckets.setdefault(topic_label, []).append(msg)
                    break

        for topic_label, bucket in topic_buckets.items():
            if len(bucket) < 2:
                continue
            participants = sorted({m["sender"] for m in bucket if m["sender"]})
            ts_list = [m["occurred_at"] for m in bucket if m["occurred_at"]]
            key_changes = [
                f"{m['sender'] or 'System'} ({m['raw_timestamp']}): {m['content'][:100]}"
                for m in (bucket[0], bucket[-1])
            ]
            members = [
                (
                    m,
                    "member",
                    "inferred_topic_cluster",
                    0.75,
                    f"Inferred topic cluster '{topic_label}' via keyword & temporal co-occurrence (not a native WhatsApp reply chain).",
                )
                for m in bucket
            ]
            threads_to_save.append({
                "id": str(uuid.uuid4()),
                "title": f"Topic Discussion: {topic_label}",
                "relationship_type": "inferred_topic_cluster",
                "grouping_method": "topic_keyword_clustering",
                "confidence": 0.75,
                "evidence_reason": f"Grouped {len(bucket)} messages mentioning '{topic_label}' concepts. Note: Inferred topic cluster, NOT an explicit WhatsApp reply chain.",
                "start_at": min(ts_list) if ts_list else bucket[0]["raw_timestamp"],
                "end_at": max(ts_list) if ts_list else bucket[-1]["raw_timestamp"],
                "participants": participants,
                "key_changes": key_changes,
                "members": members,
            })

        with get_db() as conn:
            cursor = conn.cursor()
            for th in threads_to_save:
                cursor.execute(
                    """
                    INSERT INTO discussion_threads (
                        id, workspace_id, title, relationship_type, grouping_method, confidence,
                        evidence_reason, start_at, end_at, participants_json, key_changes_json,
                        user_status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                    """,
                    (
                        th["id"], workspace_id, th["title"], th["relationship_type"], th["grouping_method"],
                        th["confidence"], th["evidence_reason"], th["start_at"], th["end_at"],
                        json.dumps(th["participants"]), json.dumps(th["key_changes"]), now, now,
                    ),
                )
                for m, role, rel_type, conf, reason in th["members"]:
                    cursor.execute(
                        """
                        INSERT INTO discussion_thread_messages (
                            id, thread_id, workspace_id, message_id, role, relationship_type, confidence, reason, is_removed
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                        """,
                        (str(uuid.uuid4()), th["id"], workspace_id, m["id"], role, rel_type, conf, reason),
                    )

        return cls.list_threads(workspace_id)

    @classmethod
    def list_threads(cls, workspace_id: str, include_ignored: bool = False) -> list[dict[str, Any]]:
        with get_db() as conn:
            cursor = conn.cursor()
            clause = "workspace_id = ?" + ("" if include_ignored else " AND user_status != 'ignored'")
            cursor.execute(
                f"SELECT * FROM discussion_threads WHERE {clause} ORDER BY start_at ASC",
                (workspace_id,),
            )
            th_rows = [dict(r) for r in cursor.fetchall()]

            threads = []
            for tr in th_rows:
                cursor.execute(
                    """
                    SELECT dtm.role, dtm.relationship_type AS edge_type, dtm.confidence, dtm.reason,
                           m.id AS message_id, m.source_id, s.filename AS source_filename,
                           m.line_start, m.line_end, m.raw_timestamp, m.occurred_at, m.sender, m.content, m.language
                    FROM discussion_thread_messages dtm
                    JOIN messages m ON m.id = dtm.message_id
                    JOIN sources s ON s.id = m.source_id
                    WHERE dtm.thread_id = ? AND dtm.workspace_id = ? AND dtm.is_removed = 0
                    ORDER BY m.occurred_at ASC, m.line_start ASC
                    """,
                    (tr["id"], workspace_id),
                )
                msgs = [dict(r) for r in cursor.fetchall()]
                threads.append({
                    "id": tr["id"],
                    "workspace_id": tr["workspace_id"],
                    "title": tr["title"],
                    "relationship_type": tr["relationship_type"],
                    "grouping_method": tr["grouping_method"],
                    "confidence": tr["confidence"],
                    "evidence_reason": tr["evidence_reason"],
                    "start_at": tr["start_at"],
                    "end_at": tr["end_at"],
                    "participants": json.loads(tr["participants_json"] or "[]"),
                    "key_changes": json.loads(tr["key_changes_json"] or "[]"),
                    "user_status": tr["user_status"],
                    "messages": msgs,
                })
        return threads

    @staticmethod
    def correct_thread(
        workspace_id: str,
        thread_id: str,
        action: str,
        message_id: str | None = None,
        reason: str = "",
        actor: str = "user",
    ) -> dict[str, Any]:
        """Applies an audited user correction to a discussion thread (ignore, confirm, or unlink_message)."""
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM discussion_threads WHERE id = ? AND workspace_id = ?",
                (thread_id, workspace_id),
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"Discussion thread '{thread_id}' not found in workspace '{workspace_id}'.")

            prev_state = dict(row)
            if action == "ignore":
                cursor.execute(
                    "UPDATE discussion_threads SET user_status = 'ignored', updated_at = ? WHERE id = ?",
                    (now, thread_id),
                )
            elif action == "confirm":
                cursor.execute(
                    "UPDATE discussion_threads SET user_status = 'confirmed', updated_at = ? WHERE id = ?",
                    (now, thread_id),
                )
            elif action == "unlink_message":
                if not message_id:
                    raise ValueError("message_id is required for 'unlink_message' action.")
                cursor.execute(
                    "UPDATE discussion_thread_messages SET is_removed = 1 WHERE thread_id = ? AND message_id = ? AND workspace_id = ?",
                    (thread_id, message_id, workspace_id),
                )
                cursor.execute("UPDATE discussion_threads SET updated_at = ? WHERE id = ?", (now, thread_id))
            else:
                raise ValueError(f"Unsupported thread correction action '{action}'.")

            cursor.execute(
                """
                INSERT INTO audit_events (
                    id, workspace_id, actor, action, target_type, target_id,
                    previous_state_json, new_state_json, reason, recorded_at
                ) VALUES (?, ?, ?, ?, 'discussion_thread', ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, actor, f"THREAD_{action.upper()}", thread_id,
                    json.dumps(prev_state), json.dumps({"action": action, "message_id": message_id}),
                    reason or f"User performed thread {action}", now,
                ),
            )

        all_threads = TemporalService.list_threads(workspace_id, include_ignored=True)
        updated = next((t for t in all_threads if t["id"] == thread_id), None)
        assert updated is not None
        return updated
