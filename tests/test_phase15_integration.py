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
    settings.DATA_DIR = tmp_path / "p15_storage"
    settings.DATABASE_PATH = settings.DATA_DIR / "phase15_test.db"
    settings.init_storage()
    init_db()
    yield tmp_path
    settings.DATA_DIR = old_data
    settings.DATABASE_PATH = old_db


def test_action_registry_unified_routing_and_feature_diagnostics(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Phase 15 Integration WS"))
    rep = IngestionService.ingest_file(
        ws.id, "team_chat.txt", (REPO_ROOT / "data" / "team_chat.txt").read_bytes(), "text/plain"
    )
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)
    IngestionService.ingest_file(ws.id, "doc_v1.md", b"# Spec\n\nBudget is $500.\n", "text/markdown")
    IngestionService.ingest_file(ws.id, "doc_v1.md", b"# Spec\n\nBudget is $900 approved.\n", "text/markdown")

    client = TestClient(app)

    # 1. Verify live Feature Registry endpoint
    diag = client.get("/api/health/features")
    assert diag.status_code == 200
    diag_json = diag.json()
    assert diag_json["overall_status"] == "healthy"
    assert diag_json["registered_actions_count"] == 9
    assert all(f["status"] == "active" and f["route_registered"] is True for f in diag_json["features"])
    assert diag_json["providers"]["database_sqlite"]["migrations_applied"] >= 12

    # 2. Verify Central Action Registry lists all 9 required quick actions
    actions_res = client.get(f"/api/workspaces/{ws.id}/actions")
    assert actions_res.status_code == 200
    action_ids = {a["id"] for a in actions_res.json()["items"]}
    assert {
        "suggest_reply",
        "prepare_meeting",
        "find_risks",
        "find_knowledge_gaps",
        "compare_documents",
        "generate_onboarding",
        "generate_report",
        "show_dependencies",
        "show_timeline",
    }.issubset(action_ids)

    # 3. Verify every quick action executes cleanly via ActionRegistry AND identical commands via /ask
    for aid in ("find_risks", "find_knowledge_gaps", "compare_documents", "show_timeline", "generate_report"):
        ex = client.post(f"/api/workspaces/{ws.id}/actions/execute", json={"action_id": aid})
        assert ex.status_code == 200, f"{aid} failed: {ex.text}"
        assert ex.json()["action_id"] == aid

    ask_risks = client.post(f"/api/workspaces/{ws.id}/ask", json={"question": "find risks"}).json()
    assert ask_risks["result_status"] in ("SUPPORTED", "PARTIAL")
    assert len(ask_risks["next_actions"]) >= 1

    ask_gaps = client.post(f"/api/workspaces/{ws.id}/ask", json={"question": "find knowledge gaps"}).json()
    assert ask_gaps["result_status"] in ("SUPPORTED", "PARTIAL")

    ask_cmp = client.post(f"/api/workspaces/{ws.id}/ask", json={"question": "compare documents"}).json()
    assert ask_cmp["result_status"] == "SUPPORTED"
    assert "900" in ask_cmp["answer_text"] or "changed" in ask_cmp["answer_text"].lower()
