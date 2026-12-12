"""Appointment booking, retrieval, rescheduling, and cancellation endpoints."""

from fastapi import APIRouter, Depends, Query, status

from app.core.security import verify_agent_api_key
from app.dependencies import get_appointment_service
from app.models.appointment import BookingCreate, BookingResponse, BookingUpdate
from app.services.appointment_service import AppointmentService

router = APIRouter(
    prefix="/bookings",
    tags=["Appointments"],
    dependencies=[Depends(verify_agent_api_key)],
)


@router.get("", response_model=list[BookingResponse])
def list_bookings(
    patient: str | None = Query(default=None, description="Filter by patient ID or name"),
    phone: str | None = Query(default=None, description="Filter by patient phone number"),
    doctor: str | None = Query(default=None, description="Filter by doctor name"),
    booking_status: str | None = Query(default=None, alias="status", description="Filter by status"),
    date: str | None = Query(default=None, description="Filter by date (YYYY-MM-DD)"),
    service: AppointmentService = Depends(get_appointment_service),
) -> list[BookingResponse]:
    """List appointments from 'Appointments' worksheet."""
    return service.list_bookings(
        patient=patient,
        phone=phone,
        doctor=doctor,
        status=booking_status,
        date=date,
    )


@router.get("/{appointment_id}", response_model=BookingResponse)
def get_booking(
    appointment_id: str,
    service: AppointmentService = Depends(get_appointment_service),
) -> BookingResponse:
    """Retrieve a single appointment by Appointment_ID."""
    return service.get_booking(appointment_id)


@router.post("", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: BookingCreate,
    service: AppointmentService = Depends(get_appointment_service),
) -> BookingResponse:
    """Book a new appointment after explicit patient confirmation and live availability check."""
    return service.create_booking(payload)


@router.patch("/{appointment_id}", response_model=BookingResponse)
def update_booking(
    appointment_id: str,
    payload: BookingUpdate,
    service: AppointmentService = Depends(get_appointment_service),
) -> BookingResponse:
    """Reschedule, cancel, or update status of an existing appointment."""
    return service.update_booking(appointment_id, payload)
