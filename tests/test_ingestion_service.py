import pytest
from pathlib import Path
from src.backend.models.workspace import WorkspaceCreate
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.ingestion_service import IngestionService

def test_ingest_whatsapp_chat():
    # 1. Create workspace
    ws = WorkspaceService.create_workspace(WorkspaceCreate(name="Test Project", description="Testing ingestion"))
    assert ws.id is not None

    # 2. Ingest chat file
    chat_file = Path("data/team_chat.txt")
    chat_bytes = chat_file.read_bytes()

    report = IngestionService.ingest_file(
        workspace_id=ws.id,
        filename="team_chat.txt",
        file_bytes=chat_bytes,
        mime_type="text/plain"
    )

    assert report.source_id is not None
    assert report.status == "completed"
    assert report.total_messages == 102
    assert report.is_duplicate is False
    assert len(report.participants) == 5

    # 3. Test Idempotency: re-ingesting the identical file in the same workspace
    dup_report = IngestionService.ingest_file(
        workspace_id=ws.id,
        filename="team_chat.txt",
        file_bytes=chat_bytes,
        mime_type="text/plain"
    )

    assert dup_report.is_duplicate is True
    assert dup_report.source_id == report.source_id
    assert dup_report.total_messages == 102

    # 4. Verify workspace message count updated
    updated_ws = WorkspaceService.get_workspace(ws.id)
    assert updated_ws.source_count == 1
    assert updated_ws.message_count == 102

    # 5. Verify source listing
    sources = IngestionService.list_sources(ws.id)
    assert len(sources) == 1
    assert sources[0].filename == "team_chat.txt"
    assert sources[0].record_count == 102

    # 6. Test source deletion
    deleted = IngestionService.delete_source(ws.id, report.source_id)
    assert deleted is True
    assert len(IngestionService.list_sources(ws.id)) == 0
