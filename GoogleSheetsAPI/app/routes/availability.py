"""Doctor availability endpoints."""

from fastapi import APIRouter, Depends, Query

from app.core.security import verify_agent_api_key
from app.dependencies import get_availability_service
from app.models.availability import AvailabilityResponse
from app.services.availability_service import AvailabilityService

router = APIRouter(
    prefix="/slots",
    tags=["Availability"],
    dependencies=[Depends(verify_agent_api_key)],
)


@router.get("", response_model=AvailabilityResponse)
def get_available_slots(
    date: str = Query(..., description="Target date in YYYY-MM-DD format"),
    doctor: str | None = Query(default=None, description="Optional doctor name filter"),
    service: AvailabilityService = Depends(get_availability_service),
) -> AvailabilityResponse:
    """Retrieve available and unavailable 30-minute slots for a date (and optional doctor)."""
    return service.get_slots(date=date, doctor=doctor)
