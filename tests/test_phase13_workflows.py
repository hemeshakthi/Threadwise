from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from src.backend.config import settings
from src.backend.database import init_db
from src.backend.main import app
from src.backend.models.workspace import WorkspaceCreate
from src.backend.services.extraction_service import ExtractionService
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.workspace_service import WorkspaceService

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def isolated_env(tmp_path):
    old_data = settings.DATA_DIR
    old_db = settings.DATABASE_PATH
    old_gemini = settings.GEMINI_API_KEY
    old_openai = settings.OPENAI_API_KEY
    settings.DATA_DIR = tmp_path / "p13_storage"
    settings.DATABASE_PATH = settings.DATA_DIR / "phase13_test.db"
    settings.GEMINI_API_KEY = None
    settings.OPENAI_API_KEY = None
    settings.init_storage()
    init_db()
    yield tmp_path
    settings.DATA_DIR = old_data
    settings.DATABASE_PATH = old_db
    settings.GEMINI_API_KEY = old_gemini
    settings.OPENAI_API_KEY = old_openai


def test_smart_reply_insufficient_contradictory_edits_and_never_autosent(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Smart Reply WS"))
    chat = (
        "01/11/26, 9:00 AM - Elena: Task split:\n"
        "Marcus - billing engine\n"
        "02/11/26, 9:15 AM - Marcus: billing engine done.\n"
        "02/11/26, 9:30 AM - Elena: billing engine done.\n"
    ).encode("utf-8")
    rep = IngestionService.ingest_file(ws.id, "reply_chat.txt", chat, "text/plain")
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)

    client = TestClient(app)

    # 1. Insufficient context / no prior commitment test
    d_sparse = client.post(
        f"/api/workspaces/{ws.id}/reply-drafts",
        json={"target_type": "custom", "target_text": "quantum hardware firmware schedule"},
    )
    assert d_sparse.status_code == 200
    sparse = d_sparse.json()
    assert sparse["insufficient_context"] is True
    assert any("no prior explicit task commitment" in u.lower() or "insufficient project context" in u.lower() for u in sparse["uncertain_points"])
    assert sparse["is_sent"] is False
    assert sparse["run_status"] == "completed"

    # 2. Contradictory facts test (conflicting completion claims on 'billing engine')
    d_conf = client.post(
        f"/api/workspaces/{ws.id}/reply-drafts",
        json={"target_type": "custom", "target_text": "What is the status of billing engine?"},
    )
    assert d_conf.status_code == 200
    conf = d_conf.json()
    assert len(conf["contradictions"]) >= 1
    assert any(c["epistemic_status"] == "conflicted" for c in conf["claims_review"])
    assert conf["is_sent"] is False

    # 3. Edit, Transform (shorten / clearer / change_tone), and Copy (is_copied=True, is_sent STILL False)
    edited = client.patch(
        f"/api/workspaces/{ws.id}/reply-drafts/{conf['id']}",
        json={"edited_text": "Custom verified edit: awaiting resolution between Marcus and Elena."},
    )
    assert edited.status_code == 200
    assert edited.json()["version"] == 2
    assert edited.json()["is_sent"] is False

    shorter = client.post(
        f"/api/workspaces/{ws.id}/reply-drafts/{conf['id']}/transform",
        json={"action": "shorten"},
    )
    assert shorter.status_code == 200
    assert shorter.json()["length_pref"] == "short"

    copied = client.post(f"/api/workspaces/{ws.id}/reply-drafts/{conf['id']}/copy")
    assert copied.status_code == 200
    assert copied.json()["is_copied"] is True
    assert copied.json()["is_sent"] is False
    assert "not sent automatically" in copied.json()["notice"].lower()

    # 4. Require LLM without API key -> failed run with clear configuration error
    fail_res = client.post(
        f"/api/workspaces/{ws.id}/reply-drafts",
        json={"target_type": "custom", "target_text": "billing engine", "require_llm": True},
    )
    assert fail_res.status_code == 503
    err_body = fail_res.json()
    err_msg = (err_body.get("message") or err_body.get("detail") or "").lower()
    assert "provider is unavailable" in err_msg
    runs = client.get(f"/api/workspaces/{ws.id}/workflow-runs", params={"workflow_type": "smart_reply"}).json()
    assert any(r["status"] == "failed" and r["error_message"] for r in runs)


def test_meeting_agenda_no_milestones_ambiguous_attendees_and_blocker(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Agenda WS"))
    chat = (
        "01/11/26, 9:00 AM - Elena: Deployment is blocked by Auth Service.\n"
        "01/11/26, 9:05 AM - Marcus: Auth Service needs OAuth secret review.\n"
        "02/11/26, 10:00 AM - Priya: Demo Day 10 Nov (already passed relative to late Nov).\n"
    ).encode("utf-8")
    IngestionService.ingest_file(ws.id, "agenda_chat.txt", chat, "text/plain")

    client = TestClient(app)
    res = client.post(
        f"/api/workspaces/{ws.id}/meeting-agenda",
        json={"participants": ["Elena"], "topics": ["Deployment", "Auth"]},
    )
    assert res.status_code == 200
    ag = res.json()
    assert ag["report_type"] == "meeting_agenda"
    assert ag["run_status"] == "completed"

    # Real blocker surfaced with suggested action & evidence
    sec_blockers = next(s for s in ag["sections"] if s["key"] == "blockers")
    assert any("auth service" in it["label"].lower() and "deployment" in it["label"].lower() for it in sec_blockers["items"])
    assert len(sec_blockers["evidence_ids"]) >= 1

    # Confirmed vs Inferred attendees separation (Elena confirmed; Marcus/Priya inferred only)
    sec_log = next(s for s in ag["sections"] if s["key"] == "logistics")
    labels = " ".join(it["label"] for it in sec_log["items"])
    assert "Confirmed attendees (1): Elena" in labels
    assert "Inferred project contributors (attendance NOT confirmed)" in labels
    assert "Marcus" in labels
    assert "Not specified by user (not invented)" in labels

    # No upcoming milestones explicit state
    sec_ms = next(s for s in ag["sections"] if s["key"] == "milestones")
    assert any("no upcoming milestones found" in it["label"].lower() for it in sec_ms["items"])

    # Edit, Save Version & Export Markdown
    upd = client.patch(
        f"/api/workspaces/{ws.id}/reports/{ag['id']}",
        json={"edited_markdown": ag["content_markdown"] + "\n- Moderator Note: Start with Deployment blocker.\n"},
    )
    assert upd.status_code == 200
    assert upd.json()["version"] == 2

    exp = client.get(f"/api/workspaces/{ws.id}/reports/{ag['id']}/export")
    assert exp.status_code == 200
    assert "text/markdown" in exp.headers["content-type"]
    assert "Moderator Note" in exp.text


def test_onboarding_sparse_role_cutoff_and_unconfirmed_architecture(isolated_env):
    client = TestClient(app)

    # 1. Sparse workspace onboarding brief does NOT fabricate missing details
    ws_sparse = WorkspaceService.create_workspace(WorkspaceCreate(name="Sparse Onboarding WS"))
    res_sp = client.post(
        f"/api/workspaces/{ws_sparse.id}/onboarding-brief",
        json={"role": "Platform Engineer"},
    )
    assert res_sp.status_code == 200
    sp_data = res_sp.json()
    assert any(s["epistemic_status"] == "sparse_insufficient_evidence" for s in sp_data["sections"])

    # 2. Full project with historical cutoff & unconfirmed proposed architecture
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Full Onboarding WS"))
    rep = IngestionService.ingest_file(
        ws.id, "team_chat.txt", (REPO_ROOT / "data" / "team_chat.txt").read_bytes(), "text/plain"
    )
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)
    IngestionService.ingest_file(
        ws.id,
        "arch.md",
        b"# Tech Architecture\n\nDjango backend and PostgreSQL are confirmed. Redis Streams (proposed) for queue.\n",
        "text/markdown",
    )

    # Historical cutoff BEFORE Nov 2 switch to Razorpay test mode (2026-10-28)
    ob_cut = client.post(
        f"/api/workspaces/{ws.id}/onboarding-brief",
        json={"role": "Payments Engineer", "cutoff_date": "2026-10-28"},
    )
    assert ob_cut.status_code == 200
    cut_data = ob_cut.json()
    dec_sec = next(s for s in cut_data["sections"] if s["key"] == "decisions")
    dec_text = " ".join(it["label"].lower() for it in dec_sec["items"])
    assert "razorpay test mode" not in dec_text  # Nov 2 decision excluded by Oct 28 cutoff!

    # Full present brief separates Confirmed vs Proposed architecture & prioritizes role
    ob_now = client.post(
        f"/api/workspaces/{ws.id}/onboarding-brief",
        json={"role": "Payments Engineer"},
    )
    assert ob_now.status_code == 200
    now_data = ob_now.json()
    arch_sec = next(s for s in now_data["sections"] if s["key"] == "architecture")
    redis_items = [it for it in arch_sec["items"] if "redis" in it["label"].lower()]
    assert len(redis_items) >= 1
    assert all(it["epistemic_status"] == "inferred_or_unverified" for it in redis_items)

    # Role-relevant item appears first in role tasks section
    rt_sec = next(s for s in now_data["sections"] if s["key"] == "tasks_blockers_milestones")
    assert "Role-relevant" in rt_sec["items"][0]["label"]

    # Universal chat commands discoverability (/agenda and /onboard)
    chat_ag = client.post(f"/api/workspaces/{ws.id}/ask", json={"question": "/agenda"}).json()
    assert chat_ag["route_used"] == ["workflow_meeting_agenda"]
    chat_ob = client.post(f"/api/workspaces/{ws.id}/ask", json={"question": "/onboard for Backend Engineer"}).json()
    assert chat_ob["route_used"] == ["workflow_onboarding_brief"]
