from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from src.backend.config import settings
from src.backend.database import get_db, init_db
from src.backend.main import app
from src.backend.models.canonical import TaskCorrectionRequest
from src.backend.models.workspace import WorkspaceCreate
from src.backend.repositories.canonical_repo import CanonicalRepository
from src.backend.services.extraction_service import ExtractionService
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.workspace_service import WorkspaceService

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def isolated_env(tmp_path):
    old_data = settings.DATA_DIR
    old_db = settings.DATABASE_PATH
    settings.DATA_DIR = tmp_path / "p11_storage"
    settings.DATABASE_PATH = settings.DATA_DIR / "phase11_test.db"
    settings.init_storage()
    init_db()
    yield tmp_path
    settings.DATA_DIR = old_data
    settings.DATABASE_PATH = old_db


def test_explicit_inferred_cycle_and_dependency_review(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Dependency Map WS"))
    chat = (
        "01/11/26, 9:00 AM - Elena: Deployment is blocked by Auth Service and DB Schema.\n"
        "01/11/26, 9:05 AM - Marcus: First QA Regression then Beta Rollout.\n"
        "01/11/26, 9:10 AM - Elena: Task Alpha blocks Task Beta.\n"
        "01/11/26, 9:12 AM - Marcus: Task Beta blocks Task Alpha.\n"
    ).encode("utf-8")
    IngestionService.ingest_file(ws.id, "deps.txt", chat, "text/plain")

    client = TestClient(app)
    res = client.get(f"/api/workspaces/{ws.id}/dependencies")
    assert res.status_code == 200
    data = res.json()

    # Every edge must reference valid workspace evidence & citation
    assert data["counts"]["total_active_edges"] >= 5
    for e in data["edges"]:
        assert e["evidence_id"]
        assert e["citation"] is not None

    # Explicit edges vs inferred edge distinction
    explicit = [e for e in data["edges"] if not e["is_inferred"]]
    inferred = [e for e in data["edges"] if e["is_inferred"]]
    assert any("deployment" in e["to_task_title"].lower() and "auth" in e["from_task_title"].lower() for e in explicit)
    assert any("deployment" in e["to_task_title"].lower() and "schema" in e["from_task_title"].lower() for e in explicit)
    assert any("qa regression" in e["from_task_title"].lower() and "beta rollout" in e["to_task_title"].lower() for e in inferred)

    # Upstream & downstream chains
    dep_task = next(t for t in data["tasks"] if "deployment" in t["title"].lower())
    dep_chain = data["chains"][dep_task["id"]]
    upstream_titles = [u["title"].lower() for u in dep_chain["upstream_blockers"]]
    assert any("auth" in t for t in upstream_titles)
    assert any("schema" in t for t in upstream_titles)

    # Cycle detection: detected cleanly, edges NOT silently deleted
    assert data["has_cycles"] is True
    assert data["counts"]["cycle_count"] >= 1
    assert any("task alpha" in c["message"].lower() and "task beta" in c["message"].lower() for c in data["cycles"])

    # User confirms inferred edge -> audited & promoted to explicit user_confirmed
    inf_edge = inferred[0]
    conf_res = client.post(
        f"/api/workspaces/{ws.id}/dependencies/{inf_edge['id']}/review",
        json={"action": "confirm", "reason": "Verified rollout order"},
    )
    assert conf_res.status_code == 200
    assert conf_res.json()["is_inferred"] == 0
    assert conf_res.json()["is_user_confirmed"] == 1

    # User removes one cycle edge -> cycle clears, audit logged, edge NOT resurrected on re-extract
    cycle_edge_id = data["cycles"][0]["edge_ids"][0]
    rem_res = client.post(
        f"/api/workspaces/{ws.id}/dependencies/{cycle_edge_id}/review",
        json={"action": "remove", "reason": "Break false circular link"},
    )
    assert rem_res.status_code == 200
    assert rem_res.json()["is_removed"] == 1

    re_ext = client.post(f"/api/workspaces/{ws.id}/dependencies/extract").json()
    assert re_ext["has_cycles"] is False

    # Confirm audit events were written
    audits = CanonicalRepository.list_audit_events(ws.id)
    actions = {a.action for a in audits}
    assert {"DEPENDENCY_CONFIRMED", "DEPENDENCY_REMOVED"}.issubset(actions)


def test_milestones_date_changes_passed_unconfirmed_and_explicit_completion(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Milestones WS"))
    chat = (
        "01/10/26, 10:00 AM - Lead: Beta Launch target 10 Nov. Demo Day 4 Dec.\n"
        "05/11/26, 11:00 AM - Lead: Demo day prepone to 27 Nov.\n"
        "09/11/26, 12:00 PM - Lead: Correction, Demo Day 26 Nov, live deployed link chahiye.\n"
        "12/11/26, 4:00 PM - Lead: Security Audit deadline 18 Nov.\n"
        "18/11/26, 5:00 PM - Lead: Security Audit completed on 18 Nov.\n"
    ).encode("utf-8")
    IngestionService.ingest_file(ws.id, "milestones.txt", chat, "text/plain")

    client = TestClient(app)
    res = client.get(f"/api/workspaces/{ws.id}/milestones", params={"as_of_date": "2026-11-27"})
    assert res.status_code == 200
    ms = res.json()

    # 1. Demo Day date changes (2026-12-04 -> 2026-11-27 -> 2026-11-26) AND passed target without completion proof
    demo = next(m for m in ms if m["milestone_key"] == "demo_day")
    assert demo["target_date_iso"] == "2026-11-26"
    assert demo["actual_date_iso"] is None
    assert demo["target_date_passed"] is True
    assert demo["effective_status"] == "completion_unconfirmed"
    assert "passed; completion not confirmed" in demo["status_note"].lower()
    assert len(demo["history"]) >= 3
    hist_dates = [h["target_date_iso"] for h in demo["history"] if h["target_date_iso"]]
    assert "2026-12-04" in hist_dates
    assert "2026-11-26" in hist_dates

    # 2. Beta Launch target passed (10 Nov < 27 Nov) -> NOT marked completed or failed
    beta = next(m for m in ms if "beta" in m["title"].lower())
    assert beta["target_date_iso"] == "2026-11-10"
    assert beta["effective_status"] == "completion_unconfirmed"
    assert beta["actual_date_iso"] is None

    # 3. Security Audit has explicit completion proof -> completed with actual_date_iso
    audit = next(m for m in ms if "security" in m["title"].lower())
    assert audit["effective_status"] == "completed"
    assert audit["actual_date_iso"] == "2026-11-18"

    # 4. User can correct milestone status cleanly with audit log
    corr = client.post(
        f"/api/workspaces/{ws.id}/milestones/{beta['id']}/correct",
        json={"status_value": "completed", "actual_date_iso": "2026-11-12", "reason": "Confirmed via post-demo notes"},
    )
    assert corr.status_code == 200
    assert corr.json()["effective_status"] == "completed"
    assert corr.json()["actual_date_iso"] == "2026-11-12"


def test_workload_reassignment_unassigned_no_metrics_and_qa_queries(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="CampusCart P11"))
    rep = IngestionService.ingest_file(
        ws.id, "team_chat.txt", (REPO_ROOT / "data" / "team_chat.txt").read_bytes(), "text/plain"
    )
    # Add one explicit blocker statement cleanly in a second chat note
    blocker_msg = (
        "13/11/26, 10:00 AM - Aarav: Deployment is blocked by payments webhook.\n"
    ).encode("utf-8")
    IngestionService.ingest_file(ws.id, "blockers.txt", blocker_msg, "text/plain")
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)

    client = TestClient(app)

    # 1. Workload analysis: verifies owner counts, unassigned tasks, 'effort unknown', & zero productivity metrics
    wl = client.get(f"/api/workspaces/{ws.id}/workload").json()
    assert "effort unknown" in wl["methodology_note"].lower()
    assert "no productivity" in wl["methodology_note"].lower()

    assert len(wl["unassigned_tasks"]) >= 1
    assert any("search" in t["title"].lower() for t in wl["unassigned_tasks"])
    for owner_row in wl["owners_distribution"]:
        assert owner_row["effort_summary"] == "effort unknown"
        for task in owner_row["tasks"]:
            assert task["effort_label"] == "effort unknown"

    # Reassignment updates workload distribution cleanly (e.g., reassign unassigned search task to Priya)
    search_task = next(t for t in wl["unassigned_tasks"] if "search" in t["title"].lower())
    CanonicalRepository.correct_task(
        ws.id,
        search_task["id"],
        TaskCorrectionRequest(
            owner_name="Priya",
            status_value="assigned",
            reason="Reassigned for Phase 11 workload test",
            evidence_id=search_task["evidence_ids"][0],
        ),
    )
    wl_after = client.get(f"/api/workspaces/{ws.id}/workload").json()
    priya_row = next(o for o in wl_after["owners_distribution"] if o["owner_name"] == "Priya")
    assert any("search" in t["title"].lower() for t in priya_row["tasks"])

    # Restore unassigned check cleanly by verifying remaining unassigned or filtering
    wl_filtered = client.get(f"/api/workspaces/{ws.id}/workload", params={"owner": "Kabir"}).json()
    assert len(wl_filtered["owners_distribution"]) == 1
    assert wl_filtered["owners_distribution"][0]["owner_name"] == "Kabir"

    # 2. Assistant Q&A queries required in Phase 11
    q_blocks = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "what blocks deployment?"},
    ).json()
    assert q_blocks["result_status"] == "SUPPORTED"
    assert len(q_blocks["citations"]) >= 1
    assert "payments" in q_blocks["answer_text"].lower()

    q_next_ms = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "what milestone is coming next?"},
    ).json()
    assert q_next_ms["result_status"] == "SUPPORTED"
    assert len(q_next_ms["citations"]) >= 1
    assert any(k in q_next_ms["answer_text"].lower() for k in ("demo", "report", "deploy"))

    q_most_open = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "who has the most explicitly assigned open tasks?"},
    ).json()
    assert q_most_open["result_status"] == "SUPPORTED"
    assert len(q_most_open["citations"]) >= 1
    assert "kabir" in q_most_open["answer_text"].lower() or "rohan" in q_most_open["answer_text"].lower()

    # Empty workspace isolation & strict abstention
    ws2 = WorkspaceService.create_workspace(WorkspaceCreate(name="Empty Isolated WS"))
    q_unassigned_empty = client.post(
        f"/api/workspaces/{ws2.id}/ask",
        json={"question": "which work is unassigned?"},
    ).json()
    assert q_unassigned_empty["result_status"] == "NOT_FOUND"
    assert q_unassigned_empty["citations"] == []

    # Verify dependency/milestone isolation on empty workspace
    dep_empty = client.get(f"/api/workspaces/{ws2.id}/dependencies").json()
    assert dep_empty["edges"] == []
    assert dep_empty["empty_state_note"] is not None
    assert client.get(f"/api/workspaces/{ws2.id}/workload").json()["totals"]["total_tasks"] == 0
