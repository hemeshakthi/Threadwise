#!/usr/bin/env python3
"""
Project Memory — Team Intelligence Platform
Command Line Interface & Application Runner

Usage:
    python run.py --chat <path_to_chat_file>
    python run.py --serve [--port 8000] [--host 127.0.0.1]
    python run.py --help
"""

import sys
import argparse
from pathlib import Path

# Add repository root to pythonpath
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.backend.config import settings
from src.backend.database import init_db
from src.backend.parsers.whatsapp import WhatsAppParser

def run_chat_cli(chat_path: Path):
    """
    Ingests and parses any WhatsApp export chat file, displaying parsing metrics.
    """
    if not chat_path.exists():
        print(f"Error: Chat file not found: {chat_path}", file=sys.stderr)
        sys.exit(1)

    print(f"\n========================================================")
    print(f"  Project Memory — WhatsApp Chat Ingestion")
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
    
    media_count = sum(1 for m in result.messages if m.is_media)
    deleted_count = sum(1 for m in result.messages if m.is_deleted)
    edited_count = sum(1 for m in result.messages if m.is_edited)
    multiline_count = sum(1 for m in result.messages if m.line_start != m.line_end)

    print(f"[+] Media Placeholders Detected: {media_count}")
    print(f"[+] Deleted Messages Detected: {deleted_count}")
    print(f"[+] Edited Messages Detected: {edited_count}")
    print(f"[+] Multiline Messages: {multiline_count}")
    
    if result.warnings:
        print(f"\n[!] Warnings ({len(result.warnings)}):")
        for w in result.warnings[:5]:
            print(f"    - {w}")
    else:
        print(f"[+] Ingestion Status: Clean (0 warnings)")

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
        run_chat_cli(Path(args.chat))
    elif args.serve:
        run_server(args.host, args.port)
    else:
        arg_parser.print_help()

if __name__ == "__main__":
    main()
