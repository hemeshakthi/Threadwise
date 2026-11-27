#!/usr/bin/env python3
"""
Project Memory — Team Intelligence Platform
Command Line Interface & Application Runner

Usage:
    python run.py --chat <path_to_chat_file> [--question "..."] [--state] [--json]
    python run.py --serve [--port 8000] [--host 127.0.0.1]
    python run.py --help
"""

import sys
import json
import argparse
import tempfile
import shutil
from pathlib import Path

# Add repository root to pythonpath regardless of current working directory
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.backend.config import settings
from src.backend.database import init_db
from src.backend.parsers.whatsapp import WhatsAppParser
from src.backend.models.workspace import WorkspaceCreate
from src.backend.models.assistant import AskRequest
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.assistant_service import AssistantOrchestrator
from src.backend.services.extraction_service import ExtractionService
from src.backend.repositories.canonical_repo import CanonicalRepository

def _print_state_of_project(workspace_id: str):
    tasks = CanonicalRepository.list_tasks(workspace_id)
    decisions = CanonicalRepository.list_decisions(workspace_id)
    unresolved = ExtractionService.get_unresolved_items(workspace_id)

    print("\n--- STATE OF THE PROJECT ---")
    active_decs = [d for d in decisions if d.current_status == "confirmed"]
    superseded_decs = [d for d in decisions if d.current_status == "superseded"]

    print(f"\n[Current Confirmed Decisions ({len(active_decs)})]")
    for d in active_decs:
        print(f"  * [{d.topic}] {d.current_decision_text} (as of {d.occurred_at[:10]})")

    if superseded_decs:
        print(f"\n[Superseded / Reversed Decisions ({len(superseded_decs)})]")
        for d in superseded_decs:
            print(f"  ~ [{d.topic}] {d.current_decision_text} -> SUPERSEDED")

    print(f"\n[Tasks & Ownership ({len(tasks)})]")
    for t in tasks:
        owner = t.current_owner_name or "UNASSIGNED"
        due = f" | due: {t.commitment_date}" if t.commitment_date else ""
        print(f"  - {t.title:<24} | Owner: {owner:<10} | Status: {t.current_status}{due}")

    unassigned = unresolved["unassigned_tasks"]
    unconfirmed = unresolved["unconfirmed_completions"]
    print(f"\n[Open / Unassigned / Unconfirmed]")
    print(f"  Unassigned tasks ({len(unassigned)}): {', '.join(t.title for t in unassigned) or 'None'}")
    print(f"  Unconfirmed completions ({len(unconfirmed)}): {', '.join(t.title for t in unconfirmed) or 'None'}")
    print("----------------------------")

def _print_answer(ans):
    print(f"\n[{ans.result_status.value}] (Language: {ans.language}, Confidence: {ans.confidence})")
    print("-" * 60)
    print(ans.answer_text)
    if ans.citations:
        print("\nEvidence:")
        for c in ans.citations:
            loc = f"Lines {c.line_start}-{c.line_end}" if c.line_start != c.line_end else f"Line {c.line_start}"
            print(f"  - [{c.raw_timestamp} | {c.sender or 'System'} | {loc}] {c.exact_excerpt}")
    if ans.related_context:
        print("\nRelated Context (Separate from answer):")
        for rc in ans.related_context:
            print(f"  - [{rc.raw_timestamp} | {rc.sender or 'System'} | Line {rc.line_start}] {rc.exact_excerpt}")
    print("-" * 60)

def run_chat_cli(
    chat_path: Path,
    question: str | None = None,
    show_state: bool = False,
    json_output: bool = False,
    no_interactive: bool = False,
):
    """
    Ingests any WhatsApp export chat file from any working directory,
    displays State of the Project, and answers questions with grounded citations.
    """
    resolved_path = chat_path.expanduser().resolve()
    if not resolved_path.exists():
        print(f"Error: Chat file not found at '{resolved_path}'. Check the file path and try again.", file=sys.stderr)
        sys.exit(1)
    if not resolved_path.is_file():
        print(f"Error: '{resolved_path}' is a directory, not a chat file.", file=sys.stderr)
        sys.exit(1)
    if resolved_path.suffix.lower() not in {".txt", ".zip"}:
        print(f"Error: Unsupported file extension '{resolved_path.suffix}'. Expected a WhatsApp .txt or .zip export.", file=sys.stderr)
        sys.exit(1)
    if resolved_path.stat().st_size == 0:
        print(f"Error: Chat file '{resolved_path}' is empty (0 bytes).", file=sys.stderr)
        sys.exit(1)

    parser = WhatsAppParser()
    try:
        result = parser.parse(resolved_path)
    except Exception as e:
        print(f"Error parsing chat file '{resolved_path}': {e}", file=sys.stderr)
        sys.exit(1)

    if len(result.messages) == 0:
        print(f"Error: No valid WhatsApp messages found in '{resolved_path}'. Verify it is a WhatsApp text export.", file=sys.stderr)
        sys.exit(1)

    if not json_output:
        print(f"\n========================================================")
        print(f"  Project Memory — WhatsApp Chat Intelligence")
        print(f"========================================================")
        print(f"Reading chat file: {resolved_path}\n")
        print(f"[+] Total Lines Ingested: {result.total_lines}")
        print(f"[+] Total Messages Parsed: {len(result.messages)}")
        print(f"[+] Active Participants ({len(result.participants)}): {', '.join(result.participants)}")
        print(f"[+] Timeline: {result.date_range_start or 'N/A'} to {result.date_range_end or 'N/A'}")
        print(f"[+] Media Placeholders Detected: {sum(1 for m in result.messages if m.is_media)}")
        print(f"[+] Deleted Messages Detected: {sum(1 for m in result.messages if m.is_deleted)}")
        print(f"[+] Edited Messages Detected: {sum(1 for m in result.messages if m.is_edited)}")
        print(f"[+] Multiline Messages: {sum(1 for m in result.messages if m.line_start != m.line_end)}")
        if result.warnings:
            print(f"\n[!] Warnings ({len(result.warnings)}):")
            for w in result.warnings[:5]:
                print(f"    - {w}")
        else:
            print(f"[+] Ingestion Status: Clean (0 warnings)")

    tmp_dir = Path(tempfile.mkdtemp(prefix="pm_cli_"))
    try:
        settings.DATA_DIR = tmp_dir
        settings.DATABASE_PATH = tmp_dir / "cli.db"
        settings.init_storage()
        init_db()

        ws = WorkspaceService.create_workspace(WorkspaceCreate(name=f"CLI: {resolved_path.name}"))
        rep = IngestionService.ingest_file(ws.id, resolved_path.name, resolved_path.read_bytes(), "text/plain")
        ExtractionService.run_incremental(ws.id, source_id=rep.source_id)

        if show_state or (not question and not json_output):
            if json_output:
                tasks = [t.model_dump() for t in CanonicalRepository.list_tasks(ws.id)]
                decisions = [d.model_dump() for d in CanonicalRepository.list_decisions(ws.id)]
                unresolved = ExtractionService.get_unresolved_items(ws.id)
                print(json.dumps({
                    "chat_file": str(resolved_path),
                    "participants": result.participants,
                    "total_messages": len(result.messages),
                    "decisions": decisions,
                    "tasks": tasks,
                    "unresolved": {
                        "unassigned_tasks": [t.model_dump() for t in unresolved["unassigned_tasks"]],
                        "unconfirmed_completions": [t.model_dump() for t in unresolved["unconfirmed_completions"]],
                    }
                }, indent=2, ensure_ascii=False))
                if not question:
                    return
            else:
                _print_state_of_project(ws.id)

        session = AssistantOrchestrator.create_session(ws.id, title="CLI Session")

        if question:
            ans = AssistantOrchestrator.ask(ws.id, AskRequest(question=question, session_id=session.id))
            if json_output:
                print(json.dumps(ans.model_dump(), indent=2, ensure_ascii=False))
            else:
                _print_answer(ans)
        elif sys.stdin.isatty() and not no_interactive and not json_output:
            print("\nInteractive Q&A ready. Ask in English or Hinglish (type 'exit' to quit).")
            while True:
                try:
                    user_q = input("\nAsk > ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if not user_q or user_q.lower() in {"exit", "quit", "q"}:
                    break
                ans = AssistantOrchestrator.ask(ws.id, AskRequest(question=user_q, session_id=session.id))
                _print_answer(ans)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

def run_diagnostics_cli(json_output: bool = False):
    """Prints live database, model/parser provider, index, cache, and failed-job diagnostics."""
    settings.init_storage()
    init_db()
    from src.backend.services.action_registry import FeatureRegistry
    diag = FeatureRegistry.get_diagnostics(None)
    if json_output:
        print(json.dumps(diag, indent=2, ensure_ascii=False))
        return
    print(f"\n=== Project Memory Diagnostics ({diag['overall_status'].upper()}) ===")
    print(f"Deployment Mode: {diag['security']['deployment_mode']} | Auth Configured: {diag['security']['auth_token_configured']}")
    print(f"Database: {diag['providers']['database_sqlite']}")
    print(f"Index Status: {diag['index_status']}")
    print(f"Cache: {diag['cache']} | Telemetry Counters: {diag['telemetry']['counters']}")
    print(f"Providers:")
    for k, v in diag["providers"].items():
        print(f"  - {k}: {v}")
    print(f"Latest Failed Jobs ({len(diag['latest_failed_jobs'])}):")
    for fj in diag["latest_failed_jobs"]:
        print(f"  - [{fj['job_type']}] {fj['job_id']} | {fj['error_code']} | {fj['error_message']}")


def run_server(host: str, port: int):
    """Launches the FastAPI backend server."""
    import uvicorn
    settings.init_storage()
    init_db()
    print(f"\n[+] Starting {settings.APP_NAME} server on http://{host}:{port}")
    uvicorn.run("src.backend.main:app", host=host, port=port, reload=False)

def main():
    arg_parser = argparse.ArgumentParser(
        description="Project Memory — Team Intelligence Platform Runner"
    )
    arg_parser.add_argument(
        "--chat",
        type=str,
        help="Path to WhatsApp chat export (.txt) file to ingest and inspect"
    )
    arg_parser.add_argument(
        "--question", "-q",
        type=str,
        help="Ask a single question against the ingested chat and print grounded answer"
    )
    arg_parser.add_argument(
        "--state",
        action="store_true",
        help="Print structured State of the Project report"
    )
    arg_parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON (preserving evidence arrays)"
    )
    arg_parser.add_argument(
        "--no-interactive",
        action="store_true",
        help="Skip interactive prompt after ingestion"
    )
    arg_parser.add_argument(
        "--diagnostics",
        action="store_true",
        help="Inspect database health, installed models/parsers, index counts, cache stats, and recent job failures"
    )
    arg_parser.add_argument(
        "--serve",
        action="store_true",
        help="Run the FastAPI application server"
    )
    arg_parser.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Host address to bind the server (default: 127.0.0.1)"
    )
    arg_parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to bind the server (default: 8000)"
    )

    args = arg_parser.parse_args()

    if args.chat:
        run_chat_cli(
            Path(args.chat),
            question=args.question,
            show_state=args.state,
            json_output=args.json,
            no_interactive=args.no_interactive,
        )
    elif args.diagnostics:
        run_diagnostics_cli(json_output=args.json)
    elif args.serve:
        run_server(args.host, args.port)
    else:
        arg_parser.print_help()

if __name__ == "__main__":
    main()
