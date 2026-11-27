from fastapi import APIRouter, HTTPException, Query, status
from src.backend.models.evidence import (
    EvidenceReferenceCreate,
    EvidenceReferenceResponse,
    ResolvedCitation,
)
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}/evidence", tags=["Evidence"])

def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws

@router.post("", response_model=EvidenceReferenceResponse, status_code=status.HTTP_201_CREATED)
def create_evidence_reference(workspace_id: str, payload: EvidenceReferenceCreate):
    _require_workspace(workspace_id)
    try:
        return EvidenceRepository.create_evidence(workspace_id, payload)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

@router.get("")
def list_evidence_references(
    workspace_id: str,
    source_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0)
):
    _require_workspace(workspace_id)
    total, items = EvidenceRepository.list_evidence(workspace_id, source_id, limit, offset)
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": items
    }

@router.get("/{evidence_id}", response_model=ResolvedCitation)
def resolve_evidence_citation(workspace_id: str, evidence_id: str):
    _require_workspace(workspace_id)
    citation = EvidenceRepository.resolve_citation(workspace_id, evidence_id)
    if not citation:
        raise HTTPException(status_code=404, detail="Evidence reference not found in this workspace")
    return citation
