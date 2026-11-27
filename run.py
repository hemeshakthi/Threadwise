#!/usr/bin/env python3
"""
Project Memory — Team Intelligence Platform
Command Line Interface & Application Runner

Usage:
    python run.py --chat <path_to_chat_file> [--question "..."]
    python run.py --serve [--port 8000] [--host 127.0.0.1]
    python run.py --help
"""

import sys
import argparse
import tempfile
import shutil
from pathlib import Path

# Add repository root to pythonpath
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.backend.config import settings
from src.backend.database import init_db
from src.backend.parsers.whatsapp import WhatsAppParser
from src.backend.models.workspace import WorkspaceCreate
from src.backend.models.assistant import AskRequest
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.assistant_service import AssistantOrchestrator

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

def run_chat_cli(chat_path: Path, question: str | None = None, no_interactive: bool = False):
    """
    Ingests and parses any WhatsApp export chat file, displaying parsing metrics
    and supporting grounded Q&A with evidence citations.
    """
    if not chat_path.exists():
        print(f"Error: Chat file not found: {chat_path}", file=sys.stderr)
        sys.exit(1)

    print(f"\n========================================================")
    print(f"  Project Memory — WhatsApp Chat Intelligence")
    print(f"========================================================")
    print(f"Reading chat file: {chat_path.resolve()}\n")

    parser = WhatsAppParser()
    try:
        result = parser.parse(chat_path)
    except Exception as e:
        print(f"Error parsing chat file: {e}", file=sys.stderr)
        sys.exit(1)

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

    # Initialize isolated ephemeral workspace for CLI Q&A if needed
    need_qa = bool(question) or (sys.stdin.isatty() and not no_interactive)
    if need_qa:
        tmp_dir = Path(tempfile.mkdtemp(prefix="pm_cli_"))
        try:
            settings.DATA_DIR = tmp_dir
            settings.DATABASE_PATH = tmp_dir / "cli.db"
            settings.init_storage()
            init_db()

            ws = WorkspaceService.create_workspace(WorkspaceCreate(name=f"CLI: {chat_path.name}"))
            IngestionService.ingest_file(ws.id, chat_path.name, chat_path.read_bytes(), "text/plain")
            session = AssistantOrchestrator.create_session(ws.id, title="CLI Session")

            if question:
                ans = AssistantOrchestrator.ask(ws.id, AskRequest(question=question, session_id=session.id))
                _print_answer(ans)
            else:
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
    else:
        print(f"\n[Note] Source successfully verified and ingested.")
        print(f"========================================================\n")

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
        "--no-interactive",
        action="store_true",
        help="Skip interactive prompt after ingestion"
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
        run_chat_cli(Path(args.chat), question=args.question, no_interactive=args.no_interactive)
    elif args.serve:
        run_server(args.host, args.port)
    else:
        arg_parser.print_help()

if __name__ == "__main__":
    main()
