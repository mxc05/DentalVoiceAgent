"""Tests for EmailService and appointment email notifications."""

from __future__ import annotations

import smtplib
from typing import Any

import pytest

from app.core.config import Settings
from app.models.appointment import AppointmentStatus, BookingCreate, BookingResponse, BookingUpdate
from app.services.appointment_service import AppointmentService
from app.services.availability_service import AvailabilityService
from app.services.email_service import EmailService
from app.services.patient_service import PatientService
from tests.conftest import FakeSheetsClient


class FakeEmailService:
    """In-memory email service double for testing AppointmentService notifications."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, BookingResponse]] = []

    def send_booking_confirmation(self, *, to_email: str, booking: BookingResponse) -> bool:
        self.sent.append(("confirmation", to_email, booking))
        return True

    def send_booking_rescheduled(self, *, to_email: str, booking: BookingResponse) -> bool:
        self.sent.append(("rescheduled", to_email, booking))
        return True

    def send_booking_cancelled(self, *, to_email: str, booking: BookingResponse) -> bool:
        self.sent.append(("cancelled", to_email, booking))
        return True


def _sample_booking() -> BookingResponse:
    return BookingResponse(
        appointment_id="APT-TEST01",
        patient="PAT-0001",
        patient_name="Aarav Sharma",
        doctor="Dr. Rohan Mehta",
        dental_issue="Routine Cleaning",
        appointment_slot="2026-12-01 09:30",
        status="Confirmed",
    )


def test_email_service_skips_when_disabled() -> None:
    settings = Settings(
        AGENT_API_KEY="k",
        EMAIL_ENABLED=False,
        SMTP_HOST="smtp.example.com",
        SMTP_USERNAME="clinic@example.com",
    )
    service = EmailService(settings=settings)
    assert service.send_booking_confirmation(to_email="patient@example.com", booking=_sample_booking()) is False


def test_email_service_skips_when_recipient_empty() -> None:
    settings = Settings(
        AGENT_API_KEY="k",
        EMAIL_ENABLED=True,
        SMTP_HOST="smtp.example.com",
        SMTP_USERNAME="clinic@example.com",
    )
    service = EmailService(settings=settings)
    assert service.send_booking_confirmation(to_email="   ", booking=_sample_booking()) is False


def test_email_service_sends_via_smtp_tls(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int = 10) -> None:
            captured["host"] = host
            captured["port"] = port
            captured["timeout"] = timeout

        def __enter__(self) -> "FakeSMTP":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            captured["starttls"] = True

        def login(self, user: str, password: str) -> None:
            captured["login"] = (user, password)

        def send_message(self, msg: Any) -> None:
            captured["subject"] = msg["Subject"]
            captured["to"] = msg["To"]
            captured["from"] = msg["From"]
            captured["body"] = msg.get_body(preferencelist=("plain",)).get_content()

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    settings = Settings(
        AGENT_API_KEY="k",
        EMAIL_ENABLED=True,
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USERNAME="clinic@gmail.com",
        SMTP_PASSWORD="app-password",
        SMTP_USE_TLS=True,
        EMAIL_FROM_NAME="Smile Dental",
    )
    service = EmailService(settings=settings)
    ok = service.send_booking_confirmation(
        to_email="aarav@example.com",
        booking=_sample_booking(),
    )

    assert ok is True
    assert captured["host"] == "smtp.gmail.com"
    assert captured["port"] == 587
    assert captured["starttls"] is True
    assert captured["login"] == ("clinic@gmail.com", "app-password")
    assert captured["to"] == "aarav@example.com"
    assert "APT-TEST01" in captured["subject"]
    assert "Dr. Rohan Mehta" in captured["body"]
    assert "2026-12-01 09:30" in captured["body"]


def test_email_service_handles_smtp_failure_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_smtp(*args: object, **kwargs: object) -> None:
        raise OSError("Connection refused")

    monkeypatch.setattr(smtplib, "SMTP", failing_smtp)

    settings = Settings(
        AGENT_API_KEY="k",
        EMAIL_ENABLED=True,
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USERNAME="clinic@gmail.com",
        SMTP_PASSWORD="app-password",
    )
    service = EmailService(settings=settings)
    assert service.send_booking_confirmation(to_email="aarav@example.com", booking=_sample_booking()) is False


def test_appointment_service_sends_confirmation_reschedule_and_cancel_emails(
    fake_sheets: FakeSheetsClient,
    test_settings: Settings,
    patient_service: PatientService,
    availability_service: AvailabilityService,
) -> None:
    email_double = FakeEmailService()
    appt_service = AppointmentService(
        sheets_client=fake_sheets,
        settings=test_settings,
        patient_service=patient_service,
        availability_service=availability_service,
        email_service=email_double,
    )

    # 1. Create booking with inline email for a new patient
    created = appt_service.create_booking(
        BookingCreate(
            patient_name="Riya Sen",
            phone="+919900112233",
            email="riya@example.com",
            doctor="Dr. Rohan Mehta",
            dental_issue="Checkup",
            date="2026-12-01",
            time="09:30",
            confirmed=True,
        )
    )
    assert len(email_double.sent) == 1
    assert email_double.sent[0][0] == "confirmation"
    assert email_double.sent[0][1] == "riya@example.com"
    assert email_double.sent[0][2].appointment_id == created.appointment_id

    # 2. Reschedule booking
    appt_service.update_booking(
        created.appointment_id,
        BookingUpdate(date="2026-12-02", time="10:00", confirmed=True),
    )
    assert len(email_double.sent) == 2
    assert email_double.sent[1][0] == "rescheduled"
    assert email_double.sent[1][1] == "riya@example.com"

    # 3. Cancel booking
    appt_service.update_booking(
        created.appointment_id,
        BookingUpdate(status=AppointmentStatus.CANCELLED),
    )
    assert len(email_double.sent) == 3
    assert email_double.sent[2][0] == "cancelled"
    assert email_double.sent[2][1] == "riya@example.com"


def test_appointment_service_skips_email_when_patient_has_no_email(
    fake_sheets: FakeSheetsClient,
    test_settings: Settings,
    patient_service: PatientService,
    availability_service: AvailabilityService,
) -> None:
    email_double = FakeEmailService()
    appt_service = AppointmentService(
        sheets_client=fake_sheets,
        settings=test_settings,
        patient_service=patient_service,
        availability_service=availability_service,
        email_service=email_double,
    )

    # PAT-0002 (Meera Patel) has empty email in sample data
    appt_service.create_booking(
        BookingCreate(
            patient_id="PAT-0002",
            doctor="Dr. Rohan Mehta",
            dental_issue="Sensitivity",
            date="2026-12-01",
            time="09:30",
            confirmed=True,
        )
    )
    assert email_double.sent == []

