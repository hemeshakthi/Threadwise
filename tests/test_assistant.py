import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from src.backend.main import create_app
from src.backend.models.workspace import WorkspaceCreate
from src.backend.models.assistant import AnswerStatus
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.ingestion_service import IngestionService

@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c

@pytest.fixture
def project_ws():
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Assistant Test WS"))
    rep_chat = IngestionService.ingest_file(ws.id, "team_chat.txt", Path("data/team_chat.txt").read_bytes())
    rep_doc = IngestionService.ingest_file(
        ws.id,
        "deployment_notes.md",
        b"# Deployment\n\nTarget cloud provider is Render because AWS free tier can bill unexpectedly.\n",
        "text/markdown"
    )
    return ws, rep_chat, rep_doc

def test_supported_english_and_hinglish_answers(client, project_ws):
    ws, _, _ = project_ws

    # 1. Decision reversal question (English)
    res1 = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "What is the latest payment decision, and did it change?"}
    )
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["result_status"] == "SUPPORTED"
    assert "Razorpay test mode" in d1["answer_text"]
    assert "no Razorpay, UPI QR" in d1["answer_text"]
    assert len(d1["citations"]) >= 1
    assert any(c["line_start"] == 71 and c["sender"] == "Aarav" for c in d1["citations"])

    # 2. Hinglish status question
    res2 = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "Auth kisne finish kiya aur status kya hai?"}
    )
    assert res2.status_code == 200
    d2 = res2.json()
    assert d2["result_status"] == "SUPPORTED"
    assert d2["language"] == "hinglish"
    assert "auth done, merged" in d2["answer_text"].lower()
    assert any(c["sender"] == "Kabir" for c in d2["citations"])

def test_partial_unconfirmed_completion_and_stale_horizon(client, project_ws):
    ws, _, _ = project_ws

    # Asking if deployment was successfully completed -> must be PARTIAL, not SUPPORTED!
    res = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "Did Aarav successfully deploy the project?"}
    )
    assert res.status_code == 200
    data = res.json()
    assert data["result_status"] == "PARTIAL"
    assert len(data["missing_information"]) >= 1
    assert any("15 Nov" in c["exact_excerpt"] or "deployment" in c["exact_excerpt"].lower() for c in data["citations"])

def test_not_found_missing_and_unrelated_abstention(client, project_ws):
    ws, _, _ = project_ws

    # 1. Person exists (Aarav), requested attribute (home address) does not -> NOT_FOUND
    res1 = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "What is Aarav's home address?"}
    )
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["result_status"] == "NOT_FOUND"
    assert "doesn't say" in d1["answer_text"].lower()
    assert len(d1["citations"]) == 0
    # Related context separated from citations
    assert len(d1["related_context"]) <= 3

    # 2. Completely unrelated question in Hinglish -> NOT_FOUND in Hinglish
    res2 = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "Japan ki capital kya hai?"}
    )
    assert res2.status_code == 200
    d2 = res2.json()
    assert d2["result_status"] == "NOT_FOUND"
    assert d2["language"] == "hinglish"
    assert "nahi bataya gaya" in d2["answer_text"].lower()

def test_follow_up_context_and_source_scope_switch(client, project_ws):
    ws, rep_chat, rep_doc = project_ws

    # Turn 1: ask about payments
    r1 = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "Who owns payments?"}
    )
    assert r1.status_code == 200
    sid = r1.json()["session_id"]

    # Turn 2: follow-up pronoun question in same session
    r2 = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "Did they finish it?", "session_id": sid}
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert "context:" in d2["resolved_question"]
    assert any("webhook" in c["exact_excerpt"].lower() or "payment" in c["exact_excerpt"].lower() for c in d2["citations"])

    # Verify session persisted both turns
    sess = client.get(f"/api/workspaces/{ws.id}/sessions/{sid}")
    assert sess.status_code == 200
    assert len(sess.json()["turns"]) == 2

    # Source scope switch: restrict to deployment_notes.md only -> asking about Razorpay must return NOT_FOUND!
    scoped_res = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "What did we decide about Razorpay?", "source_ids": [rep_doc.source_id]}
    )
    assert scoped_res.status_code == 200
    assert scoped_res.json()["result_status"] == "NOT_FOUND"

def test_historical_as_of_date_and_feedback_persistence(client, project_ws):
    ws, _, _ = project_ws

    # As of 25 Oct 2026, Razorpay test mode (02 Nov) hasn't happened yet!
    hist = client.post(
        f"/api/workspaces/{ws.id}/ask",
        json={"question": "What did we decide about payments?", "as_of_date": "2026-10-25T23:59:59"}
    )
    assert hist.status_code == 200
    hd = hist.json()
    assert hd["result_status"] == "SUPPORTED"
    assert "UPI QR manual" in hd["answer_text"]
    assert "QR wala scrap" not in hd["answer_text"]

    # Submit feedback without altering source messages
    fb = client.post(
        f"/api/workspaces/{ws.id}/answers/{hd['answer_id']}/feedback",
        json={"feedback_type": "helpful", "reason": "Accurate historical snapshot"}
    )
    assert fb.status_code == 201
    assert fb.json()["feedback_type"] == "helpful"
