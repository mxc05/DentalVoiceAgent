"""Pydantic schemas for appointment bookings, rescheduling, and cancellations."""

from datetime import datetime
from enum import Enum
from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.patient import _validate_email, _validate_phone


class AppointmentStatus(str, Enum):
    """Explicit appointment lifecycle statuses."""

    CONFIRMED = "Confirmed"
    RESCHEDULED = "Rescheduled"
    CANCELLED = "Cancelled"
    COMPLETED = "Completed"
    NO_SHOW = "No-Show"
    PENDING = "Pending"


def validate_date_str(value: str) -> str:
    cleaned = value.strip()
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Date must be in YYYY-MM-DD format.") from exc
    return cleaned


def validate_time_str(value: str) -> str:
    cleaned = value.strip()
    try:
        parsed = datetime.strptime(cleaned, "%H:%M")
    except ValueError as exc:
        raise ValueError("Time must be in HH:MM (24-hour) format.") from exc
    return parsed.strftime("%H:%M")


class BookingCreate(BaseModel):
    """Payload to create a new appointment booking (with existing patient_id or patient details)."""

    patient_id: str | None = Field(
        default=None,
        description="Existing Patient_ID from 'Patient db' (optional if patient_name and phone are provided)",
    )
    patient_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Patient full name (used to match or register patient when patient_id is omitted)",
    )
    phone: str | None = Field(
        default=None,
        min_length=7,
        max_length=25,
        description="Patient phone number (used with patient_name to match or register patient)",
    )
    patient_type: str | None = Field(
        default=None,
        min_length=1,
        max_length=40,
        description="Patient classification (e.g., New, Returning)",
    )
    email: str | None = Field(
        default=None,
        max_length=150,
        description="Optional patient email address",
    )
    doctor: str = Field(..., min_length=1, description="Doctor name (must exist in availability schedule)")
    dental_issue: str = Field(..., min_length=1, max_length=300, description="Reason for dental visit")
    date: str = Field(..., description="Appointment date in YYYY-MM-DD format")
    time: str = Field(..., description="Appointment start time in HH:MM (24-hour) format")
    confirmed: bool = Field(
        default=False,
        description="Must be explicitly true after patient confirms the booking details.",
    )

    @field_validator("doctor", "dental_issue")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("patient_id", "patient_name", "patient_type")
    @classmethod
    def strip_optional_non_empty(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("phone")
    @classmethod
    def check_optional_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_phone(v)

    @field_validator("email")
    @classmethod
    def check_optional_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_email(v)

    @model_validator(mode="after")
    def check_patient_identifier(self) -> "BookingCreate":
        if not self.patient_id and not (self.patient_name and self.phone):
            raise ValueError(
                "Provide either 'patient_id' or both 'patient_name' and 'phone'."
            )
        return self

    @field_validator("date")
    @classmethod
    def check_date(cls, v: str) -> str:
        return validate_date_str(v)

    @field_validator("time")
    @classmethod
    def check_time(cls, v: str) -> str:
        return validate_time_str(v)


class BookingUpdate(BaseModel):
    """Payload to reschedule, cancel, or update an existing appointment."""

    doctor: str | None = Field(default=None, min_length=1)
    dental_issue: str | None = Field(default=None, min_length=1, max_length=300)
    date: str | None = Field(default=None, description="New date (YYYY-MM-DD) when rescheduling")
    time: str | None = Field(default=None, description="New time (HH:MM) when rescheduling")
    status: AppointmentStatus | None = Field(
        default=None,
        description="Explicit appointment status (e.g., Cancelled, Rescheduled, Confirmed)",
    )
    confirmed: bool = Field(
        default=False,
        description="Required to be true when rescheduling to a new slot.",
    )

    @field_validator("doctor", "dental_issue")
    @classmethod
    def strip_optional(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("date")
    @classmethod
    def check_optional_date(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return validate_date_str(v)

    @field_validator("time")
    @classmethod
    def check_optional_time(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return validate_time_str(v)


class BookingResponse(BaseModel):
    """Appointment record returned by the API."""

    appointment_id: str
    patient: str
    patient_name: str = ""
    doctor: str
    dental_issue: str
    appointment_slot: str
    status: str
