import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from src.backend.main import create_app
from src.backend.models.workspace import WorkspaceCreate
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.extraction_service import ExtractionService
from src.backend.repositories.canonical_repo import CanonicalRepository

@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c

def test_sample_chat_extraction_and_apis(client):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Extraction Sample WS"))
    with open("data/team_chat.txt", "rb") as f:
        up = client.post(f"/api/workspaces/{ws.id}/sources/upload", files={"file": ("team_chat.txt", f, "text/plain")})
    assert up.status_code == 200

    # Tasks endpoint
    tasks_res = client.get(f"/api/workspaces/{ws.id}/tasks")
    assert tasks_res.status_code == 200
    tasks = tasks_res.json()
    by_norm = {t["normalized_title"]: t for t in tasks}

    # Reassignment & Completion
    assert by_norm["auth"]["current_owner_name"] == "Kabir"
    assert by_norm["auth"]["current_status"] == "completed"
    # Verify full ownership history on Auth (Rohan -> Kabir -> completed)
    auth_hist = client.get(f"/api/workspaces/{ws.id}/tasks/{by_norm['auth']['id']}/history").json()
    assert len(auth_hist["history"]) >= 3
    assert auth_hist["history"][0]["event"]["owner_name"] == "Rohan"
    assert auth_hist["history"][-1]["event"]["owner_name"] == "Kabir"
    assert auth_hist["history"][-1]["citation"]["line_start"] == 90

    # Partial vs Unconfirmed vs Unassigned
    assert by_norm["payments"]["current_owner_name"] == "Kabir"
    assert by_norm["payments"]["current_status"] == "in_progress"
    assert by_norm["tests"]["current_owner_name"] == "Rohan"
    assert by_norm["tests"]["current_status"] == "completion_unconfirmed"
    assert by_norm["search"]["current_owner_name"] is None
    assert by_norm["search"]["current_status"] == "unassigned"

    # Decisions & Supersession History
    decs_res = client.get(f"/api/workspaces/{ws.id}/decisions")
    assert decs_res.status_code == 200
    decs = decs_res.json()
    active_pay = [d for d in decs if d["normalized_topic"] == "payment_method" and d["current_status"] == "confirmed"]
    sup_pay = [d for d in decs if d["normalized_topic"] == "payment_method" and d["current_status"] == "superseded"]
    assert len(active_pay) == 1
    assert "Razorpay test mode final" in active_pay[0]["current_decision_text"]
    assert len(sup_pay) >= 1

    # Owners & Unresolved endpoints
    owners_res = client.get(f"/api/workspaces/{ws.id}/owners")
    assert owners_res.status_code == 200
    owner_names = {o["owner_name"] for o in owners_res.json()}
    assert {"Aarav", "Kabir", "Meera", "Priya", "Rohan", "Unassigned"}.issubset(owner_names)

    unres_res = client.get(f"/api/workspaces/{ws.id}/unresolved")
    assert unres_res.status_code == 200
    unres = unres_res.json()
    assert any(t["normalized_title"] == "search" for t in unres["unassigned_tasks"])
    assert any(t["normalized_title"] == "tests" for t in unres["unconfirmed_completions"])

    # Incremental re-run extracts 0 new items
    ex_res = client.post(f"/api/workspaces/{ws.id}/extract", json={"reconcile": False})
    assert ex_res.status_code == 200
    assert ex_res.json()["items_extracted"] == 0

def test_synthetic_unseen_chat_conflict_modality_and_correction(client):
    synthetic_chat = (
        "10/04/26, 9:00 AM - Elena: Team split: Marcus - API gateway, Kenji - billing service, Sofia - CI pipeline\n"
        "11/04/26, 10:00 AM - Sofia: someone should do load testing\n"
        "12/04/26, 11:00 AM - Marcus: API gateway done, merged to main.\n"
        "12/04/26, 2:00 PM - Elena: Wait, I also finished API gateway? API gateway completed.\n"
        "13/04/26, 4:00 PM - Kenji: billing service 40% done, Stripe key pending.\n"
        "14/04/26, 5:00 PM - Elena: CI pipeline drop. Use GitHub Actions instead. final\n"
        "15/04/26, 6:00 PM - Sofia: CI pipeline done.\n"
    ).encode("utf-8")

    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Unseen Synthetic WS"))
    up = client.post(
        f"/api/workspaces/{ws.id}/sources/upload",
        files={"file": ("synthetic.txt", synthetic_chat, "text/plain")}
    )
    assert up.status_code == 200

    tasks = client.get(f"/api/workspaces/{ws.id}/tasks").json()
    by_norm = {t["normalized_title"]: t for t in tasks}

    # Proposed task ("someone should do load testing") must remain proposed & unowned
    assert "load testing" in by_norm
    assert by_norm["load testing"]["current_status"] == "proposed"
    assert by_norm["load testing"]["current_owner_name"] is None

    # Conflicting completion claim (Marcus and Elena both claimed API gateway completed)
    assert by_norm["api gateway"]["has_conflict"] is True
    assert by_norm["api gateway"]["current_status"] == "conflicting"

    # Partial completion with pending item
    assert by_norm["billing service"]["current_owner_name"] == "Kenji"
    assert by_norm["billing service"]["current_status"] == "in_progress"

    # User correction resolves conflict, writes AuditEvent, and blocks silent overwrite on reconcile
    api_task_id = by_norm["api gateway"]["id"]
    ev_id = by_norm["api gateway"]["evidence_ids"][0]
    corr = client.post(
        f"/api/workspaces/{ws.id}/tasks/{api_task_id}/correct",
        json={
            "owner_name": "Marcus",
            "status_value": "completed",
            "reason": "Verified Marcus merged API gateway PR",
            "evidence_id": ev_id,
            "actor": "tech_lead"
        }
    )
    assert corr.status_code == 200
    assert corr.json()["is_user_confirmed"] is True
    assert corr.json()["current_owner_name"] == "Marcus"

    audits = client.get(f"/api/workspaces/{ws.id}/audit-events").json()
    assert len(audits) == 1
    assert audits[0]["action"] == "USER_CORRECTED"

    # Reconcile extraction must NOT overwrite the user-confirmed projection
    rec = client.post(f"/api/workspaces/{ws.id}/extract", json={"reconcile": True})
    assert rec.status_code == 200
    after_tasks = {t["id"]: t for t in client.get(f"/api/workspaces/{ws.id}/tasks").json()}
    assert after_tasks[api_task_id]["current_owner_name"] == "Marcus"
    assert after_tasks[api_task_id]["is_user_confirmed"] is True
