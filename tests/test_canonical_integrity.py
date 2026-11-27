import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from src.backend.main import create_app
from src.backend.models.workspace import WorkspaceCreate, WorkspaceSettingsUpdate
from src.backend.models.evidence import EvidenceReferenceCreate
from src.backend.models.canonical import TaskEventCreate, TaskCorrectionRequest, DecisionEventCreate
from src.backend.models.common import ExtractionMethod, ValidationState
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.ingestion_service import IngestionService
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.repositories.canonical_repo import CanonicalRepository
from src.backend.database import get_db

@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c

def test_citation_resolver_message_and_document(client):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Citation WS"))
    chat_bytes = Path("data/team_chat.txt").read_bytes()
    report = IngestionService.ingest_file(ws.id, "team_chat.txt", chat_bytes, "text/plain")

    # Fetch message at line 71 ("haan. Razorpay test mode final. QR wala scrap.")
    msgs_res = client.get(f"/api/workspaces/{ws.id}/sources/{report.source_id}/messages?search=QR%20wala%20scrap")
    assert msgs_res.status_code == 200
    msg = msgs_res.json()["messages"][0]
    assert msg["sender"] == "Aarav"
    assert msg["line_start"] == 71

    # Create evidence reference via API
    ev_res = client.post(
        f"/api/workspaces/{ws.id}/evidence",
        json={"source_id": report.source_id, "message_id": msg["id"]}
    )
    assert ev_res.status_code == 201
    ev_id = ev_res.json()["id"]

    # Resolve citation via API
    cit_res = client.get(f"/api/workspaces/{ws.id}/evidence/{ev_id}")
    assert cit_res.status_code == 200
    cit = cit_res.json()
    assert cit["evidence_id"] == ev_id
    assert cit["source_filename"] == "team_chat.txt"
    assert cit["source_version"] == 1
    assert cit["sender"] == "Aarav"
    assert cit["line_start"] == 71
    assert cit["line_end"] == 71
    assert "Razorpay test mode final" in cit["exact_excerpt"]

    # Also test DocumentBlock citation
    md_report = IngestionService.ingest_file(
        ws.id, "spec.md", b"# Database\n\nPostgreSQL is used for primary storage.", "text/markdown"
    )
    blk_res = client.get(f"/api/workspaces/{ws.id}/sources/{md_report.source_id}/blocks")
    blk = blk_res.json()["blocks"][0]

    blk_ev_res = client.post(
        f"/api/workspaces/{ws.id}/evidence",
        json={"source_id": md_report.source_id, "block_id": blk["id"]}
    )
    assert blk_ev_res.status_code == 201
    blk_cit = client.get(f"/api/workspaces/{ws.id}/evidence/{blk_ev_res.json()['id']}").json()
    assert blk_cit["target_type"] == "document_block"
    assert blk_cit["heading"] == "Database"
    assert "PostgreSQL" in blk_cit["exact_excerpt"]

def test_workspace_isolation_and_invalid_evidence_rejection(client):
    ws_a = WorkspaceService.create_workspace(WorkspaceCreate(name="Workspace A"))
    ws_b = WorkspaceService.create_workspace(WorkspaceCreate(name="Workspace B"))

    chat_bytes = Path("data/team_chat.txt").read_bytes()
    rep_a = IngestionService.ingest_file(ws_a.id, "team_chat.txt", chat_bytes)

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM messages WHERE workspace_id = ? LIMIT 1", (ws_a.id,))
        msg_a_id = cursor.fetchone()["id"]

    ev_a = EvidenceRepository.create_evidence(
        ws_a.id, EvidenceReferenceCreate(source_id=rep_a.source_id, message_id=msg_a_id)
    )

    # Workspace B cannot resolve Workspace A's evidence ID
    assert EvidenceRepository.resolve_citation(ws_b.id, ev_a.id) is None
    res = client.get(f"/api/workspaces/{ws_b.id}/evidence/{ev_a.id}")
    assert res.status_code == 404
    assert res.json()["error_code"] == "HTTP_404"
    assert "X-Request-ID" in res.headers

    # Workspace B cannot create evidence pointing to Workspace A's source/message
    with pytest.raises(ValueError):
        EvidenceRepository.create_evidence(
            ws_b.id, EvidenceReferenceCreate(source_id=rep_a.source_id, message_id=msg_a_id)
        )

    # Nonexistent message_id is rejected
    with pytest.raises(ValueError):
        EvidenceRepository.create_evidence(
            ws_a.id, EvidenceReferenceCreate(source_id=rep_a.source_id, message_id="nonexistent-msg-id")
        )

    # Invalid span is rejected
    with pytest.raises(ValueError):
        EvidenceRepository.create_evidence(
            ws_a.id, EvidenceReferenceCreate(source_id=rep_a.source_id, message_id=msg_a_id, char_start=50, char_end=10)
        )

def test_source_versioning_and_idempotency(client):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Versioning WS"))

    v1_bytes = b"03/10/26, 9:14 PM - Aarav: Initial message\n"
    rep1 = IngestionService.ingest_file(ws.id, "chat.txt", v1_bytes)
    assert rep1.version_number == 1
    assert rep1.is_duplicate is False

    # Re-upload identical content -> idempotent
    rep_dup = IngestionService.ingest_file(ws.id, "chat.txt", v1_bytes)
    assert rep_dup.is_duplicate is True
    assert rep_dup.source_id == rep1.source_id
    assert rep_dup.version_number == 1

    # Upload modified content with same filename -> creates version 2
    v2_bytes = b"03/10/26, 9:14 PM - Aarav: Initial message\n04/10/26, 10:00 AM - Priya: Added update\n"
    rep2 = IngestionService.ingest_file(ws.id, "chat.txt", v2_bytes)
    assert rep2.is_duplicate is False
    assert rep2.source_id == rep1.source_id
    assert rep2.version_number == 2
    assert rep2.total_messages == 2

    versions = IngestionService.list_source_versions(ws.id, rep1.source_id)
    assert len(versions) == 2
    assert [v.version_number for v in versions] == [2, 1]

    # Active messages endpoint returns version 2 (2 messages)
    msgs_v2 = client.get(f"/api/workspaces/{ws.id}/sources/{rep1.source_id}/messages").json()
    assert msgs_v2["total"] == 2

    # Historical version 1 still accessible by version_id
    msgs_v1 = client.get(
        f"/api/workspaces/{ws.id}/sources/{rep1.source_id}/messages?version_id={rep1.source_version_id}"
    ).json()
    assert msgs_v1["total"] == 1

def test_task_history_time_travel_and_user_correction_protection():
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Temporal Tasks WS"))
    chat_bytes = Path("data/team_chat.txt").read_bytes()
    rep = IngestionService.ingest_file(ws.id, "team_chat.txt", chat_bytes)

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, line_start FROM messages WHERE workspace_id = ? AND line_start IN (17, 59, 90)", (ws.id,))
        msg_map = {r["line_start"]: r["id"] for r in cursor.fetchall()}

    ev_17 = EvidenceRepository.create_evidence(ws.id, EvidenceReferenceCreate(source_id=rep.source_id, message_id=msg_map[17]))
    ev_59 = EvidenceRepository.create_evidence(ws.id, EvidenceReferenceCreate(source_id=rep.source_id, message_id=msg_map[59]))
    ev_90 = EvidenceRepository.create_evidence(ws.id, EvidenceReferenceCreate(source_id=rep.source_id, message_id=msg_map[90]))

    # 1. Initial assignment (05 Oct)
    _, proj1 = CanonicalRepository.append_task_event(ws.id, TaskEventCreate(
        event_type="ASSIGNED",
        title="Authentication",
        owner_name="Rohan",
        status_value="assigned",
        occurred_at="2026-10-05T20:02:00",
        source_id=rep.source_id,
        evidence_id=ev_17.id
    ))
    task_id = proj1.id

    # 2. Reassignment (24 Oct)
    _, proj2 = CanonicalRepository.append_task_event(ws.id, TaskEventCreate(
        task_id=task_id,
        event_type="REASSIGNED",
        title="Authentication",
        owner_name="Kabir",
        status_value="assigned",
        occurred_at="2026-10-24T23:25:00",
        source_id=rep.source_id,
        evidence_id=ev_59.id
    ))

    # 3. Completion (10 Nov)
    _, proj3 = CanonicalRepository.append_task_event(ws.id, TaskEventCreate(
        task_id=task_id,
        event_type="COMPLETED",
        title="Authentication",
        owner_name="Kabir",
        status_value="completed",
        occurred_at="2026-11-10T21:12:00",
        source_id=rep.source_id,
        evidence_id=ev_90.id
    ))

    assert proj3.current_owner_name == "Kabir"
    assert proj3.current_status == "completed"
    assert len(proj3.evidence_ids) == 3

    # History preserves all 3 events
    history = CanonicalRepository.get_task_history(ws.id, task_id)
    assert len(history) == 3
    assert history[0].owner_name == "Rohan"
    assert history[0].valid_to == "2026-10-24T23:25:00"
    assert history[2].valid_to is None

    # Time travel: state as of 15 Oct must show Rohan
    oct15 = CanonicalRepository.reconstruct_tasks_as_of(ws.id, "2026-10-15T00:00:00")
    assert len(oct15) == 1
    assert oct15[0].owner_name == "Rohan"

    # User correction protects against automated overwrite
    corrected = CanonicalRepository.correct_task(ws.id, task_id, TaskCorrectionRequest(
        owner_name="Kabir",
        status_value="completed",
        reason="Verified merged PR in repo",
        evidence_id=ev_90.id,
        actor="reviewer"
    ))
    assert corrected.is_user_confirmed is True

    audits = CanonicalRepository.list_audit_events(ws.id)
    assert len(audits) == 1
    assert audits[0].action == "USER_CORRECTED"

    # Simulated automated re-extraction must NOT overwrite user-confirmed projection
    _, after_reextract = CanonicalRepository.append_task_event(ws.id, TaskEventCreate(
        task_id=task_id,
        event_type="ASSIGNED",
        title="Authentication",
        owner_name="Rohan",
        status_value="pending",
        occurred_at="2026-11-11T10:00:00",
        source_id=rep.source_id,
        evidence_id=ev_17.id,
        extraction_method=ExtractionMethod.DETERMINISTIC_RULE
    ))
    assert after_reextract.current_owner_name == "Kabir"
    assert after_reextract.current_status == "completed"
    assert after_reextract.is_user_confirmed is True

def test_decision_supersession_and_cascade_deletion():
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Decisions WS"))
    rep = IngestionService.ingest_file(ws.id, "team_chat.txt", Path("data/team_chat.txt").read_bytes())

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, line_start FROM messages WHERE workspace_id = ? AND line_start IN (56, 71)", (ws.id,))
        msg_map = {r["line_start"]: r["id"] for r in cursor.fetchall()}

    ev_56 = EvidenceRepository.create_evidence(ws.id, EvidenceReferenceCreate(source_id=rep.source_id, message_id=msg_map[56]))
    ev_71 = EvidenceRepository.create_evidence(ws.id, EvidenceReferenceCreate(source_id=rep.source_id, message_id=msg_map[71]))

    # Old decision (20 Oct)
    _, dec1 = CanonicalRepository.append_decision_event(ws.id, DecisionEventCreate(
        event_type="CONFIRMED",
        topic="payment_integration",
        decision_text="UPI QR manual confirmation",
        proposed_by="Rohan",
        confirmed_by=["Meera", "Aarav"],
        status_value="confirmed",
        occurred_at="2026-10-20T20:16:00",
        source_id=rep.source_id,
        evidence_id=ev_56.id
    ))

    # Reversal decision (02 Nov)
    _, dec2 = CanonicalRepository.append_decision_event(ws.id, DecisionEventCreate(
        event_type="CONFIRMED",
        topic="payment_integration",
        decision_text="Razorpay test mode",
        proposed_by="Kabir",
        confirmed_by=["Aarav", "Meera"],
        status_value="confirmed",
        supersedes_decision_id=dec1.id,
        occurred_at="2026-11-02T20:49:00",
        source_id=rep.source_id,
        evidence_id=ev_71.id
    ))

    # Verify old decision marked superseded while preserved
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT current_status, superseded_by_decision_id, valid_to FROM decisions WHERE id = ?", (dec1.id,))
        old_row = cursor.fetchone()
    assert old_row["current_status"] == "superseded"
    assert old_row["superseded_by_decision_id"] == dec2.id
    assert old_row["valid_to"] == "2026-11-02T20:49:00"

    # Verify deleting the source cascades cleanly to messages and evidence
    assert IngestionService.delete_source(ws.id, rep.source_id) is True
    assert EvidenceRepository.resolve_citation(ws.id, ev_71.id) is None

def test_workspace_settings_and_error_envelopes(client):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Settings WS"))
    res = client.get(f"/api/workspaces/{ws.id}/settings")
    assert res.status_code == 200
    assert res.json()["default_language"] == "auto"
    assert res.json()["external_search_enabled"] is False

    upd = client.patch(
        f"/api/workspaces/{ws.id}/settings",
        json={"default_language": "hinglish", "external_search_enabled": True}
    )
    assert upd.status_code == 200
    assert upd.json()["default_language"] == "hinglish"
    assert upd.json()["external_search_enabled"] is True

    # Validation error envelope check
    bad = client.patch(f"/api/workspaces/{ws.id}/settings", json={"default_language": "invalid_lang"})
    assert bad.status_code == 422
    assert bad.json()["error_code"] == "VALIDATION_ERROR"

def test_resolve_ten_distinct_evidence_ids_against_source(client):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Ten Citations WS"))
    raw_lines = Path("data/team_chat.txt").read_text(encoding="utf-8").splitlines()
    rep = IngestionService.ingest_file(ws.id, "team_chat.txt", Path("data/team_chat.txt").read_bytes())

    target_lines = [4, 12, 17, 33, 41, 49, 56, 71, 84, 90]
    with get_db() as conn:
        cursor = conn.cursor()
        placeholders = ",".join("?" for _ in target_lines)
        cursor.execute(
            f"SELECT id, line_start, line_end FROM messages WHERE workspace_id = ? AND source_id = ? AND line_start IN ({placeholders})",
            [ws.id, rep.source_id] + target_lines
        )
        msg_rows = {r["line_start"]: r for r in cursor.fetchall()}

    assert len(msg_rows) == 10

    for ln in target_lines:
        row = msg_rows[ln]
        ev = EvidenceRepository.create_evidence(
            ws.id, EvidenceReferenceCreate(source_id=rep.source_id, message_id=row["id"])
        )
        cit = client.get(f"/api/workspaces/{ws.id}/evidence/{ev.id}").json()
        assert cit["line_start"] == ln
        assert cit["source_filename"] == "team_chat.txt"
        raw_line = raw_lines[ln - 1]
        # Verify sender and first line of excerpt match raw file line
        first_excerpt_line = cit["exact_excerpt"].splitlines()[0]
        assert first_excerpt_line in raw_line
        if cit["sender"]:
            assert f" - {cit['sender']}: " in raw_line

def test_cross_workspace_source_and_message_isolation(client):
    ws_a = WorkspaceService.create_workspace(WorkspaceCreate(name="WS Alpha"))
    ws_b = WorkspaceService.create_workspace(WorkspaceCreate(name="WS Beta"))
    rep_a = IngestionService.ingest_file(ws_a.id, "team_chat.txt", Path("data/team_chat.txt").read_bytes())

    # Workspace B cannot see Workspace A's source or messages
    assert client.get(f"/api/workspaces/{ws_b.id}/sources/{rep_a.source_id}").status_code == 404
    assert client.get(f"/api/workspaces/{ws_b.id}/sources/{rep_a.source_id}/messages").status_code == 404
    assert client.delete(f"/api/workspaces/{ws_b.id}/sources/{rep_a.source_id}").status_code == 404
    assert len(client.get(f"/api/workspaces/{ws_b.id}/sources").json()) == 0
