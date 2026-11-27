from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from src.backend.config import settings
from src.backend.database import init_db, get_db
from src.backend.main import app
from src.backend.models.assistant import AskRequest
from src.backend.models.workspace import WorkspaceCreate
from src.backend.parsers.multilingual import detect_message_language, normalize_multilingual_text
from src.backend.parsers.whatsapp import WhatsAppParser
from src.backend.services.assistant_service import AssistantOrchestrator
from src.backend.services.extraction_service import ExtractionService
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.temporal_service import TemporalService
from src.backend.services.workspace_service import WorkspaceService

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def phase9_env(tmp_path):
    old_data = settings.DATA_DIR
    old_db = settings.DATABASE_PATH
    settings.DATA_DIR = tmp_path / "p9_storage"
    settings.DATABASE_PATH = settings.DATA_DIR / "p9.db"
    settings.init_storage()
    init_db()
    yield tmp_path
    settings.DATA_DIR = old_data
    settings.DATABASE_PATH = old_db


def test_time_travel_date_boundaries_and_before_after_comparison(phase9_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Time Travel WS"))
    rep = IngestionService.ingest_file(
        ws.id, "team_chat.txt", (REPO_ROOT / "data" / "team_chat.txt").read_bytes(), "text/plain"
    )
    ExtractionService.run_incremental(ws.id, source_id=rep.source_id)

    # 1. State strictly as of 2026-10-25 (before 02 Nov Razorpay reversal and before Kabir took auth completion)
    s_oct25 = TemporalService.reconstruct_state_as_of(ws.id, "2026-10-25")
    pay_oct25 = [d for d in s_oct25["decisions"] if d["topic"] == "payment_method" and "no Razorpay" in d["decision_text"]]
    assert len(pay_oct25) == 1
    assert pay_oct25[0]["status"] == "confirmed"  # NOT yet superseded on 2026-10-25!

    # 2. Exact boundary 2026-11-02T20:49:00 includes Aarav's 8:49 PM Razorpay reversal
    s_nov02 = TemporalService.reconstruct_state_as_of(ws.id, "2026-11-02T20:49:00")
    pay_final = [d for d in s_nov02["decisions"] if "Razorpay test mode final" in d["decision_text"]]
    assert len(pay_final) == 1
    assert pay_final[0]["status"] == "confirmed"

    # 3. Before / After Date Comparison (2026-10-15 -> 2026-11-12) captures changed owner (Rohan -> Kabir) & changed decisions
    diff = TemporalService.compare_dates(ws.id, "2026-10-15", "2026-11-12")
    auth_changes = [tc for tc in diff["tasks_changed"] if "auth" in tc["title"].lower()]
    assert len(auth_changes) == 1
    assert auth_changes[0]["before"]["owner_name"] == "Rohan"
    assert auth_changes[0]["after"]["owner_name"] == "Kabir"
    assert auth_changes[0]["after"]["status"] == "completed"

    diff_rev = TemporalService.compare_dates(ws.id, "2026-10-25", "2026-11-12")
    assert any("UPI QR manual" in dc["before_text"] and dc["after_status"] == "superseded" for dc in diff_rev["decisions_changed"])
    assert len(diff["chronological_events"]) >= 5


def test_timezone_dst_ambiguity_and_reactions_absent(phase9_env):
    # Mix timezone-aware IST, EST/DST offset, and timezone-omitted ambiguous DD/MM vs MM/DD timestamps
    chat_path = phase9_env / "tz_dst_chat.txt"
    chat_path.write_text(
        "\n".join([
            "2026-11-01, 01:30 -04:00 - Sam: Pre-DST rollback deploy check.",
            "2026-11-01, 01:30 -05:00 - Sam: Post-DST repeat hour check.",
            "05/06/26, 9:00 PM - Nia: Agreed 🙏 emoji in normal message is NOT a reaction event.",
        ]),
        encoding="utf-8",
    )
    parsed = WhatsAppParser().parse(chat_path)
    assert len(parsed.messages) == 3
    assert parsed.messages[0].parsed_timestamp == "2026-11-01T01:30:00-04:00"
    assert parsed.messages[1].parsed_timestamp == "2026-11-01T01:30:00-05:00"
    assert parsed.messages[0].metadata["timezone_known"] is True
    assert parsed.messages[2].metadata["timezone_known"] is False
    assert parsed.messages[2].metadata["is_ambiguous_date"] is True
    assert parsed.messages[2].raw_timestamp == "05/06/26, 9:00 PM"

    # Ingest and verify reactions_present is False even though emoji appeared in chat text!
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="No Reactions WS"))
    IngestionService.ingest_file(ws.id, "tz_dst_chat.txt", chat_path.read_bytes(), "text/plain")
    rx = TemporalService.get_reactions_summary(ws.id)
    assert rx["reactions_present"] is False
    assert rx["message"] == "Reactions are not present in this export"


def test_explicit_reactions_explicit_replies_and_audited_thread_corrections(phase9_env):
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Replies & Threads WS"))
    client = TestClient(app)

    chat = "\n".join([
        "2026-05-01, 10:00 - Alice: Let's pick DuckDB for local OLAP queries.",
        "2026-05-01, 10:02 - Bob: Lunch break at 1 PM anyone?",
        '2026-05-01, 10:05 - Carol: [Reply to Alice: "pick DuckDB for local OLAP"] Approved, fast embedded engine.',
        '2026-05-01, 10:06 - Bob reacted 👍 to "pick DuckDB for local OLAP"',
        "2026-05-01, 11:00 - Alice: Payments gateway needs webhook signature verification.",
        "2026-05-01, 11:15 - Carol: Agreed, payments webhook verification is priority.",
    ]).encode("utf-8")

    r_up = client.post(f"/api/workspaces/{ws.id}/sources/upload", files={"file": ("replies.txt", chat, "text/plain")})
    assert r_up.status_code == 200

    # 1. Explicit reaction extracted cleanly
    rx = client.get(f"/api/workspaces/{ws.id}/temporal/reactions").json()
    assert rx["reactions_present"] is True
    assert len(rx["items"]) == 1
    assert rx["items"][0]["reacting_user"] == "Bob"
    assert rx["items"][0]["emoji"] == "👍"

    # 2. Thread reconstruction separates explicit_reply from inferred_topic_cluster
    th_res = client.get(f"/api/workspaces/{ws.id}/threads").json()
    threads = th_res["items"]
    explicit_threads = [t for t in threads if t["relationship_type"] == "explicit_reply"]
    inferred_threads = [t for t in threads if t["relationship_type"] == "inferred_topic_cluster"]

    assert len(explicit_threads) == 1
    assert len(explicit_threads[0]["messages"]) == 2  # Alice root + Carol explicit reply; Bob's adjacent lunch message NOT wrongly included!
    assert all("Lunch break" not in m["content"] for m in explicit_threads[0]["messages"])

    assert len(inferred_threads) >= 1
    assert "not an explicit whatsapp reply chain" in inferred_threads[0]["evidence_reason"].lower()

    # 3. Audited user correction on thread (confirm / ignore / unlink)
    inf_id = inferred_threads[0]["id"]
    first_msg_id = inferred_threads[0]["messages"][0]["message_id"]
    r_unlink = client.post(
        f"/api/workspaces/{ws.id}/threads/{inf_id}/correct",
        json={"action": "unlink_message", "message_id": first_msg_id, "reason": "Off-topic"},
    )
    assert r_unlink.status_code == 200
    assert all(m["message_id"] != first_msg_id for m in r_unlink.json()["messages"])

    r_ign = client.post(
        f"/api/workspaces/{ws.id}/threads/{inf_id}/correct",
        json={"action": "ignore", "reason": "Not a true discussion"},
    )
    assert r_ign.status_code == 200
    assert r_ign.json()["user_status"] == "ignored"

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT action FROM audit_events WHERE workspace_id = ? AND target_id = ?", (ws.id, inf_id))
        actions = [r["action"] for r in cur.fetchall()]
    assert "THREAD_UNLINK_MESSAGE" in actions
    assert "THREAD_IGNORE" in actions


def test_multilingual_hinglish_crosslingual_negation_and_translation(phase9_env):
    # Unit checks for language detection & normalization (preserving negation + entities)
    assert detect_message_language("auth merge nahi hua abhi") == "hinglish"
    assert detect_message_language("PostgreSQL 16 schema is ready") == "en"
    norm_neg = normalize_multilingual_text("tests khatm nahi hue")
    assert "khatam" in norm_neg
    assert "nahi" in norm_neg

    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Multilingual Cross WS"))
    client = TestClient(app)

    mixed_chat = "\n".join([
        "2026-06-01, 10:00 - Rohan: CockroachDB integration confirmed final.",
        "2026-06-01, 10:05 - Meera: webhook abhi baaki hai, live nahi hua.",
        "2026-06-01, 10:10 - Kabir: demo 27 Nov ko nahi hai, 26 Nov pakka.",
    ]).encode("utf-8")
    IngestionService.ingest_file(ws.id, "mixed_chat.txt", mixed_chat, "text/plain")

    # 1. Hinglish question over English message
    r_hl_on_en = AssistantOrchestrator.ask(
        ws.id, AskRequest(question="CockroachDB ka faisla pakka hua kya?")
    )
    assert r_hl_on_en.result_status.value == "SUPPORTED"
    assert "CockroachDB" in r_hl_on_en.answer_text

    # 2. English question over Hinglish message with negation
    r_en_on_hl = AssistantOrchestrator.ask(
        ws.id, AskRequest(question="Is webhook live or still pending?")
    )
    assert r_en_on_hl.result_status.value in ("SUPPORTED", "PARTIAL")
    assert "webhook" in r_en_on_hl.answer_text.lower()

    # 3. Short Hinglish question with spelling variant ("khatam"/"baaki")
    r_short = AssistantOrchestrator.ask(
        ws.id, AskRequest(question="webhook khatam ya bacha?")
    )
    assert r_short.result_status.value in ("SUPPORTED", "PARTIAL")
    assert "webhook" in r_short.answer_text.lower()

    # 4. Translation endpoint preserves original text untouched alongside translated output
    tr = client.post(
        f"/api/workspaces/{ws.id}/translate",
        json={"text": "webhook abhi baaki hai, live nahi hua.", "target_lang": "en"},
    )
    assert tr.status_code == 200
    tr_data = tr.json()
    assert tr_data["original_text"] == "webhook abhi baaki hai, live nahi hua."
    assert tr_data["preserved_original"] is True
    assert tr_data["detected_language"] in ("hinglish", "mixed")
    assert "webhook" in tr_data["translated_text"].lower()
