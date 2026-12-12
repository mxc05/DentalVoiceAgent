"""Pydantic schemas for doctor availability slots."""

from pydantic import BaseModel, Field


class SlotInfo(BaseModel):
    """Represents a single 30-minute availability slot for a doctor."""

    date: str = Field(..., description="Slot date in YYYY-MM-DD format")
    start_time: str = Field(..., description="Slot start time in HH:MM (24-hour) format")
    end_time: str = Field(..., description="Slot end time in HH:MM (24-hour) format")
    doctor: str = Field(..., description="Doctor name")
    available: bool = Field(..., description="True if slot is open and not already booked")
    reason: str | None = Field(
        default=None,
        description="Reason if unavailable (e.g., 'Marked NA', 'Already booked')",
    )


class AvailabilityResponse(BaseModel):
    """Response for availability queries."""

    date: str
    doctor_filter: str | None = None
    slot_duration_minutes: int = 30
    doctors_in_schedule: list[str] = Field(default_factory=list)
    available_slots: list[SlotInfo] = Field(default_factory=list)
    unavailable_slots: list[SlotInfo] = Field(default_factory=list)
    message: str | None = None
