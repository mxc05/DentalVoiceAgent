"""Tests for health, auth, patient CRUD, booking rules, rescheduling, cancellation, and read-only safety."""

import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.core.exceptions import (
    ConfirmationRequiredError,
    DuplicateBookingError,
    SheetsReadOnlyError,
    SlotUnavailableError,
)
from app.core.security import verify_agent_api_key
from app.models.appointment import AppointmentStatus, BookingCreate, BookingUpdate
from app.models.patient import PatientCreate, PatientUpdate
from app.routes.appointments import create_booking, get_booking, update_booking
from app.routes.health import health_check
from app.routes.patients import create_patient, get_patient, update_patient
from app.services.appointment_service import AppointmentService
from app.services.patient_service import PatientService
from app.sheets.client import GoogleSheetsClient
from main import create_app


def test_app_registers_expected_routes() -> None:
    app = create_app()
    paths = set(app.openapi()["paths"].keys())
    assert "/health" in paths
    assert "/patients" in paths
    assert "/patients/{patient_id}" in paths
    assert "/slots" in paths
    assert "/bookings" in paths
    assert "/bookings/{appointment_id}" in paths


def test_health_endpoint_returns_ok(test_settings: Settings) -> None:
    result = health_check(settings=test_settings)
    assert result["status"] == "ok"


def test_agent_api_key_verification(test_settings: Settings) -> None:
    assert verify_agent_api_key(
        header_key="test-secret-key", bearer_creds=None, settings=test_settings
    ) == "test-secret-key"

    with pytest.raises(HTTPException) as exc_missing:
        verify_agent_api_key(header_key=None, bearer_creds=None, settings=test_settings)
    assert exc_missing.value.status_code == 401

    with pytest.raises(HTTPException) as exc_wrong:
        verify_agent_api_key(header_key="wrong-key", bearer_creds=None, settings=test_settings)
    assert exc_wrong.value.status_code == 401


def test_patient_create_read_and_update(patient_service: PatientService) -> None:
    created = create_patient(
        payload=PatientCreate(
            name="Kabir Verma",
            phone="+919822334455",
            patient_type="New",
            email="kabir@example.com",
        ),
        service=patient_service,
    )
    assert created.patient_id.startswith("PAT-")
    assert created.name == "Kabir Verma"

    fetched = get_patient(patient_id=created.patient_id, service=patient_service)
    assert fetched.email == "kabir@example.com"

    updated = update_patient(
        patient_id=created.patient_id,
        payload=PatientUpdate(patient_type="Returning"),
        service=patient_service,
    )
    assert updated.patient_type == "Returning"


def test_booking_requires_explicit_confirmation(
    appointment_service: AppointmentService,
) -> None:
    with pytest.raises(ConfirmationRequiredError):
        create_booking(
            payload=BookingCreate(
                patient_id="PAT-0001",
                doctor="Dr. Rohan Mehta",
                dental_issue="Toothache",
                date="2026-12-01",
                time="09:30",
                confirmed=False,
            ),
            service=appointment_service,
        )


def test_booking_rejects_na_slot(appointment_service: AppointmentService) -> None:
    with pytest.raises(SlotUnavailableError):
        create_booking(
            payload=BookingCreate(
                patient_id="PAT-0001",
                doctor="Dr. Neha Shah",
                dental_issue="Checkup",
                date="2026-12-01",
                time="09:00",
                confirmed=True,
            ),
            service=appointment_service,
        )


def test_booking_rejects_doctor_without_availability_column(
    appointment_service: AppointmentService,
) -> None:
    with pytest.raises(SlotUnavailableError):
        create_booking(
            payload=BookingCreate(
                patient_id="PAT-0001",
                doctor="Dr. Priya",
                dental_issue="Consultation",
                date="2026-12-01",
                time="09:30",
                confirmed=True,
            ),
            service=appointment_service,
        )


def test_booking_success_and_duplicate_prevention(
    appointment_service: AppointmentService,
) -> None:
    payload = BookingCreate(
        patient_id="PAT-0002",
        doctor="Dr. Rohan Mehta",
        dental_issue="Sensitivity",
        date="2026-12-01",
        time="09:30",
        confirmed=True,
    )
    booking = create_booking(payload=payload, service=appointment_service)
    assert booking.appointment_id.startswith("APT-")
    assert booking.status == "Confirmed"
    assert booking.appointment_slot == "2026-12-01 09:30"

    # Immediate duplicate booking attempt must be rejected
    with pytest.raises(DuplicateBookingError):
        create_booking(payload=payload, service=appointment_service)


def test_reschedule_and_cancel_preserve_history(
    appointment_service: AppointmentService,
) -> None:
    # Reschedule APT-0001 from 2026-12-01 09:00 to 2026-12-02 10:00
    rescheduled = update_booking(
        appointment_id="APT-0001",
        payload=BookingUpdate(date="2026-12-02", time="10:00", confirmed=True),
        service=appointment_service,
    )
    assert rescheduled.appointment_slot == "2026-12-02 10:00"
    assert rescheduled.status == "Rescheduled"

    # Cancel APT-0001 -> record remains in sheet with status Cancelled
    cancelled = update_booking(
        appointment_id="APT-0001",
        payload=BookingUpdate(status=AppointmentStatus.CANCELLED),
        service=appointment_service,
    )
    assert cancelled.status == "Cancelled"

    # Record still retrievable
    fetched = get_booking(appointment_id="APT-0001", service=appointment_service)
    assert fetched.status == "Cancelled"


def test_google_sheets_client_blocks_writes_when_read_only() -> None:
    ro_client = GoogleSheetsClient(
        credentials_path="credentials/nonexistent.json",
        spreadsheet_id="1sH_Js6hgeC60Fe9Ts2YQyozKhe6XHNkr_-ly47p6n0M",
        read_only=True,
    )
    with pytest.raises(SheetsReadOnlyError):
        ro_client.append_row("Appointments", ["APT-TEST"])
    with pytest.raises(SheetsReadOnlyError):
        ro_client.update_row("Appointments", 2, ["APT-TEST"])
    with pytest.raises(SheetsReadOnlyError):
        ro_client.create_worksheet("Availability")


def test_booking_reschedule_cancel_sync_availability_cell(
    appointment_service: AppointmentService,
    fake_sheets,
) -> None:
    booking = create_booking(
        payload=BookingCreate(
            patient_id="PAT-0001",
            doctor="Dr. Rohan Mehta",
            dental_issue="Checkup",
            date="2026-12-01",
            time="09:30",
            confirmed=True,
        ),
        service=appointment_service,
    )
    # Row 3 (index 2), Col C (index 2) = 2026-12-01 09:30 for Dr. Rohan Mehta
    rows = fake_sheets.get_sheet_values("Doctor Available Slot")
    assert rows[2][2] == booking.appointment_id

    # Reschedule to 2026-12-02 10:00 (Row 5, index 4, Col C)
    update_booking(
        appointment_id=booking.appointment_id,
        payload=BookingUpdate(date="2026-12-02", time="10:00", confirmed=True),
        service=appointment_service,
    )
    rows = fake_sheets.get_sheet_values("Doctor Available Slot")
    assert rows[2][2] == ""
    assert rows[4][2] == booking.appointment_id

    # Cancel -> clears Row 5, Col C back to ""
    update_booking(
        appointment_id=booking.appointment_id,
        payload=BookingUpdate(status=AppointmentStatus.CANCELLED),
        service=appointment_service,
    )
    rows = fake_sheets.get_sheet_values("Doctor Available Slot")
    assert rows[4][2] == ""


def test_booking_one_step_new_patient_and_existing_patient_match(
    appointment_service: AppointmentService,
    patient_service: PatientService,
    fake_sheets,
) -> None:
    # 1. New patient (not in Patient db) -> registers patient, books appointment, blocks slot
    first_booking = create_booking(
        payload=BookingCreate(
            patient_name="Riya Kapoor",
            phone="9876500001",
            patient_type="New",
            doctor="Dr. Rohan Mehta",
            dental_issue="Cleaning",
            date="2026-12-01",
            time="09:30",
            confirmed=True,
        ),
        service=appointment_service,
    )
    assert first_booking.patient.startswith("PAT-")
    patients = patient_service.list_patients(name="Riya Kapoor")
    assert len(patients) == 1
    assert patients[0].patient_id == first_booking.patient
    assert fake_sheets.get_sheet_values("Doctor Available Slot")[2][2] == first_booking.appointment_id

    # 2. Same phone + name (even with formatting/case difference) -> reuses existing Patient_ID, updates email
    second_booking = create_booking(
        payload=BookingCreate(
            patient_name="riya kapoor",
            phone="98765-00001",
            patient_type="Returning",
            email="riya@example.com",
            doctor="Dr. Neha Shah",
            dental_issue="Follow-up",
            date="2026-12-01",
            time="10:00",
            confirmed=True,
        ),
        service=appointment_service,
    )
    assert second_booking.patient == first_booking.patient
    patients_after = patient_service.list_patients(name="Riya Kapoor")
    assert len(patients_after) == 1
    assert patients_after[0].patient_type == "Returning"
    assert patients_after[0].email == "riya@example.com"
    assert fake_sheets.get_sheet_values("Doctor Available Slot")[3][3] == second_booking.appointment_id


def test_booking_with_patient_id_can_update_existing_patient(
    appointment_service: AppointmentService,
    patient_service: PatientService,
) -> None:
    booking = create_booking(
        payload=BookingCreate(
            patient_id="PAT-0002",
            email="meera.updated@example.com",
            patient_type="Returning",
            doctor="Dr. Ananya Rao",
            dental_issue="Checkup",
            date="2026-12-02",
            time="10:00",
            confirmed=True,
        ),
        service=appointment_service,
    )
    assert booking.patient == "PAT-0002"
    updated_patient = patient_service.get_patient("PAT-0002")
    assert updated_patient.email == "meera.updated@example.com"
    assert updated_patient.patient_type == "Returning"


def test_list_bookings_by_phone(appointment_service: AppointmentService) -> None:
    results = appointment_service.list_bookings(phone="9876543210")
    assert len(results) == 1
    assert results[0].appointment_id == "APT-0001"
    assert results[0].patient == "PAT-0001"
    assert results[0].patient_name == "Aarav Sharma"

    by_phone_and_name = appointment_service.list_bookings(
        phone="9876543210", patient="Aarav"
    )
    assert len(by_phone_and_name) == 1
    assert by_phone_and_name[0].appointment_id == "APT-0001"

    assert appointment_service.list_bookings(phone="0000000000") == []
