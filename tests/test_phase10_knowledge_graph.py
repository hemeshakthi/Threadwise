from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from src.backend.config import settings
from src.backend.database import init_db, get_db
from src.backend.main import app
from src.backend.models.assistant import AskRequest
from src.backend.models.workspace import WorkspaceCreate
from src.backend.services.assistant_service import AssistantOrchestrator
from src.backend.services.extraction_service import ExtractionService
from src.backend.services.graph_service import GraphService
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.workspace_service import WorkspaceService

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def phase10_env(tmp_path):
    old_data = settings.DATA_DIR
    old_db = settings.DATABASE_PATH
    settings.DATA_DIR = tmp_path / "p10_storage"
    settings.DATABASE_PATH = settings.DATA_DIR / "p10.db"
    settings.init_storage()
    init_db()
    yield tmp_path
    settings.DATA_DIR = old_data
    settings.DATABASE_PATH = old_db


def test_relationship_evidence_and_proposed_vs_confirmed_architecture(phase10_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Graph Sample WS"))
    rep_chat = IngestionService.ingest_file(
        ws.id, "team_chat.txt", (REPO_ROOT / "data" / "team_chat.txt").read_bytes(), "text/plain"
    )
    ExtractionService.run_incremental(ws.id, source_id=rep_chat.source_id)

    arch_md = (
        "# Architecture Specification\n\n"
        "The payments module and checkout service depend on the database schema (PostgreSQL).\n"
        "The OrderWebhook endpoint implements the API contract v1 documented here.\n"
        "We considered Redis Streams (proposed), while Django REST API + React frontend are confirmed.\n"
    ).encode("utf-8")
    IngestionService.ingest_file(ws.id, "architecture.md", arch_md, "text/markdown")

    ov = GraphService.extract_workspace_graph(ws.id, force=True)
    entities = ov["entities"]
    relations = ov["relations"]

    # Diverse entity types extracted with provenance
    ent_types = {e["entity_type"] for e in entities}
    assert {"Person", "Team", "Task", "Decision", "Document", "ProjectModule", "Technology", "API"}.issubset(ent_types)

    # Every relation has valid evidence_id & source_id
    assert len(relations) >= 10
    assert all(r["evidence_id"] and r["source_id"] for r in relations)
    predicates = {r["predicate"] for r in relations}
    assert {"assigned_to", "decided_by", "affects", "supersedes", "uses_technology", "documented_by"}.issubset(predicates)

    # Technology epistemic status: Firebase superseded/proposed vs PostgreSQL/Django/React/Render confirmed, Redis proposed
    by_name = {e["canonical_name"]: e for e in entities if e["entity_type"] == "Technology"}
    assert "PostgreSQL" in by_name
    assert by_name["PostgreSQL"]["status_label"] in ("confirmed", "implemented")
    assert "Redis" in by_name
    assert by_name["Redis"]["status_label"] == "proposed"


def test_cautious_person_resolution_audited_merge_and_split(phase10_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Alias Collision WS"))
    client = TestClient(app)

    chat = "\n".join([
        "2026-07-01, 10:00 - Ananya: I will handle frontend React UI.",
        "2026-07-01, 10:05 - Ananya S.: I'll own the PostgreSQL database migration.",
        "2026-07-01, 10:10 - Alex K.: Setting up Docker pipeline.",
    ]).encode("utf-8")
    rep = IngestionService.ingest_file(ws.id, "team.txt", chat, "text/plain")
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)

    g = client.get(f"/api/workspaces/{ws.id}/graph").json()
    people = [e for e in g["entities"] if e["entity_type"] == "Person"]
    names = {p["canonical_name"] for p in people}
    # Must NOT auto-merge "Ananya" and "Ananya S."
    assert {"Ananya", "Ananya S.", "Alex K."}.issubset(names)
    assert len(g["merge_candidates"]) >= 1

    ananya_1 = next(p["id"] for p in people if p["canonical_name"] == "Ananya")
    ananya_2 = next(p["id"] for p in people if p["canonical_name"] == "Ananya S.")

    # Explicit user-reviewed merge -> audited
    r_merge = client.post(
        f"/api/workspaces/{ws.id}/graph/entities/merge",
        json={"keep_entity_id": ananya_1, "merge_entity_id": ananya_2, "reason": "Same team member confirmed"},
    )
    assert r_merge.status_code == 200
    assert "Ananya S." in r_merge.json()["aliases"]

    # Explicit split/restore -> audited
    r_split = client.post(
        f"/api/workspaces/{ws.id}/graph/entities/{ananya_2}/split",
        json={"reason": "Two distinct people"},
    )
    assert r_split.status_code == 200

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT action FROM audit_events WHERE workspace_id = ?", (ws.id,))
        audit_actions = {r["action"] for r in cur.fetchall()}
    assert {"ENTITY_MERGED", "ENTITY_SPLIT"}.issubset(audit_actions)


def test_cycle_safe_bounded_traversal_and_workspace_isolation(phase10_env):
    ws_a = WorkspaceService.create_workspace(WorkspaceCreate(name="Cycle WS A"))
    ws_b = WorkspaceService.create_workspace(WorkspaceCreate(name="Isolated WS B"))

    chat_a = "\n".join([
        "2026-08-01, 09:00 - Sam: Auth service depends on User service.",
        "2026-08-01, 09:05 - Sam: User service depends on Session service.",
        "2026-08-01, 09:10 - Sam: Session service depends on Auth service.",
    ]).encode("utf-8")
    rep_a = IngestionService.ingest_file(ws_a.id, "cycle.txt", chat_a, "text/plain")
    g_a = GraphService.extract_workspace_graph(ws_a.id, force=True)

    # Ensure explicit cycle edges in DB between the 3 services
    svcs = [e for e in g_a["entities"] if e["entity_type"] == "Service"]
    assert len(svcs) >= 3
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM evidence_references WHERE workspace_id = ? LIMIT 1", (ws_a.id,))
        ev_id = cur.fetchone()["id"]
        now = "2026-08-01T09:15:00"
        GraphService._upsert_relation(cur, ws_a.id, svcs[0]["id"], "depends_on", svcs[1]["id"], ev_id, rep_a.source_id, now, now)
        GraphService._upsert_relation(cur, ws_a.id, svcs[1]["id"], "depends_on", svcs[2]["id"], ev_id, rep_a.source_id, now, now)
        GraphService._upsert_relation(cur, ws_a.id, svcs[2]["id"], "blocks", svcs[0]["id"], ev_id, rep_a.source_id, now, now)

    # Traversal terminates cleanly without infinite loop
    tr = GraphService.traverse_entity(ws_a.id, svcs[0]["id"], max_depth=4)
    assert tr["max_depth_applied"] == 4
    assert len(tr["edges"]) >= 3
    assert all(e["citation"] is not None for e in tr["edges"])

    # Workspace B cannot traverse or merge Workspace A entities
    client = TestClient(app)
    r_iso = client.get(f"/api/workspaces/{ws_b.id}/graph/entities/{svcs[0]['id']}/traverse")
    assert r_iso.status_code == 404
    r_iso_merge = client.post(
        f"/api/workspaces/{ws_b.id}/graph/entities/merge",
        json={"keep_entity_id": svcs[0]["id"], "merge_entity_id": svcs[1]["id"]},
    )
    assert r_iso_merge.status_code == 400


def test_graph_backed_assistant_questions_and_abstention(phase10_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Graph QA WS"))
    rep = IngestionService.ingest_file(
        ws.id, "team_chat.txt", (REPO_ROOT / "data" / "team_chat.txt").read_bytes(), "text/plain"
    )
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)

    arch_doc = (
        "# API Contract & Schema\n\n"
        "The payments module depends on the database schema for order settlement.\n"
        "This specification documents the Order Webhook API contract.\n"
    ).encode("utf-8")
    IngestionService.ingest_file(ws.id, "api_contract.md", arch_doc, "text/markdown")
    GraphService.extract_workspace_graph(ws.id, force=True)

    # 1. Decisions affecting payments
    q1 = AssistantOrchestrator.ask(ws.id, AskRequest(question="Which decisions affected payments?"))
    assert q1.result_status.value in ("SUPPORTED", "PARTIAL")
    assert len(q1.citations) >= 1
    assert any("razorpay" in c.exact_excerpt.lower() or "payment" in c.exact_excerpt.lower() for c in q1.citations)

    # 2. Who worked on authentication
    q2 = AssistantOrchestrator.ask(ws.id, AskRequest(question="Who worked on authentication?"))
    assert q2.result_status.value in ("SUPPORTED", "PARTIAL")
    assert any("auth" in c.exact_excerpt.lower() for c in q2.citations)

    # 3. Modules depending on database schema
    q3 = AssistantOrchestrator.ask(ws.id, AskRequest(question="Which modules depend on the database schema?"))
    assert q3.result_status.value in ("SUPPORTED", "PARTIAL")
    assert any("schema" in c.exact_excerpt.lower() for c in q3.citations)

    # 4. Which documents mention API contract
    q4 = AssistantOrchestrator.ask(ws.id, AskRequest(question="Which documents mention the API contract?"))
    assert q4.result_status.value in ("SUPPORTED", "PARTIAL")
    assert any(c.source_filename == "api_contract.md" for c in q4.citations)

    # 5. Unsupported architecture technology abstains cleanly
    q_absent = AssistantOrchestrator.ask(ws.id, AskRequest(question="Which service uses Snowflake warehouse?"))
    assert q_absent.result_status.value == "NOT_FOUND"
    assert len(q_absent.citations) == 0
