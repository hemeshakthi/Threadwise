import csv
import io
from pathlib import Path
import pypdf
import pytest
from fastapi.testclient import TestClient

from src.backend.config import settings
from src.backend.database import get_db, init_db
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
    settings.DATA_DIR = tmp_path / "p14_storage"
    settings.DATABASE_PATH = settings.DATA_DIR / "phase14_test.db"
    settings.init_storage()
    init_db()
    yield tmp_path
    settings.DATA_DIR = old_data
    settings.DATABASE_PATH = old_db


def test_all_nine_report_types_exports_pdf_csv_and_jobs(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="CampusCart Reports WS"))
    rep = IngestionService.ingest_file(
        ws.id, "team_chat.txt", (REPO_ROOT / "data" / "team_chat.txt").read_bytes(), "text/plain"
    )
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)
    IngestionService.ingest_file(
        ws.id,
        "notes.md",
        b"# Meeting Notes\n\nAction item: Deployment blocked by payments webhook verification.\nDjango and PostgreSQL confirmed.\n",
        "text/markdown",
    )

    client = TestClient(app)

    expected_types = [
        "daily_weekly_pulse",
        "date_range_summary",
        "meeting_recap",
        "project_handover",
        "decision_history",
        "task_ownership",
        "milestone_dependency",
        "technical_architecture",
        "onboarding_brief",
    ]
    created_ids: dict[str, str] = {}
    for rt in expected_types:
        r = client.post(
            f"/api/workspaces/{ws.id}/reports/generate",
            json={"report_type": rt, "role": "Payments Engineer", "period_days": 60},
        )
        assert r.status_code == 200, f"{rt} failed: {r.text}"
        body = r.json()
        assert body["workspace_id"] == ws.id
        assert body["report_type"] == rt
        assert body["status"] == "completed"
        assert body["generator_version"]
        assert body["generated_at"]
        created_ids[rt] = body["id"]
        if "job" in body:
            assert body["job"]["status"] == "completed"
            assert body["job"]["progress_pct"] == 100
            assert body["job"]["completed_steps"] == body["job"]["total_steps"]

    # Check epistemic separation on project_handover: suggestions explicitly labeled NOT source facts
    handover = client.get(f"/api/workspaces/{ws.id}/reports/{created_ids['project_handover']}").json()
    sec_keys = {s["key"] for s in handover["sections"]}
    assert {"confirmed_facts", "unresolved_items", "conflicts", "recommendations"}.issubset(sec_keys)
    rec_sec = next(s for s in handover["sections"] if s["key"] == "recommendations")
    assert all("suggestion" in it["label"].lower() for it in rec_sec["items"])

    # Verify Markdown, PDF, and CSV backend exports & real download routes
    md_dl = client.get(f"/api/workspaces/{ws.id}/reports/{handover['id']}/export", params={"format": "md"})
    assert md_dl.status_code == 200
    assert "text/markdown" in md_dl.headers["content-type"]
    assert "Project Handover Briefing" in md_dl.text

    pdf_meta = client.post(f"/api/workspaces/{ws.id}/reports/{handover['id']}/export", params={"format": "pdf"})
    assert pdf_meta.status_code == 200
    meta_json = pdf_meta.json()
    assert meta_json["file_size"] > 200
    assert Path(meta_json["file_path"]).exists()

    pdf_dl = client.get(meta_json["download_url"])
    assert pdf_dl.status_code == 200
    assert pdf_dl.headers["content-type"] == "application/pdf"
    reader = pypdf.PdfReader(io.BytesIO(pdf_dl.content))
    extracted_pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Project Handover Briefing" in extracted_pdf_text
    assert "Confirmed Facts" in extracted_pdf_text

    csv_dl = client.get(f"/api/workspaces/{ws.id}/reports/{created_ids['task_ownership']}/export", params={"format": "csv"})
    assert csv_dl.status_code == 200
    assert "text/csv" in csv_dl.headers["content-type"]
    rows = list(csv.reader(io.StringIO(csv_dl.text)))
    assert len(rows) >= 2
    assert rows[0][0] == "Table" and "Task" in rows[0]


def test_empty_period_stale_detection_delete_preservation_and_isolation(isolated_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Reports Lifecycle WS"))
    chat = b"05/11/26, 9:00 AM - Alex: Working on billing module.\n05/11/26, 9:05 AM - Alex: Final PostgreSQL.\n"
    IngestionService.ingest_file(ws.id, "chat.txt", chat, "text/plain")
    client = TestClient(app)

    # 1. Empty period / missing evidence check
    empty_rep = client.post(
        f"/api/workspaces/{ws.id}/reports/generate",
        json={"report_type": "date_range_summary", "start_date": "2025-01-01", "end_date": "2025-01-10"},
    ).json()
    assert empty_rep["missing_evidence_note"] is not None
    assert "empty period or insufficient source evidence" in empty_rep["missing_evidence_note"].lower()

    # 2. Stale report detection when new source arrives AFTER generation -> Regenerate clears staleness
    handover = client.post(
        f"/api/workspaces/{ws.id}/reports/generate",
        json={"report_type": "project_handover"},
    ).json()
    assert handover["is_stale"] is False

    IngestionService.ingest_file(
        ws.id,
        "later_update.txt",
        b"10/11/26, 4:00 PM - Priya: Billing module blocked by KYC review.\n",
        "text/plain",
    )
    stale_check = client.get(f"/api/workspaces/{ws.id}/reports/{handover['id']}").json()
    assert stale_check["is_stale"] is True
    assert "stale" in stale_check["stale_warning"].lower()

    regen = client.post(f"/api/workspaces/{ws.id}/reports/{handover['id']}/regenerate").json()
    assert regen["version"] == 2
    assert regen["is_stale"] is False

    # 3. Cross-workspace permission isolation (Workspace B cannot read, export, or delete Workspace A report)
    ws_other = WorkspaceService.create_workspace(WorkspaceCreate(name="Other Workspace"))
    assert client.get(f"/api/workspaces/{ws_other.id}/reports/{handover['id']}").status_code == 404
    assert client.get(f"/api/workspaces/{ws_other.id}/reports/{handover['id']}/export").status_code == 404
    assert client.delete(f"/api/workspaces/{ws_other.id}/reports/{handover['id']}").status_code == 404

    # 4. Delete report + exports ONLY -> project sources & messages remain 100% intact!
    exp_meta = client.post(f"/api/workspaces/{ws.id}/reports/{regen['id']}/export", params={"format": "pdf"}).json()
    assert Path(exp_meta["file_path"]).exists()
    with get_db() as conn:
        src_before = conn.execute("SELECT COUNT(*) FROM sources WHERE workspace_id = ?", (ws.id,)).fetchone()[0]
        msg_before = conn.execute("SELECT COUNT(*) FROM messages WHERE workspace_id = ?", (ws.id,)).fetchone()[0]

    del_res = client.delete(f"/api/workspaces/{ws.id}/reports/{regen['id']}")
    assert del_res.status_code == 204
    assert not Path(exp_meta["file_path"]).exists()

    with get_db() as conn:
        src_after = conn.execute("SELECT COUNT(*) FROM sources WHERE workspace_id = ?", (ws.id,)).fetchone()[0]
        msg_after = conn.execute("SELECT COUNT(*) FROM messages WHERE workspace_id = ?", (ws.id,)).fetchone()[0]
    assert src_after == src_before == 2
    assert msg_after == msg_before
