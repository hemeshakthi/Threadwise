from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from src.backend.database import get_db
from src.backend.services.graph_service import GraphService
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}/graph", tags=["Knowledge Graph & Architecture"])


def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


class MergeEntitiesPayload(BaseModel):
    keep_entity_id: str
    merge_entity_id: str
    reason: str = ""
    actor: str = "user"


class SplitEntityPayload(BaseModel):
    reason: str = ""
    actor: str = "user"


@router.get("")
def get_workspace_graph(
    workspace_id: str,
    entity_type: str | None = Query(None),
    validation_state: str | None = Query(None),
    status_label: str | None = Query(None),
    search: str | None = Query(None),
):
    _require_workspace(workspace_id)
    if not GraphService.has_graph_data(workspace_id):
        GraphService.extract_workspace_graph(workspace_id, force=False)
    return GraphService.get_architecture_overview(
        workspace_id=workspace_id,
        entity_type=entity_type,
        validation_state=validation_state,
        status_label=status_label,
        search=search,
    )


@router.post("/extract")
def extract_workspace_graph(workspace_id: str, force: bool = Query(True)):
    _require_workspace(workspace_id)
    return GraphService.extract_workspace_graph(workspace_id, force=force)


@router.get("/entities/{entity_id}/traverse")
def traverse_entity(
    workspace_id: str,
    entity_id: str,
    max_depth: int = Query(2, ge=1, le=4),
    limit: int = Query(60, ge=1, le=200),
):
    _require_workspace(workspace_id)
    try:
        return GraphService.traverse_entity(workspace_id, entity_id, max_depth=max_depth, limit=limit)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.get("/merged")
def list_merged_entities(workspace_id: str):
    _require_workspace(workspace_id)
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT e.id, e.canonical_name, e.entity_type, e.merged_into_entity_id,
                   p.canonical_name AS parent_name
            FROM entities e
            JOIN entities p ON p.id = e.merged_into_entity_id
            WHERE e.workspace_id = ? AND e.merged_into_entity_id IS NOT NULL
            """,
            (workspace_id,),
        )
        return {"items": [dict(r) for r in cur.fetchall()]}


@router.post("/entities/merge")
def merge_entities(workspace_id: str, payload: MergeEntitiesPayload):
    _require_workspace(workspace_id)
    try:
        return GraphService.merge_entities(
            workspace_id=workspace_id,
            keep_entity_id=payload.keep_entity_id,
            merge_entity_id=payload.merge_entity_id,
            reason=payload.reason,
            actor=payload.actor,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/entities/{entity_id}/split")
def split_entity(workspace_id: str, entity_id: str, payload: SplitEntityPayload):
    _require_workspace(workspace_id)
    try:
        return GraphService.split_entity(
            workspace_id=workspace_id,
            merged_entity_id=entity_id,
            reason=payload.reason,
            actor=payload.actor,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
