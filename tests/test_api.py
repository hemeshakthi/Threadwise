import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from src.backend.main import create_app

@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c

def test_health_endpoint(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["database"] == "healthy"

def test_workspaces_crud(client):
    # Create
    res = client.post("/api/workspaces", json={"name": "CampusCart", "description": "College Project"})
    assert res.status_code == 201
    ws_data = res.json()
    ws_id = ws_data["id"]
    assert ws_data["name"] == "CampusCart"

    # List
    res = client.get("/api/workspaces")
    assert res.status_code == 200
    workspaces = res.json()
    assert any(w["id"] == ws_id for w in workspaces)

    # Get by ID
    res = client.get(f"/api/workspaces/{ws_id}")
    assert res.status_code == 200
    assert res.json()["name"] == "CampusCart"

    # Upload source
    chat_path = Path("data/team_chat.txt")
    with open(chat_path, "rb") as f:
        upload_res = client.post(
            f"/api/workspaces/{ws_id}/sources/upload",
            files={"file": ("team_chat.txt", f, "text/plain")}
        )
    assert upload_res.status_code == 200
    report = upload_res.json()
    assert report["status"] == "completed"
    assert report["total_messages"] == 102
    assert "Aarav" in report["participants"]

    # List sources
    sources_res = client.get(f"/api/workspaces/{ws_id}/sources")
    assert sources_res.status_code == 200
    sources = sources_res.json()
    assert len(sources) == 1
    assert sources[0]["record_count"] == 102

    # Get source messages
    source_id = report["source_id"]
    msgs_res = client.get(f"/api/workspaces/{ws_id}/sources/{source_id}/messages?limit=10")
    assert msgs_res.status_code == 200
    msgs_data = msgs_res.json()
    assert msgs_data["total"] == 102
    assert len(msgs_data["messages"]) == 10
    assert msgs_data["messages"][0]["line_start"] == 1

    # Delete workspace
    del_res = client.delete(f"/api/workspaces/{ws_id}")
    assert del_res.status_code == 204

    # Verify deleted
    get_res = client.get(f"/api/workspaces/{ws_id}")
    assert get_res.status_code == 404
