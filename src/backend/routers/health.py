from fastapi import APIRouter, HTTPException, Request
from src.backend.database import get_db
from src.backend.config import settings
from src.backend.services.action_registry import FeatureRegistry
from src.backend.telemetry import telemetry, workspace_cache

router = APIRouter(prefix="/api/health", tags=["Health"])


@router.get("/live")
def liveness_probe():
    """Fast process liveness check."""
    return {"status": "alive", "app_name": settings.APP_NAME}


@router.get("/ready")
def readiness_probe():
    """Strict dependency readiness check verifying SQLite connectivity, migrations, and writable storage."""
    try:
        with get_db() as conn:
            conn.execute("SELECT 1;")
            migrations_applied = conn.execute("SELECT COUNT(*) FROM schema_migrations;").fetchone()[0]
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database not ready: {exc}")

    if migrations_applied < 14:
        raise HTTPException(status_code=503, detail=f"Pending DB migrations ({migrations_applied}/14 applied).")

    if not settings.DATA_DIR.exists():
        raise HTTPException(status_code=503, detail="Storage directory unavailable.")

    return {
        "status": "ready",
        "database": "healthy",
        "migrations_applied": migrations_applied,
        "storage": "accessible",
        "deployment_mode": "token_protected" if settings.APP_AUTH_TOKEN else "local_single_user",
    }


@router.get("/features")
def get_feature_registry(request: Request):
    """Diagnostics endpoint exposing live feature readiness, provider state, index stats, and telemetry."""
    return FeatureRegistry.get_diagnostics(request)


@router.get("")
def health_check():
    """Health check endpoint verifying database connectivity and storage status."""
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1;")
            cursor.fetchone()
        db_status = "healthy"
    except Exception as e:
        db_status = f"unhealthy: {e}"

    storage_status = "accessible" if settings.DATA_DIR.exists() else "missing"

    return {
        "status": "ok" if db_status == "healthy" else "degraded",
        "app_name": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "deployment_mode": "token_protected" if settings.APP_AUTH_TOKEN else "local_single_user",
        "workspace_isolation_note": "Workspaces scope data logically per workspace ID; configure APP_AUTH_TOKEN when exposed beyond localhost.",
        "database": db_status,
        "storage": storage_status,
        "max_upload_size_mb": settings.MAX_UPLOAD_SIZE_MB,
        "supported_extensions": settings.SUPPORTED_EXTENSIONS,
        "cache": workspace_cache.stats(),
        "telemetry": telemetry.snapshot(),
    }
