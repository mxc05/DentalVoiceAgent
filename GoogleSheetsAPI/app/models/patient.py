"""Pydantic schemas for patient records."""

import re
from pydantic import BaseModel, Field, field_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_phone(value: str) -> str:
    cleaned = value.strip()
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 7 or len(digits) > 15:
        raise ValueError("Phone number must contain between 7 and 15 digits.")
    return cleaned


def _validate_email(value: str | None) -> str:
    if value is None:
        return ""
    cleaned = value.strip()
    if not cleaned:
        return ""
    if not _EMAIL_RE.match(cleaned):
        raise ValueError("Invalid email address format.")
    return cleaned


class PatientBase(BaseModel):
    """Shared patient fields matching 'Patient db' columns."""

    name: str = Field(..., min_length=1, max_length=120, description="Full name of the patient")
    phone: str = Field(..., min_length=7, max_length=25, description="Contact phone number")
    patient_type: str = Field(
        default="New",
        min_length=1,
        max_length=40,
        description="Patient classification (e.g., New, Returning)",
    )
    email: str = Field(default="", max_length=150, description="Optional email address")

    @field_validator("name", "patient_type")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str) -> str:
        return _validate_phone(v)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email(v)


class PatientCreate(PatientBase):
    """Payload to register a new patient."""


class PatientUpdate(BaseModel):
    """Payload to update an existing patient record."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = Field(default=None, min_length=7, max_length=25)
    patient_type: str | None = Field(default=None, min_length=1, max_length=40)
    email: str | None = Field(default=None, max_length=150)

    @field_validator("name", "patient_type")
    @classmethod
    def strip_optional(cls, v: str | None) -> str | None:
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


class PatientResponse(BaseModel):
    """Patient record returned by the API."""

    patient_id: str
    name: str
    phone: str
    patient_type: str
    email: str = ""
