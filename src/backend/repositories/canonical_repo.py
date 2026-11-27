import json
import uuid
from datetime import datetime, timezone
from src.backend.database import get_db
from src.backend.telemetry import workspace_cache
from src.backend.models.common import ExtractionMethod, ValidationState
from src.backend.models.canonical import (
    TaskEventCreate,
    TaskEventResponse,
    TaskProjectionResponse,
    TaskCorrectionRequest,
    DecisionEventCreate,
    DecisionEventResponse,
    DecisionProjectionResponse,
    DecisionCorrectionRequest,
    MilestoneResponse,
    AuditEventResponse,
)

class CanonicalRepository:
    @staticmethod
    def _verify_evidence_in_workspace(cursor, workspace_id: str, evidence_id: str, source_id: str | None = None):
        cursor.execute(
            "SELECT id, source_id FROM evidence_references WHERE id = ? AND workspace_id = ?",
            (evidence_id, workspace_id)
        )
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"EvidenceReference '{evidence_id}' does not exist in workspace '{workspace_id}'.")
        if source_id and row["source_id"] != source_id:
            raise ValueError(f"EvidenceReference '{evidence_id}' does not belong to source '{source_id}'.")

    @staticmethod
    def append_task_event(workspace_id: str, payload: TaskEventCreate) -> tuple[TaskEventResponse, TaskProjectionResponse]:
        """
        Appends an immutable TaskEvent and updates the derived TaskProjection.
        If the current projection is user-confirmed, non-user extractions do NOT overwrite it.
        """
        now = datetime.now(timezone.utc).isoformat()
        event_id = str(uuid.uuid4())
        task_id = payload.task_id or str(uuid.uuid4())
        norm_title = payload.normalized_title or payload.title.strip().lower()

        with get_db() as conn:
            cursor = conn.cursor()
            CanonicalRepository._verify_evidence_in_workspace(cursor, workspace_id, payload.evidence_id, payload.source_id)

            # Check if existing task projection exists
            cursor.execute(
                "SELECT * FROM tasks WHERE id = ? AND workspace_id = ?",
                (task_id, workspace_id)
            )
            existing_task = cursor.fetchone()

            # Check latest event for this task to supersede valid_to
            cursor.execute(
                """
                SELECT id FROM task_events
                WHERE task_id = ? AND workspace_id = ? AND valid_to IS NULL
                ORDER BY occurred_at DESC, recorded_at DESC LIMIT 1
                """,
                (task_id, workspace_id)
            )
            prev_event = cursor.fetchone()
            if prev_event:
                cursor.execute(
                    """
                    UPDATE task_events
                    SET valid_to = ?, superseded_by_event_id = ?
                    WHERE id = ?
                    """,
                    (payload.occurred_at, event_id, prev_event["id"])
                )

            # Insert immutable TaskEvent
            cursor.execute(
                """
                INSERT INTO task_events (
                    id, workspace_id, task_id, event_type, title,
                    owner_entity_id, owner_name, status_value, commitment_date, description,
                    occurred_at, recorded_at, valid_from, valid_to, superseded_by_event_id,
                    extraction_method, confidence, validation_state, is_user_confirmed,
                    schema_version, source_id, evidence_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, '1.0', ?, ?)
                """,
                (
                    event_id, workspace_id, task_id, payload.event_type, payload.title,
                    payload.owner_entity_id, payload.owner_name, payload.status_value,
                    payload.commitment_date, payload.description,
                    payload.occurred_at, now, payload.occurred_at,
                    payload.extraction_method.value, payload.confidence,
                    payload.validation_state.value, 1 if payload.is_user_confirmed else 0,
                    payload.source_id, payload.evidence_id
                )
            )

            # Update derived TaskProjection unless protected by user confirmation
            should_update_projection = True
            if existing_task and existing_task["is_user_confirmed"] and payload.extraction_method != ExtractionMethod.USER_CORRECTION:
                should_update_projection = False

            if not existing_task:
                cursor.execute(
                    """
                    INSERT INTO tasks (
                        id, workspace_id, title, normalized_title,
                        current_owner_entity_id, current_owner_name, current_status,
                        commitment_date, blocker_summary, latest_event_id,
                        occurred_at, recorded_at, valid_from, valid_to,
                        extraction_method, confidence, validation_state, is_user_confirmed, schema_version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, '1.0')
                    """,
                    (
                        task_id, workspace_id, payload.title, norm_title,
                        payload.owner_entity_id, payload.owner_name, payload.status_value,
                        payload.commitment_date, payload.description if payload.status_value == "blocked" else None,
                        event_id, payload.occurred_at, now, payload.occurred_at,
                        payload.extraction_method.value, payload.confidence,
                        payload.validation_state.value, 1 if payload.is_user_confirmed else 0
                    )
                )
            elif should_update_projection:
                cursor.execute(
                    """
                    UPDATE tasks SET
                        title = ?, normalized_title = ?,
                        current_owner_entity_id = ?, current_owner_name = ?,
                        current_status = ?, commitment_date = COALESCE(?, commitment_date),
                        latest_event_id = ?, occurred_at = ?, recorded_at = ?, valid_from = ?,
                        extraction_method = ?, confidence = ?, validation_state = ?,
                        is_user_confirmed = ?
                    WHERE id = ? AND workspace_id = ?
                    """,
                    (
                        payload.title, norm_title,
                        payload.owner_entity_id, payload.owner_name,
                        payload.status_value, payload.commitment_date,
                        event_id, payload.occurred_at, now, payload.occurred_at,
                        payload.extraction_method.value, payload.confidence,
                        payload.validation_state.value, 1 if payload.is_user_confirmed else 0,
                        task_id, workspace_id
                    )
                )

            # Link evidence
            cursor.execute(
                """
                INSERT OR IGNORE INTO task_evidence_links (task_id, evidence_id, workspace_id)
                VALUES (?, ?, ?)
                """,
                (task_id, payload.evidence_id, workspace_id)
            )

            cursor.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ?", (task_id, workspace_id))
            proj_row = cursor.fetchone()
            cursor.execute("SELECT evidence_id FROM task_evidence_links WHERE task_id = ? AND workspace_id = ?", (task_id, workspace_id))
            ev_ids = [r["evidence_id"] for r in cursor.fetchall()]

        event_resp = TaskEventResponse(
            id=event_id,
            workspace_id=workspace_id,
            task_id=task_id,
            event_type=payload.event_type,
            title=payload.title,
            owner_entity_id=payload.owner_entity_id,
            owner_name=payload.owner_name,
            status_value=payload.status_value,
            commitment_date=payload.commitment_date,
            description=payload.description,
            occurred_at=payload.occurred_at,
            recorded_at=now,
            valid_from=payload.occurred_at,
            valid_to=None,
            superseded_by_event_id=None,
            extraction_method=payload.extraction_method,
            confidence=payload.confidence,
            validation_state=payload.validation_state,
            is_user_confirmed=payload.is_user_confirmed,
            source_id=payload.source_id,
            evidence_id=payload.evidence_id
        )

        proj_resp = TaskProjectionResponse(
            id=proj_row["id"],
            workspace_id=proj_row["workspace_id"],
            title=proj_row["title"],
            normalized_title=proj_row["normalized_title"],
            current_owner_entity_id=proj_row["current_owner_entity_id"],
            current_owner_name=proj_row["current_owner_name"],
            current_status=proj_row["current_status"],
            commitment_date=proj_row["commitment_date"],
            blocker_summary=proj_row["blocker_summary"],
            latest_event_id=proj_row["latest_event_id"],
            occurred_at=proj_row["occurred_at"],
            recorded_at=proj_row["recorded_at"],
            valid_from=proj_row["valid_from"],
            valid_to=proj_row["valid_to"],
            extraction_method=ExtractionMethod(proj_row["extraction_method"]),
            confidence=proj_row["confidence"],
            validation_state=ValidationState(proj_row["validation_state"]),
            is_user_confirmed=bool(proj_row["is_user_confirmed"]),
            schema_version=proj_row["schema_version"],
            evidence_ids=ev_ids
        )
        return event_resp, proj_resp

    @staticmethod
    def correct_task(workspace_id: str, task_id: str, correction: TaskCorrectionRequest) -> TaskProjectionResponse:
        """
        Applies an explicit user correction to a task, preserving history in task_events
        and recording an AuditEvent. Marks the task as is_user_confirmed=True.
        """
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ?", (task_id, workspace_id))
            existing = cursor.fetchone()
            if not existing:
                raise ValueError(f"Task '{task_id}' not found in workspace '{workspace_id}'.")

            cursor.execute(
                "SELECT source_id FROM evidence_references WHERE id = ? AND workspace_id = ?",
                (correction.evidence_id, workspace_id)
            )
            ev = cursor.fetchone()
            if not ev:
                raise ValueError(f"Evidence '{correction.evidence_id}' not found in workspace '{workspace_id}'.")

            prev_state = dict(existing)
            audit_id = str(uuid.uuid4())
            new_state = {
                "owner_name": correction.owner_name,
                "status_value": correction.status_value,
                "commitment_date": correction.commitment_date
            }
            cursor.execute(
                """
                INSERT INTO audit_events (
                    id, workspace_id, actor, action, target_type, target_id,
                    previous_state_json, new_state_json, reason, recorded_at
                ) VALUES (?, ?, ?, 'USER_CORRECTED', 'task', ?, ?, ?, ?, ?)
                """,
                (
                    audit_id, workspace_id, correction.actor, task_id,
                    json.dumps(prev_state), json.dumps(new_state), correction.reason, now
                )
            )

        _, proj = CanonicalRepository.append_task_event(
            workspace_id,
            TaskEventCreate(
                task_id=task_id,
                event_type="USER_CORRECTED",
                title=prev_state["title"],
                owner_name=correction.owner_name,
                status_value=correction.status_value,
                commitment_date=correction.commitment_date,
                description=correction.reason,
                occurred_at=now,
                source_id=ev["source_id"],
                evidence_id=correction.evidence_id,
                extraction_method=ExtractionMethod.USER_CORRECTION,
                confidence=1.0,
                validation_state=ValidationState.USER_CONFIRMED,
                is_user_confirmed=True
            )
        )
        workspace_cache.invalidate_workspace(workspace_id)
        return proj

    @staticmethod
    def get_task_history(workspace_id: str, task_id: str) -> list[TaskEventResponse]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM task_events
                WHERE workspace_id = ? AND task_id = ?
                ORDER BY occurred_at ASC, recorded_at ASC
                """,
                (workspace_id, task_id)
            )
            rows = cursor.fetchall()

        return [
            TaskEventResponse(
                id=r["id"],
                workspace_id=r["workspace_id"],
                task_id=r["task_id"],
                event_type=r["event_type"],
                title=r["title"],
                owner_entity_id=r["owner_entity_id"],
                owner_name=r["owner_name"],
                status_value=r["status_value"],
                commitment_date=r["commitment_date"],
                description=r["description"],
                occurred_at=r["occurred_at"],
                recorded_at=r["recorded_at"],
                valid_from=r["valid_from"],
                valid_to=r["valid_to"],
                superseded_by_event_id=r["superseded_by_event_id"],
                extraction_method=ExtractionMethod(r["extraction_method"]),
                confidence=r["confidence"],
                validation_state=ValidationState(r["validation_state"]),
                is_user_confirmed=bool(r["is_user_confirmed"]),
                schema_version=r["schema_version"],
                source_id=r["source_id"],
                evidence_id=r["evidence_id"]
            )
            for r in rows
        ]

    @staticmethod
    def reconstruct_tasks_as_of(workspace_id: str, as_of_iso: str) -> list[TaskEventResponse]:
        """Reconstructs the active task state at any historical timestamp."""
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM task_events
                WHERE workspace_id = ?
                  AND valid_from <= ?
                  AND (valid_to IS NULL OR valid_to > ?)
                ORDER BY occurred_at ASC
                """,
                (workspace_id, as_of_iso, as_of_iso)
            )
            rows = cursor.fetchall()

        return [
            TaskEventResponse(
                id=r["id"],
                workspace_id=r["workspace_id"],
                task_id=r["task_id"],
                event_type=r["event_type"],
                title=r["title"],
                owner_entity_id=r["owner_entity_id"],
                owner_name=r["owner_name"],
                status_value=r["status_value"],
                commitment_date=r["commitment_date"],
                description=r["description"],
                occurred_at=r["occurred_at"],
                recorded_at=r["recorded_at"],
                valid_from=r["valid_from"],
                valid_to=r["valid_to"],
                superseded_by_event_id=r["superseded_by_event_id"],
                extraction_method=ExtractionMethod(r["extraction_method"]),
                confidence=r["confidence"],
                validation_state=ValidationState(r["validation_state"]),
                is_user_confirmed=bool(r["is_user_confirmed"]),
                schema_version=r["schema_version"],
                source_id=r["source_id"],
                evidence_id=r["evidence_id"]
            )
            for r in rows
        ]

    @staticmethod
    def append_decision_event(workspace_id: str, payload: DecisionEventCreate) -> tuple[DecisionEventResponse, DecisionProjectionResponse]:
        """
        Appends an immutable DecisionEvent and updates the derived DecisionProjection.
        Supports superseding earlier decisions while preserving full history.
        """
        now = datetime.now(timezone.utc).isoformat()
        event_id = str(uuid.uuid4())
        decision_id = payload.decision_id or str(uuid.uuid4())
        norm_topic = payload.topic.strip().lower()

        with get_db() as conn:
            cursor = conn.cursor()
            CanonicalRepository._verify_evidence_in_workspace(cursor, workspace_id, payload.evidence_id, payload.source_id)

            cursor.execute("SELECT * FROM decisions WHERE id = ? AND workspace_id = ?", (decision_id, workspace_id))
            existing_dec = cursor.fetchone()

            # Close valid_to on previous active event for this decision
            cursor.execute(
                """
                SELECT id FROM decision_events
                WHERE decision_id = ? AND workspace_id = ? AND valid_to IS NULL
                ORDER BY occurred_at DESC, recorded_at DESC LIMIT 1
                """,
                (decision_id, workspace_id)
            )
            prev_event = cursor.fetchone()
            if prev_event:
                cursor.execute(
                    """
                    UPDATE decision_events
                    SET valid_to = ?, superseded_by_event_id = ?
                    WHERE id = ?
                    """,
                    (payload.occurred_at, event_id, prev_event["id"])
                )

            # If this decision supersedes an earlier distinct decision_id, mark the old decision superseded!
            if payload.supersedes_decision_id:
                cursor.execute(
                    """
                    UPDATE decisions
                    SET current_status = 'superseded', superseded_by_decision_id = ?, valid_to = ?
                    WHERE id = ? AND workspace_id = ?
                    """,
                    (decision_id, payload.occurred_at, payload.supersedes_decision_id, workspace_id)
                )
                cursor.execute(
                    """
                    UPDATE decision_events
                    SET valid_to = ?
                    WHERE decision_id = ? AND workspace_id = ? AND valid_to IS NULL
                    """,
                    (payload.occurred_at, payload.supersedes_decision_id, workspace_id)
                )

            cursor.execute(
                """
                INSERT INTO decision_events (
                    id, workspace_id, decision_id, event_type, topic, decision_text,
                    proposed_by, confirmed_by_json, status_value, supersedes_decision_id,
                    occurred_at, recorded_at, valid_from, valid_to, superseded_by_event_id,
                    extraction_method, confidence, validation_state, is_user_confirmed,
                    schema_version, source_id, evidence_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, '1.0', ?, ?)
                """,
                (
                    event_id, workspace_id, decision_id, payload.event_type, payload.topic,
                    payload.decision_text, payload.proposed_by, json.dumps(payload.confirmed_by),
                    payload.status_value, payload.supersedes_decision_id,
                    payload.occurred_at, now, payload.occurred_at,
                    payload.extraction_method.value, payload.confidence,
                    payload.validation_state.value, 1 if payload.is_user_confirmed else 0,
                    payload.source_id, payload.evidence_id
                )
            )

            should_update_projection = True
            if existing_dec and existing_dec["is_user_confirmed"] and payload.extraction_method != ExtractionMethod.USER_CORRECTION:
                should_update_projection = False

            if not existing_dec:
                cursor.execute(
                    """
                    INSERT INTO decisions (
                        id, workspace_id, topic, normalized_topic, current_decision_text,
                        current_status, proposed_by, confirmed_by_json, superseded_by_decision_id,
                        latest_event_id, occurred_at, recorded_at, valid_from, valid_to,
                        extraction_method, confidence, validation_state, is_user_confirmed, schema_version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, NULL, ?, ?, ?, ?, '1.0')
                    """,
                    (
                        decision_id, workspace_id, payload.topic, norm_topic,
                        payload.decision_text, payload.status_value, payload.proposed_by,
                        json.dumps(payload.confirmed_by), event_id,
                        payload.occurred_at, now, payload.occurred_at,
                        payload.extraction_method.value, payload.confidence,
                        payload.validation_state.value, 1 if payload.is_user_confirmed else 0
                    )
                )
            elif should_update_projection:
                cursor.execute(
                    """
                    UPDATE decisions SET
                        topic = ?, normalized_topic = ?, current_decision_text = ?,
                        current_status = ?, proposed_by = COALESCE(?, proposed_by),
                        confirmed_by_json = ?, latest_event_id = ?,
                        occurred_at = ?, recorded_at = ?, valid_from = ?,
                        extraction_method = ?, confidence = ?, validation_state = ?,
                        is_user_confirmed = ?
                    WHERE id = ? AND workspace_id = ?
                    """,
                    (
                        payload.topic, norm_topic, payload.decision_text,
                        payload.status_value, payload.proposed_by,
                        json.dumps(payload.confirmed_by), event_id,
                        payload.occurred_at, now, payload.occurred_at,
                        payload.extraction_method.value, payload.confidence,
                        payload.validation_state.value, 1 if payload.is_user_confirmed else 0,
                        decision_id, workspace_id
                    )
                )

            cursor.execute(
                """
                INSERT OR IGNORE INTO decision_evidence_links (decision_id, evidence_id, workspace_id)
                VALUES (?, ?, ?)
                """,
                (decision_id, payload.evidence_id, workspace_id)
            )

            cursor.execute("SELECT * FROM decisions WHERE id = ? AND workspace_id = ?", (decision_id, workspace_id))
            proj_row = cursor.fetchone()
            cursor.execute("SELECT evidence_id FROM decision_evidence_links WHERE decision_id = ? AND workspace_id = ?", (decision_id, workspace_id))
            ev_ids = [r["evidence_id"] for r in cursor.fetchall()]

        event_resp = DecisionEventResponse(
            id=event_id,
            workspace_id=workspace_id,
            decision_id=decision_id,
            event_type=payload.event_type,
            topic=payload.topic,
            decision_text=payload.decision_text,
            proposed_by=payload.proposed_by,
            confirmed_by=payload.confirmed_by,
            status_value=payload.status_value,
            supersedes_decision_id=payload.supersedes_decision_id,
            occurred_at=payload.occurred_at,
            recorded_at=now,
            valid_from=payload.occurred_at,
            valid_to=None,
            superseded_by_event_id=None,
            extraction_method=payload.extraction_method,
            confidence=payload.confidence,
            validation_state=payload.validation_state,
            is_user_confirmed=payload.is_user_confirmed,
            source_id=payload.source_id,
            evidence_id=payload.evidence_id
        )

        proj_resp = DecisionProjectionResponse(
            id=proj_row["id"],
            workspace_id=proj_row["workspace_id"],
            topic=proj_row["topic"],
            normalized_topic=proj_row["normalized_topic"],
            current_decision_text=proj_row["current_decision_text"],
            current_status=proj_row["current_status"],
            proposed_by=proj_row["proposed_by"],
            confirmed_by=json.loads(proj_row["confirmed_by_json"]),
            superseded_by_decision_id=proj_row["superseded_by_decision_id"],
            latest_event_id=proj_row["latest_event_id"],
            occurred_at=proj_row["occurred_at"],
            recorded_at=proj_row["recorded_at"],
            valid_from=proj_row["valid_from"],
            valid_to=proj_row["valid_to"],
            extraction_method=ExtractionMethod(proj_row["extraction_method"]),
            confidence=proj_row["confidence"],
            validation_state=ValidationState(proj_row["validation_state"]),
            is_user_confirmed=bool(proj_row["is_user_confirmed"]),
            schema_version=proj_row["schema_version"],
            evidence_ids=ev_ids
        )
        return event_resp, proj_resp

    @staticmethod
    def get_decision_history(workspace_id: str, decision_id: str) -> list[DecisionEventResponse]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM decision_events
                WHERE workspace_id = ? AND decision_id = ?
                ORDER BY occurred_at ASC, recorded_at ASC
                """,
                (workspace_id, decision_id)
            )
            rows = cursor.fetchall()

        return [
            DecisionEventResponse(
                id=r["id"],
                workspace_id=r["workspace_id"],
                decision_id=r["decision_id"],
                event_type=r["event_type"],
                topic=r["topic"],
                decision_text=r["decision_text"],
                proposed_by=r["proposed_by"],
                confirmed_by=json.loads(r["confirmed_by_json"]),
                status_value=r["status_value"],
                supersedes_decision_id=r["supersedes_decision_id"],
                occurred_at=r["occurred_at"],
                recorded_at=r["recorded_at"],
                valid_from=r["valid_from"],
                valid_to=r["valid_to"],
                superseded_by_event_id=r["superseded_by_event_id"],
                extraction_method=ExtractionMethod(r["extraction_method"]),
                confidence=r["confidence"],
                validation_state=ValidationState(r["validation_state"]),
                is_user_confirmed=bool(r["is_user_confirmed"]),
                schema_version=r["schema_version"],
                source_id=r["source_id"],
                evidence_id=r["evidence_id"]
            )
            for r in rows
        ]

    @staticmethod
    def list_audit_events(workspace_id: str) -> list[AuditEventResponse]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM audit_events WHERE workspace_id = ? ORDER BY recorded_at DESC",
                (workspace_id,)
            )
            rows = cursor.fetchall()
        return [AuditEventResponse(**dict(r)) for r in rows]

    @staticmethod
    def _row_to_task_projection(cursor, row) -> TaskProjectionResponse:
        cursor.execute(
            "SELECT evidence_id FROM task_evidence_links WHERE task_id = ? AND workspace_id = ?",
            (row["id"], row["workspace_id"])
        )
        ev_ids = [r["evidence_id"] for r in cursor.fetchall()]
        keys = row.keys()
        return TaskProjectionResponse(
            id=row["id"],
            workspace_id=row["workspace_id"],
            title=row["title"],
            normalized_title=row["normalized_title"],
            current_owner_entity_id=row["current_owner_entity_id"],
            current_owner_name=row["current_owner_name"],
            current_status=row["current_status"],
            commitment_date=row["commitment_date"],
            blocker_summary=row["blocker_summary"],
            latest_event_id=row["latest_event_id"],
            has_conflict=bool(row["has_conflict"]) if "has_conflict" in keys else False,
            conflict_notes=row["conflict_notes"] if "conflict_notes" in keys else None,
            occurred_at=row["occurred_at"],
            recorded_at=row["recorded_at"],
            valid_from=row["valid_from"],
            valid_to=row["valid_to"],
            extraction_method=ExtractionMethod(row["extraction_method"]),
            confidence=row["confidence"],
            validation_state=ValidationState(row["validation_state"]),
            is_user_confirmed=bool(row["is_user_confirmed"]),
            schema_version=row["schema_version"],
            evidence_ids=ev_ids,
        )

    @staticmethod
    def list_tasks(workspace_id: str, status: str | None = None, owner: str | None = None) -> list[TaskProjectionResponse]:
        clauses = ["workspace_id = ?"]
        params: list = [workspace_id]
        if status:
            clauses.append("current_status = ?")
            params.append(status)
        if owner:
            clauses.append("LOWER(current_owner_name) = LOWER(?)")
            params.append(owner)
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(f"SELECT * FROM tasks WHERE {' AND '.join(clauses)} ORDER BY occurred_at DESC", params)
            rows = cursor.fetchall()
            return [CanonicalRepository._row_to_task_projection(cursor, r) for r in rows]

    @staticmethod
    def get_task(workspace_id: str, task_id: str) -> TaskProjectionResponse | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tasks WHERE workspace_id = ? AND id = ?", (workspace_id, task_id))
            row = cursor.fetchone()
            return CanonicalRepository._row_to_task_projection(cursor, row) if row else None

    @staticmethod
    def mark_task_conflict(workspace_id: str, task_id: str, conflict_notes: str):
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE tasks
                SET has_conflict = 1, conflict_notes = ?, current_status = 'conflicting'
                WHERE id = ? AND workspace_id = ? AND is_user_confirmed = 0
                """,
                (conflict_notes, task_id, workspace_id)
            )

    @staticmethod
    def _row_to_decision_projection(cursor, row) -> DecisionProjectionResponse:
        cursor.execute(
            "SELECT evidence_id FROM decision_evidence_links WHERE decision_id = ? AND workspace_id = ?",
            (row["id"], row["workspace_id"])
        )
        ev_ids = [r["evidence_id"] for r in cursor.fetchall()]
        keys = row.keys()
        return DecisionProjectionResponse(
            id=row["id"],
            workspace_id=row["workspace_id"],
            topic=row["topic"],
            normalized_topic=row["normalized_topic"],
            current_decision_text=row["current_decision_text"],
            current_status=row["current_status"],
            proposed_by=row["proposed_by"],
            confirmed_by=json.loads(row["confirmed_by_json"]),
            superseded_by_decision_id=row["superseded_by_decision_id"],
            latest_event_id=row["latest_event_id"],
            has_conflict=bool(row["has_conflict"]) if "has_conflict" in keys else False,
            conflict_notes=row["conflict_notes"] if "conflict_notes" in keys else None,
            occurred_at=row["occurred_at"],
            recorded_at=row["recorded_at"],
            valid_from=row["valid_from"],
            valid_to=row["valid_to"],
            extraction_method=ExtractionMethod(row["extraction_method"]),
            confidence=row["confidence"],
            validation_state=ValidationState(row["validation_state"]),
            is_user_confirmed=bool(row["is_user_confirmed"]),
            schema_version=row["schema_version"],
            evidence_ids=ev_ids,
        )

    @staticmethod
    def list_decisions(workspace_id: str, status: str | None = None) -> list[DecisionProjectionResponse]:
        clauses = ["workspace_id = ?"]
        params: list = [workspace_id]
        if status:
            clauses.append("current_status = ?")
            params.append(status)
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(f"SELECT * FROM decisions WHERE {' AND '.join(clauses)} ORDER BY occurred_at DESC", params)
            rows = cursor.fetchall()
            return [CanonicalRepository._row_to_decision_projection(cursor, r) for r in rows]

    @staticmethod
    def get_decision(workspace_id: str, decision_id: str) -> DecisionProjectionResponse | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM decisions WHERE workspace_id = ? AND id = ?", (workspace_id, decision_id))
            row = cursor.fetchone()
            return CanonicalRepository._row_to_decision_projection(cursor, row) if row else None

    @staticmethod
    def correct_decision(workspace_id: str, decision_id: str, correction: DecisionCorrectionRequest) -> DecisionProjectionResponse:
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM decisions WHERE id = ? AND workspace_id = ?", (decision_id, workspace_id))
            existing = cursor.fetchone()
            if not existing:
                raise ValueError(f"Decision '{decision_id}' not found in workspace '{workspace_id}'.")

            cursor.execute(
                "SELECT source_id FROM evidence_references WHERE id = ? AND workspace_id = ?",
                (correction.evidence_id, workspace_id)
            )
            ev = cursor.fetchone()
            if not ev:
                raise ValueError(f"Evidence '{correction.evidence_id}' not found in workspace '{workspace_id}'.")

            prev_state = dict(existing)
            cursor.execute(
                """
                INSERT INTO audit_events (
                    id, workspace_id, actor, action, target_type, target_id,
                    previous_state_json, new_state_json, reason, recorded_at
                ) VALUES (?, ?, ?, 'USER_CORRECTED', 'decision', ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, correction.actor, decision_id,
                    json.dumps(prev_state),
                    json.dumps({"decision_text": correction.decision_text, "status_value": correction.status_value}),
                    correction.reason, now
                )
            )

        _, proj = CanonicalRepository.append_decision_event(
            workspace_id,
            DecisionEventCreate(
                decision_id=decision_id,
                event_type="USER_CORRECTED",
                topic=prev_state["topic"],
                decision_text=correction.decision_text,
                proposed_by=prev_state["proposed_by"],
                status_value=correction.status_value,
                occurred_at=now,
                source_id=ev["source_id"],
                evidence_id=correction.evidence_id,
                extraction_method=ExtractionMethod.USER_CORRECTION,
                confidence=1.0,
                validation_state=ValidationState.USER_CONFIRMED,
                is_user_confirmed=True,
            )
        )
        workspace_cache.invalidate_workspace(workspace_id)
        return proj

    @staticmethod
    def upsert_entity(workspace_id: str, canonical_name: str, entity_type: str, evidence_id: str, occurred_at: str) -> str:
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cursor = conn.cursor()
            CanonicalRepository._verify_evidence_in_workspace(cursor, workspace_id, evidence_id)
            cursor.execute(
                "SELECT id FROM entities WHERE workspace_id = ? AND LOWER(canonical_name) = LOWER(?) AND entity_type = ?",
                (workspace_id, canonical_name.strip(), entity_type)
            )
            row = cursor.fetchone()
            if row:
                ent_id = row["id"]
            else:
                ent_id = str(uuid.uuid4())
                cursor.execute(
                    """
                    INSERT INTO entities (
                        id, workspace_id, canonical_name, entity_type, aliases_json,
                        extraction_method, confidence, validation_state, schema_version, occurred_at, recorded_at
                    ) VALUES (?, ?, ?, ?, '[]', 'deterministic_rule', 1.0, 'validated', '1.0', ?, ?)
                    """,
                    (ent_id, workspace_id, canonical_name.strip(), entity_type, occurred_at, now)
                )
            cursor.execute(
                """
                INSERT INTO entity_mentions (id, workspace_id, entity_id, evidence_id, mention_text, occurred_at, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), workspace_id, ent_id, evidence_id, canonical_name.strip(), occurred_at, now)
            )
            return ent_id

