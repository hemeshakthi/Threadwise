from fastapi import APIRouter, HTTPException
from src.backend.database import get_db
from src.backend.config import settings

router = APIRouter(prefix="/api/health", tags=["Health"])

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
        "database": db_status,
        "storage": storage_status,
        "max_upload_size_mb": settings.MAX_UPLOAD_SIZE_MB,
        "supported_extensions": settings.SUPPORTED_EXTENSIONS
    }
