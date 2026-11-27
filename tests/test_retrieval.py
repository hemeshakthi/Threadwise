import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from src.backend.main import create_app
from src.backend.database import get_db
from src.backend.models.workspace import WorkspaceCreate
from src.backend.models.retrieval import QueryIntent, TemporalMode
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.ingestion_service import IngestionService
from src.backend.retrieval.router import RoutedRetriever
from src.backend.retrieval.dense import DenseRetriever

@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c

@pytest.fixture
def sample_ws():
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Retrieval Sample WS"))
    rep = IngestionService.ingest_file(ws.id, "team_chat.txt", Path("data/team_chat.txt").read_bytes())
    md_rep = IngestionService.ingest_file(
        ws.id, "notes.md", b"# Hosting\n\nRender hosting selected for live demo link.\n", "text/markdown"
    )
    return ws, rep, md_rep

def test_exact_phrase_retrieval_skips_dense_and_rerank(sample_ws):
    ws, rep, _ = sample_ws
    res = RoutedRetriever.retrieve(ws.id, 'Where did we say "QR wala scrap"?')

    assert res.parsed_query.intent == QueryIntent.LEXICAL_EXACT
    assert "lexical_fts5" in res.route_plan
    assert "selective_rerank" not in res.route_plan
    assert len(res.candidates) >= 1
    assert res.candidates[0].line_start == 71
    assert res.candidates[0].sender == "Aarav"
    assert res.candidates[0].evidence_id is not None

def test_hinglish_variation_and_paraphrase_retrieval(sample_ws):
    ws, _, _ = sample_ws
    # Hinglish spelling variation "khatm" instead of "khatam", "baaki" instead of "bacha"
    res = RoutedRetriever.retrieve(ws.id, "Payments ka kaam khatm hua kya ya kuch baaki hai?")

    assert res.parsed_query.language in ["hinglish", "mixed"]
    assert len(res.candidates) >= 1
    top_excerpts = " ".join(c.excerpt.lower() for c in res.candidates[:5])
    assert "webhook" in top_excerpts or "razorpay" in top_excerpts

    # Paraphrase: "login and signup" -> auth
    res_auth = RoutedRetriever.retrieve(ws.id, "Did someone finish login and signup?")
    assert len(res_auth.candidates) >= 1
    assert any("auth" in c.excerpt.lower() for c in res_auth.candidates[:5])

def test_negation_preservation_in_query_parser(sample_ws):
    ws, _, _ = sample_ws
    res = RoutedRetriever.retrieve(ws.id, "Why did we say 27 nahi and not localhost?")

    assert res.parsed_query.has_negation is True
    assert "nahi" in res.parsed_query.normalized_query
    assert "not" in res.parsed_query.normalized_query
    assert len(res.candidates) >= 1
    assert any("26 Nov" in c.excerpt or "localhost" in c.excerpt for c in res.candidates[:5])

def test_date_range_and_timeline_filter(sample_ws):
    ws, _, _ = sample_ws
    res = RoutedRetriever.retrieve(ws.id, "What happened between 20 October and 2 November?")

    assert res.parsed_query.intent == QueryIntent.TIMELINE
    assert res.parsed_query.temporal_mode == TemporalMode.RANGE
    assert res.parsed_query.date_range is not None
    assert len(res.candidates) >= 1
    for c in res.candidates:
        if c.occurred_at:
            assert "2026-10-20" <= c.occurred_at <= "2026-11-02T23:59:59"

def test_sender_filter_and_source_filter(sample_ws):
    ws, rep, md_rep = sample_ws

    # Sender filter: only Priya's messages
    res_priya = RoutedRetriever.retrieve(ws.id, "What did Priya say about dashboard?", sender_filter="Priya")
    assert len(res_priya.candidates) >= 1
    assert all(c.sender == "Priya" for c in res_priya.candidates)

    # Source filter: only markdown doc
    res_md = RoutedRetriever.retrieve(ws.id, "Render hosting live demo", source_ids=[md_rep.source_id])
    assert len(res_md.candidates) >= 1
    assert all(c.source_id == md_rep.source_id for c in res_md.candidates)
    assert res_md.candidates[0].target_type == "document_block"

def test_old_versus_latest_messages_decision_history(sample_ws):
    ws, _, _ = sample_ws
    res = RoutedRetriever.retrieve(ws.id, "What did we decide about Razorpay payments, and did it change?")

    assert res.parsed_query.intent == QueryIntent.DECISION_HISTORY
    assert "selective_rerank" in res.route_plan
    lines = [c.line_start for c in res.candidates if c.line_start is not None]
    # Both the 02 Nov reversal (line 71 or 67) and earlier Razorpay discussion should be surfaceable
    assert any(ln in [67, 71] for ln in lines)

def test_duplicate_passage_deduplication_and_thread_grouping():
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Dedup WS"))
    dup_chat = (
        "05/11/26, 10:00 AM - Sam: Deployment on Render is pending.\n"
        "05/11/26, 10:02 AM - Sam: Deployment on Render is pending.\n"
        "05/11/26, 10:05 AM - Alex: Working on Render config now.\n"
        "07/11/26, 4:00 PM - Sam: Render deployment completed!\n"
    ).encode("utf-8")
    IngestionService.ingest_file(ws.id, "dup_chat.txt", dup_chat)

    res = RoutedRetriever.retrieve(ws.id, "Render deployment")
    excerpts = [c.excerpt for c in res.candidates]
    # Exact duplicate by same sender deduplicated to 1
    assert excerpts.count("Deployment on Render is pending.") == 1
    # Messages grouped into discussion threads without discarding distinct updates
    groups = {c.discussion_group_id for c in res.candidates if c.discussion_group_id}
    assert len(groups) >= 1

def test_query_with_no_supporting_source(sample_ws):
    ws, _, _ = sample_ws
    res = RoutedRetriever.retrieve(ws.id, "What is the capital of Japan and quantum entanglement?")

    # Neither lexical nor semantic matches should pass meaningful threshold
    assert len(res.candidates) == 0

def test_unseen_hinglish_chat_fixture():
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Unseen AgroPulse WS"))
    IngestionService.ingest_file(
        ws.id, "unseen_hinglish_chat.txt", Path("data/fixtures/unseen_hinglish_chat.txt").read_bytes()
    )

    # Dynamic participant matching (Sneha, Vikram, Tara, Arjun) — zero hardcoded names
    res1 = RoutedRetriever.retrieve(ws.id, "What did Vikram finish?")
    assert "Vikram" in res1.parsed_query.senders
    assert any("Mosquitto" in c.excerpt or "MQTT" in c.excerpt for c in res1.candidates)

    res2 = RoutedRetriever.retrieve(ws.id, "Twilio drop karke kya decide hua?")
    assert len(res2.candidates) >= 1
    assert any("Telegram" in c.excerpt for c in res2.candidates)

    res3 = RoutedRetriever.retrieve(ws.id, "Kaunsa module kisi ke paas nahi hai?")
    assert len(res3.candidates) >= 1
    assert any("calibration" in c.excerpt.lower() for c in res3.candidates)

def test_graph_route_returns_not_yet_available_internally(sample_ws):
    ws, _, _ = sample_ws
    res = RoutedRetriever.retrieve(ws.id, "What depends on deployment?")

    assert res.parsed_query.intent == QueryIntent.GRAPH_RELATION
    assert res.service_status == "not_yet_available"
    assert res.route_plan == ["graph_traversal"]
    assert any("not yet available" in w for w in res.warnings)

def test_incremental_embeddings_and_debug_api(sample_ws, client):
    ws, _, _ = sample_ws
    # First sync embeds active messages + document blocks
    sync1 = client.post(f"/api/workspaces/{ws.id}/retrieval/embeddings/sync")
    assert sync1.status_code == 200
    assert sync1.json()["newly_embedded_count"] > 0

    # Second sync is incremental -> 0 new embeddings
    sync2 = client.post(f"/api/workspaces/{ws.id}/retrieval/embeddings/sync")
    assert sync2.status_code == 200
    assert sync2.json()["newly_embedded_count"] == 0

    # Debug endpoint returns route, evidence IDs, scores, and timing
    dbg = client.post(
        f"/api/workspaces/{ws.id}/retrieval/debug",
        json={"question": "Who owns payments webhook?"}
    )
    assert dbg.status_code == 200
    body = dbg.json()
    assert len(body["candidates"]) >= 1
    assert body["candidates"][0]["evidence_id"] is not None
    assert body["timing"]["total_ms"] >= 0

    # Telemetry logged without private message content
    tel = client.get(f"/api/workspaces/{ws.id}/retrieval/telemetry")
    assert tel.status_code == 200
    assert len(tel.json()["logs"]) >= 1
