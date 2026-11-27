from fastapi import APIRouter, HTTPException
from src.backend.database import get_db
from src.backend.models.retrieval import RetrievalDebugRequest, RetrievalDebugResponse
from src.backend.retrieval.router import RoutedRetriever
from src.backend.retrieval.dense import DenseRetriever, get_embedder
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}/retrieval", tags=["Retrieval Debug"])

def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws

@router.post("/debug", response_model=RetrievalDebugResponse)
def debug_retrieve(workspace_id: str, payload: RetrievalDebugRequest):
    _require_workspace(workspace_id)
    return RoutedRetriever.retrieve(
        workspace_id=workspace_id,
        question=payload.question,
        source_ids=payload.source_ids,
        source_type=payload.source_type,
        sender_filter=payload.sender_filter,
        start_date=payload.start_date,
        end_date=payload.end_date,
        top_k=payload.top_k,
        enable_dense=payload.enable_dense,
        enable_rerank=payload.enable_rerank,
    )

@router.post("/embeddings/sync")
def sync_embeddings(workspace_id: str):
    _require_workspace(workspace_id)
    embedder = get_embedder()
    added = DenseRetriever.sync_workspace_embeddings(workspace_id, embedder=embedder)
    return {
        "workspace_id": workspace_id,
        "model_name": embedder.model_name,
        "model_version": embedder.model_version,
        "newly_embedded_count": added
    }

@router.get("/telemetry")
def get_retrieval_telemetry(workspace_id: str):
    _require_workspace(workspace_id)
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT route_selected, parse_ms, structured_ms, lexical_ms, dense_ms,
                   fusion_ms, rerank_ms, total_ms, candidate_count, recorded_at
            FROM retrieval_logs
            WHERE workspace_id = ?
            ORDER BY recorded_at DESC
            LIMIT 50
            """,
            (workspace_id,)
        )
        rows = cursor.fetchall()
    return {"workspace_id": workspace_id, "logs": [dict(r) for r in rows]}
