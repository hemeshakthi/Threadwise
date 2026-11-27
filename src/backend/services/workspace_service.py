import uuid
import shutil
from datetime import datetime, timezone
from pathlib import Path
from src.backend.database import get_db
from src.backend.config import settings
from src.backend.models.workspace import WorkspaceCreate, WorkspaceUpdate, WorkspaceResponse

class WorkspaceService:
    @staticmethod
    def create_workspace(data: WorkspaceCreate) -> WorkspaceResponse:
        workspace_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        
        # Ensure workspace storage folder exists
        ws_dir = settings.DATA_DIR / "workspaces" / workspace_id
        ws_dir.mkdir(parents=True, exist_ok=True)
        (ws_dir / "sources").mkdir(parents=True, exist_ok=True)

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO workspaces (id, name, description, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (workspace_id, data.name, data.description, now, now)
            )

        return WorkspaceResponse(
            id=workspace_id,
            name=data.name,
            description=data.description,
            created_at=now,
            updated_at=now,
            source_count=0,
            message_count=0
        )

    @staticmethod
    def list_workspaces() -> list[WorkspaceResponse]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT 
                    w.id, w.name, w.description, w.created_at, w.updated_at,
                    COUNT(DISTINCT s.id) as source_count,
                    COUNT(DISTINCT m.id) as message_count
                FROM workspaces w
                LEFT JOIN sources s ON s.workspace_id = w.id
                LEFT JOIN messages m ON m.workspace_id = w.id
                GROUP BY w.id
                ORDER BY w.created_at DESC
                """
            )
            rows = cursor.fetchall()

        return [
            WorkspaceResponse(
                id=r["id"],
                name=r["name"],
                description=r["description"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
                source_count=r["source_count"],
                message_count=r["message_count"]
            )
            for r in rows
        ]

    @staticmethod
    def get_workspace(workspace_id: str) -> WorkspaceResponse | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT 
                    w.id, w.name, w.description, w.created_at, w.updated_at,
                    COUNT(DISTINCT s.id) as source_count,
                    COUNT(DISTINCT m.id) as message_count
                FROM workspaces w
                LEFT JOIN sources s ON s.workspace_id = w.id
                LEFT JOIN messages m ON m.workspace_id = w.id
                WHERE w.id = ?
                GROUP BY w.id
                """,
                (workspace_id,)
            )
            row = cursor.fetchone()

        if not row:
            return None

        return WorkspaceResponse(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            source_count=row["source_count"],
            message_count=row["message_count"]
        )

    @staticmethod
    def update_workspace(workspace_id: str, data: WorkspaceUpdate) -> WorkspaceResponse | None:
        existing = WorkspaceService.get_workspace(workspace_id)
        if not existing:
            return None

        new_name = data.name if data.name is not None else existing.name
        new_desc = data.description if data.description is not None else existing.description
        now = datetime.now(timezone.utc).isoformat()

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE workspaces
                SET name = ?, description = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_name, new_desc, now, workspace_id)
            )

        return WorkspaceService.get_workspace(workspace_id)

    @staticmethod
    def delete_workspace(workspace_id: str) -> bool:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))
            affected = cursor.rowcount > 0

        # Clean up disk files
        ws_dir = settings.DATA_DIR / "workspaces" / workspace_id
        if ws_dir.exists():
            shutil.rmtree(ws_dir, ignore_errors=True)

        return affected
