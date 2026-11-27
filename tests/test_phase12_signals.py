from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from src.backend.config import settings
from src.backend.database import get_db, init_db
from src.backend.main import app
from src.backend.models.workspace import WorkspaceCreate
from src.backend.repositories.canonical_repo import CanonicalRepository
from src.backend.services.extraction_service import ExtractionService
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.signal_service import SignalService
from src.backend.services.workspace_service import WorkspaceService

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def isolated_env(tmp_path):
    old_data = settings.DATA_DIR
    old_db = settings.DATABASE_PATH
    settings.DATA_DIR = tmp_path / "p12_storage"
    settings.DATABASE_PATH = settings.DATA_DIR / "phase12_test.db"
    settings.init_storage()
    init_db()
    yield tmp_path
    settings.DATA_DIR = old_data
    settings.DATABASE_PATH = old_db


def test_proactive_signals_coverage_knowledge_gaps_and_pulse(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="CampusCart Signals WS"))
    rep = IngestionService.ingest_file(
        ws.id, "team_chat.txt", (REPO_ROOT / "data" / "team_chat.txt").read_bytes(), "text/plain"
    )
    # Add an explicit dependency blocker so blocked_task_chain & milestone_at_risk_prerequisites trigger too
    extra = (
        "13/11/26, 10:00 AM - Aarav: Deployment is blocked by payments webhook.\n"
        "13/11/26, 10:05 AM - Meera: Who will verify staging health checks before demo?\n"
    ).encode("utf-8")
    IngestionService.ingest_file(ws.id, "followup.txt", extra, "text/plain")
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)

    client = TestClient(app)
    res = client.get(f"/api/workspaces/{ws.id}/signals")
    assert res.status_code == 200
    data = res.json()
    sig_types = {s["signal_type"] for s in data["items"]}

    assert "task_explicitly_unassigned" in sig_types
    assert "blocked_task_chain" in sig_types
    assert "target_date_passed_unconfirmed" in sig_types
    assert "conflicting_or_reversed_decision" in sig_types
    assert "milestone_at_risk_prerequisites" in sig_types
    assert "unanswered_question_or_request" in sig_types
    assert "task_missing_metadata" in sig_types
    assert "undocumented_repeated_reference" in sig_types

    # Verify knowledge gaps state scope reviewed & say "No explicit ... was found in the reviewed project sources"
    unassigned_sig = next(s for s in data["items"] if s["signal_type"] == "task_explicitly_unassigned")
    assert "no explicit owner was found in the reviewed project sources" in unassigned_sig["explanation"].lower()
    assert "reviewed" in unassigned_sig["scope_reviewed"].lower()

    # Check detail endpoint ("Why am I seeing this?")
    detail_res = client.get(f"/api/workspaces/{ws.id}/signals/{unassigned_sig['id']}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert len(detail["evidence_ids"]) >= 1
    assert len(detail["history"]) >= 1

    # Answered question ("Postgres ya SQLite?" answered immediately afterwards in team_chat.txt) must NOT false-positive
    unanswered_titles = [s["title"].lower() for s in data["items"] if s["signal_type"] == "unanswered_question_or_request"]
    assert not any("postgres ya sqlite" in t for t in unanswered_titles)
    assert any("staging health checks" in t for t in unanswered_titles)

    # Undocumented repeated technology (e.g., Razorpay) auto-resolves once doc covering Razorpay is ingested
    undoc_razor = [
        s for s in data["items"]
        if s["signal_type"] == "undocumented_repeated_reference" and "razorpay" in s["title"].lower()
    ]
    assert len(undoc_razor) == 1
    IngestionService.ingest_file(
        ws.id,
        "razorpay_contract.md",
        b"# Razorpay Integration Spec\n\nWebhook signature verification uses HMAC SHA256.\n",
        "text/markdown",
    )
    after_doc = client.get(
        f"/api/workspaces/{ws.id}/signals/{undoc_razor[0]['id']}"
    ).json()
    assert after_doc["status"] == "resolved"

    # Project Pulse returns factual summary without any invented health %
    pulse = client.get(f"/api/workspaces/{ws.id}/pulse", params={"days": 30}).json()
    assert "opaque health score" in pulse["methodology_note"].lower()
    assert pulse["open_work"]["total_open"] >= 1
    assert pulse["active_signals"]["counts"]["total_returned"] >= 1


def test_false_positives_chat_silence_missing_year_and_delayed_completion(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="False Positive Guard WS"))
    chat = (
        "01/11/26, 9:00 AM - Elena: Task split:\n"
        "Marcus - auth service\n"
        "Elena - api migration\n"
        "02/11/26, 9:30 AM - Marcus: auth service kal tak kar dunga.\n"
        "02/11/26, 9:35 AM - Elena: api migration due 10 Nov.\n"
        # Silence between 02 Nov and 15 Nov, then delayed status message confirming completion!
        "15/11/26, 5:00 PM - Elena: api migration finished on 10 Nov.\n"
    ).encode("utf-8")
    rep = IngestionService.ingest_file(ws.id, "clean_chat.txt", chat, "text/plain")
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)

    client = TestClient(app)
    sig_res = client.get(f"/api/workspaces/{ws.id}/signals", params={"as_of_date": "2026-11-27"}).json()
    items = sig_res["items"]

    # 1. Delayed completion confirmation prevents false overdue alarm on 'api migration'
    assert not any(
        s["signal_type"] == "target_date_passed_unconfirmed" and "api migration" in s["title"].lower()
        for s in items
    )

    # 2. Ambiguous relative date ('kal tak') MUST NOT trigger false overdue target_date_passed_unconfirmed
    assert not any(
        s["signal_type"] == "target_date_passed_unconfirmed" and "auth" in s["title"].lower()
        for s in items
    )

    # 3. Chat silence alone (with no stale threshold configured) does NOT trigger stale_source_data or "nobody worked"
    assert not any(s["signal_type"] == "stale_source_data" for s in items)


def test_stale_threshold_dismissal_preserves_evidence_and_auto_resolution(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Stale & Lifecycle WS"))
    chat = (
        "01/11/26, 10:00 AM - Dev: Task split:\n"
        "Lead - search\n"
        "01/11/26, 10:05 AM - Lead: search koi nahi le raha, koi aur le lo.\n"
        "02/11/26, 10:00 AM - Lead: Confirmed Razorpay.\n"
        "03/11/26, 10:00 AM - Dev: Done auth module.\n"
    ).encode("utf-8")
    rep = IngestionService.ingest_file(ws.id, "old_chat.txt", chat, "text/plain")
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)

    # Backdate source.updated_at by 20 days to verify user-configured threshold
    with get_db() as conn:
        conn.execute(
            "UPDATE sources SET updated_at = '2026-11-01T10:00:00+00:00' WHERE id = ?",
            (rep.source_id,),
        )

    client = TestClient(app)
    # Without configured threshold: no stale signal
    sig0 = client.get(f"/api/workspaces/{ws.id}/signals", params={"as_of_date": "2026-11-27"}).json()
    assert not any(s["signal_type"] == "stale_source_data" for s in sig0["items"])

    # Configure stale threshold = 10 days -> stale_source_data triggers cleanly
    client.patch(f"/api/workspaces/{ws.id}/settings", json={"stale_source_threshold_days": 10})
    sig1 = client.post(
        f"/api/workspaces/{ws.id}/signals/recompute", params={"as_of_date": "2026-11-27"}
    ).json()
    stale_sigs = [s for s in sig1["items"] if s["signal_type"] == "stale_source_data"]
    assert len(stale_sigs) == 1
    assert "absence of a recent upload does not prove team work stopped" in stale_sigs[0]["explanation"].lower()

    # Dismiss signal -> evidence count untouched, signal archived
    unassigned_sig = next(s for s in sig1["items"] if s["signal_type"] == "task_explicitly_unassigned")
    with get_db() as conn:
        ev_before = conn.execute("SELECT COUNT(*) FROM evidence_references WHERE workspace_id = ?", (ws.id,)).fetchone()[0]

    ack = client.post(
        f"/api/workspaces/{ws.id}/signals/{unassigned_sig['id']}/status",
        json={"action": "acknowledge", "note": "Team reviewing ownership"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"

    dis = client.post(
        f"/api/workspaces/{ws.id}/signals/{unassigned_sig['id']}/status",
        json={"action": "dismiss", "note": "Deferred out of scope"},
    )
    assert dis.status_code == 200
    assert dis.json()["status"] == "dismissed"

    with get_db() as conn:
        ev_after = conn.execute("SELECT COUNT(*) FROM evidence_references WHERE workspace_id = ?", (ws.id,)).fetchone()[0]
    assert ev_after == ev_before

    # Recompute does not resurrect dismissed signal
    sig2 = client.get(f"/api/workspaces/{ws.id}/signals").json()
    assert not any(s["id"] == unassigned_sig["id"] for s in sig2["items"])

    # Workspace isolation check
    ws2 = WorkspaceService.create_workspace(WorkspaceCreate(name="Other Isolated WS"))
    assert client.get(f"/api/workspaces/{ws2.id}/signals").json()["items"] == []
