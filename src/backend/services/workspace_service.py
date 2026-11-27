import uuid
import shutil
from datetime import datetime, timezone
from src.backend.database import get_db
from src.backend.config import settings
from src.backend.telemetry import workspace_cache
from src.backend.models.workspace import (
    WorkspaceCreate,
    WorkspaceUpdate,
    WorkspaceResponse,
    WorkspaceSettings,
    WorkspaceSettingsUpdate,
)

class WorkspaceService:
    @staticmethod
    def create_workspace(data: WorkspaceCreate) -> WorkspaceResponse:
        workspace_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        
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
            cursor.execute(
                """
                INSERT INTO workspace_settings (
                    workspace_id, default_language, external_search_enabled, schema_version, updated_at
                ) VALUES (?, 'auto', 0, '1.0', ?)
                """,
                (workspace_id, now)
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
                    COUNT(DISTINCT CASE WHEN s.current_version_id IS NULL OR m.source_version_id = s.current_version_id THEN m.id END) as message_count
                FROM workspaces w
                LEFT JOIN sources s ON s.workspace_id = w.id
                LEFT JOIN messages m ON m.source_id = s.id AND m.workspace_id = w.id
                GROUP BY w.id
                ORDER BY w.created_at DESC
                """
            )
            rows = cursor.fetchall()

        return [WorkspaceResponse(**dict(r)) for r in rows]

    @staticmethod
    def get_workspace(workspace_id: str) -> WorkspaceResponse | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT 
                    w.id, w.name, w.description, w.created_at, w.updated_at,
                    COUNT(DISTINCT s.id) as source_count,
                    COUNT(DISTINCT CASE WHEN s.current_version_id IS NULL OR m.source_version_id = s.current_version_id THEN m.id END) as message_count
                FROM workspaces w
                LEFT JOIN sources s ON s.workspace_id = w.id
                LEFT JOIN messages m ON m.source_id = s.id AND m.workspace_id = w.id
                WHERE w.id = ?
                GROUP BY w.id
                """,
                (workspace_id,)
            )
            row = cursor.fetchone()

        return WorkspaceResponse(**dict(row)) if row else None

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

        ws_dir = settings.DATA_DIR / "workspaces" / workspace_id
        if ws_dir.exists():
            shutil.rmtree(ws_dir, ignore_errors=True)
        if affected:
            workspace_cache.invalidate_workspace(workspace_id)

        return affected

    @staticmethod
    def get_settings(workspace_id: str) -> WorkspaceSettings | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM workspace_settings WHERE workspace_id = ?", (workspace_id,))
            row = cursor.fetchone()
        if not row:
            return None
        return WorkspaceSettings(
            workspace_id=row["workspace_id"],
            default_language=row["default_language"],
            external_search_enabled=bool(row["external_search_enabled"]),
            llm_provider=row["llm_provider"],
            embedding_model=row["embedding_model"],
            stale_source_threshold_days=row["stale_source_threshold_days"] if "stale_source_threshold_days" in row.keys() else None,
            schema_version=row["schema_version"],
            updated_at=row["updated_at"]
        )

    @staticmethod
    def update_settings(workspace_id: str, data: WorkspaceSettingsUpdate) -> WorkspaceSettings | None:
        existing = WorkspaceService.get_settings(workspace_id)
        if not existing:
            return None
        now = datetime.now(timezone.utc).isoformat()
        new_stale = (
            None if data.stale_source_threshold_days == 0
            else (data.stale_source_threshold_days if data.stale_source_threshold_days is not None else existing.stale_source_threshold_days)
        )
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE workspace_settings SET
                    default_language = ?,
                    external_search_enabled = ?,
                    llm_provider = ?,
                    embedding_model = ?,
                    stale_source_threshold_days = ?,
                    updated_at = ?
                WHERE workspace_id = ?
                """,
                (
                    data.default_language if data.default_language is not None else existing.default_language,
                    1 if (data.external_search_enabled if data.external_search_enabled is not None else existing.external_search_enabled) else 0,
                    data.llm_provider if data.llm_provider is not None else existing.llm_provider,
                    data.embedding_model if data.embedding_model is not None else existing.embedding_model,
                    new_stale,
                    now,
                    workspace_id
                )
            )
        workspace_cache.invalidate_workspace(workspace_id)
        return WorkspaceService.get_settings(workspace_id)
