"""Health check endpoint."""

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check(settings: Settings = Depends(get_settings)) -> dict:
    """Return service health and current Phase 1 safety mode."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
        "sheets_read_only": settings.sheets_read_only,
    }
