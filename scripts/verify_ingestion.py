import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.backend.database import init_db
from src.backend.config import settings
from src.backend.models.workspace import WorkspaceCreate
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.ingestion_service import IngestionService

def main():
    settings.init_storage()
    init_db()

    ws = WorkspaceService.create_workspace(
        WorkspaceCreate(name="CampusCart Verification", description="Full multi-format ingest verification")
    )
    print(f"\nCreated Workspace: {ws.id} ({ws.name})\n")

    files_to_ingest = [
        Path("data/team_chat.txt"),
        Path("data/fixtures/sample_chat_ios.txt"),
        Path("data/fixtures/sample_requirements.md"),
        Path("data/fixtures/sample_tasks.csv"),
        Path("data/fixtures/sample_milestones.xlsx"),
        Path("data/fixtures/sample_architecture.docx"),
        Path("data/fixtures/sample_deck.pptx"),
        Path("data/fixtures/sample_notes.txt"),
    ]

    header = f"{'Filename':<27} | {'Type':<10} | {'Status':<12} | {'Messages':<9} | {'Blocks':<8} | {'Warnings':<8}"
    print(header)
    print("-" * len(header))

    for f in files_to_ingest:
        content = f.read_bytes()
        report = IngestionService.ingest_file(ws.id, f.name, content)
        print(f"{report.filename:<27} | {report.file_type:<10} | {report.status:<12} | {report.total_messages:<9} | {report.total_blocks:<8} | {len(report.warnings):<8}")

    sources = IngestionService.list_sources(ws.id)
    print(f"\n[+] Total Sources Ingested: {len(sources)}")
    print(f"[+] Total Messages Across Workspace: {sum(s.record_count for s in sources if s.file_type == 'whatsapp')}")
    print(f"[+] Total Blocks Across Workspace: {sum(s.record_count for s in sources if s.file_type != 'whatsapp')}\n")

if __name__ == "__main__":
    main()
