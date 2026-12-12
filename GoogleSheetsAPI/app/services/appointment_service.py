"""Appointment booking, retrieval, rescheduling, and cancellation operations."""

from __future__ import annotations

import uuid

from app.core.config import Settings
from app.core.exceptions import ConfirmationRequiredError, NotFoundError, ValidationError
from app.models.appointment import (
    AppointmentStatus,
    BookingCreate,
    BookingResponse,
    BookingUpdate,
)
from app.services.availability_service import AvailabilityService, parse_slot_datetime
from app.services.email_service import EmailServiceProtocol
from app.services.patient_service import PatientService
from app.sheets.client import SheetsClientProtocol

# Exact header spelling in existing sheet (note the space in 'Appointment _ID')
APPOINTMENT_HEADERS = [
    "Appointment _ID",
    "Patient_ID",
    "Patient_Name",
    "Doctor",
    "Dental_Issue",
    "Appointment_Slot",
    "Status",
]


def _normalize_header(header: str) -> str:
    return header.strip().lower().replace(" ", "_")


class AppointmentService:
    """Service for managing dental clinic appointments in 'Appointments'."""

    def __init__(
        self,
        sheets_client: SheetsClientProtocol,
        settings: Settings,
        patient_service: PatientService,
        availability_service: AvailabilityService,
        email_service: EmailServiceProtocol | None = None,
    ) -> None:
        self._sheets = sheets_client
        self._sheet_name = settings.appointments_sheet_name
        self._patient_service = patient_service
        self._availability_service = availability_service
        self._email_service = email_service

    def _read_rows_with_indices(self) -> list[tuple[int, BookingResponse]]:
        rows = self._sheets.get_sheet_values(self._sheet_name)
        if not rows:
            return []

        header_map = {_normalize_header(col): idx for idx, col in enumerate(rows[0])}

        def find_idx(keys: tuple[str, ...], fallback: int) -> int:
            for k in keys:
                if k in header_map:
                    return header_map[k]
            return fallback

        id_idx = find_idx(("appointment__id", "appointment_id"), 0)
        patient_id_idx = find_idx(("patient_id", "patient"), 1)
        patient_name_idx = find_idx(("patient_name",), 2)
        doctor_idx = find_idx(("doctor",), 3)
        issue_idx = find_idx(("dental_issue",), 4)
        slot_idx = find_idx(("appointment_slot",), 5)
        status_idx = find_idx(("status",), 6)

        results: list[tuple[int, BookingResponse]] = []
        for row_num, row in enumerate(rows[1:], start=2):
            if not any(cell.strip() for cell in row):
                continue

            def cell(idx: int) -> str:
                return row[idx].strip() if idx < len(row) else ""

            booking = BookingResponse(
                appointment_id=cell(id_idx),
                patient=cell(patient_id_idx),
                patient_name=cell(patient_name_idx),
                doctor=cell(doctor_idx),
                dental_issue=cell(issue_idx),
                appointment_slot=cell(slot_idx),
                status=cell(status_idx) or AppointmentStatus.CONFIRMED.value,
            )
            results.append((row_num, booking))

        return results

    def list_bookings(
        self,
        patient: str | None = None,
        phone: str | None = None,
        doctor: str | None = None,
        status: str | None = None,
        date: str | None = None,
    ) -> list[BookingResponse]:
        """List appointments with optional filters."""
        bookings = [b for _, b in self._read_rows_with_indices()]

        if phone:
            matching_patients = self._patient_service.list_patients(phone=phone)
            if not matching_patients:
                return []
            matched_keys = {
                p.patient_id.strip().lower() for p in matching_patients if p.patient_id
            } | {
                p.name.strip().lower() for p in matching_patients if p.name
            }
            bookings = [
                b
                for b in bookings
                if b.patient.strip().lower() in matched_keys
                or b.patient_name.strip().lower() in matched_keys
            ]

        if patient:
            target = patient.strip().lower()
            bookings = [
                b
                for b in bookings
                if target in b.patient.lower() or target in b.patient_name.lower()
            ]
        if doctor:
            target_doc = doctor.strip().lower()
            bookings = [b for b in bookings if target_doc in b.doctor.lower()]
        if status:
            target_status = status.strip().lower()
            bookings = [b for b in bookings if b.status.lower() == target_status]
        if date:
            target_date = date.strip()
            filtered: list[BookingResponse] = []
            for b in bookings:
                parsed = parse_slot_datetime(b.appointment_slot)
                if parsed and parsed[0] == target_date:
                    filtered.append(b)
                elif target_date in b.appointment_slot:
                    filtered.append(b)
            bookings = filtered

        return bookings

    def get_booking(self, appointment_id: str) -> BookingResponse:
        """Retrieve a single appointment by Appointment_ID."""
        target = appointment_id.strip().lower()
        for _, booking in self._read_rows_with_indices():
            if booking.appointment_id.lower() == target:
                return booking
        raise NotFoundError(
            f"Appointment '{appointment_id}' not found.",
            error_code="APPOINTMENT_NOT_FOUND",
        )

    def _generate_unique_id(self, existing_ids: set[str]) -> str:
        while True:
            candidate = f"APT-{uuid.uuid4().hex[:8].upper()}"
            if candidate not in existing_ids:
                return candidate

    def create_booking(self, payload: BookingCreate) -> BookingResponse:
        """
        Book a new appointment after:
        1. Requiring explicit patient confirmation.
        2. Re-checking slot availability & duplicate bookings immediately before committing.
        3. Resolving/updating an existing patient or registering a new patient in 'Patient db'.
        4. Appending the appointment to 'Appointments' and blocking the slot in 'Doctor Available Slot'.
        """
        if not payload.confirmed:
            raise ConfirmationRequiredError()

        # Re-check availability immediately before mutating Patient db or Appointments
        canonical_doctor = self._availability_service.assert_slot_bookable(
            date=payload.date,
            time=payload.time,
            doctor=payload.doctor,
        )

        patient = self._patient_service.resolve_or_upsert_patient(
            patient_id=payload.patient_id,
            name=payload.patient_name,
            phone=payload.phone,
            patient_type=payload.patient_type,
            email=payload.email,
        )

        existing_rows = self._read_rows_with_indices()
        existing_ids = {b.appointment_id.upper() for _, b in existing_rows}
        new_id = self._generate_unique_id(existing_ids)
        slot_str = f"{payload.date} {payload.time}"

        row_values = [
            new_id,
            patient.patient_id,
            patient.name,
            canonical_doctor,
            payload.dental_issue,
            slot_str,
            AppointmentStatus.CONFIRMED.value,
        ]
        self._sheets.append_row(self._sheet_name, row_values)
        self._availability_service.set_slot_cell(
            date=payload.date,
            time=payload.time,
            doctor=canonical_doctor,
            value=new_id,
        )

        booking = BookingResponse(
            appointment_id=new_id,
            patient=patient.patient_id,
            patient_name=patient.name,
            doctor=canonical_doctor,
            dental_issue=payload.dental_issue,
            appointment_slot=slot_str,
            status=AppointmentStatus.CONFIRMED.value,
        )
        if self._email_service is not None and patient.email:
            self._email_service.send_booking_confirmation(
                to_email=patient.email,
                booking=booking,
            )
        return booking

    def update_booking(self, appointment_id: str, payload: BookingUpdate) -> BookingResponse:
        """
        Update an appointment (reschedule, cancel, or update status/issue).
        Never deletes appointment history; uses explicit statuses.
        """
        target = appointment_id.strip().lower()
        match = next(
            (
                (row_num, b)
                for row_num, b in self._read_rows_with_indices()
                if b.appointment_id.lower() == target
            ),
            None,
        )
        if match is None:
            raise NotFoundError(
                f"Appointment '{appointment_id}' not found.",
                error_code="APPOINTMENT_NOT_FOUND",
            )

        row_number, existing = match

        is_rescheduling = any(
            v is not None for v in (payload.date, payload.time, payload.doctor)
        )

        if (payload.date is not None) ^ (payload.time is not None):
            # If only one of date/time is given, derive the missing part from existing slot
            parsed_existing = parse_slot_datetime(existing.appointment_slot)
            if not parsed_existing:
                raise ValidationError(
                    "Both date and time must be provided when existing slot format is unrecognized."
                )
            new_date = payload.date or parsed_existing[0]
            new_time = payload.time or parsed_existing[1]
        elif payload.date is not None and payload.time is not None:
            new_date = payload.date
            new_time = payload.time
        else:
            parsed_existing = parse_slot_datetime(existing.appointment_slot)
            new_date = parsed_existing[0] if parsed_existing else ""
            new_time = parsed_existing[1] if parsed_existing else ""

        new_doctor = payload.doctor or existing.doctor
        new_issue = payload.dental_issue or existing.dental_issue

        if is_rescheduling and payload.status != AppointmentStatus.CANCELLED:
            if not payload.confirmed:
                raise ConfirmationRequiredError(
                    "Explicit patient confirmation is required before rescheduling an appointment."
                )
            if not new_date or not new_time:
                raise ValidationError("Valid date and time are required to reschedule.")
            new_doctor = self._availability_service.assert_slot_bookable(
                date=new_date,
                time=new_time,
                doctor=new_doctor,
                exclude_appointment_id=existing.appointment_id,
            )
            new_slot = f"{new_date} {new_time}"
            new_status = (
                payload.status.value
                if payload.status is not None
                else AppointmentStatus.RESCHEDULED.value
            )
        else:
            new_slot = existing.appointment_slot
            new_status = (
                payload.status.value if payload.status is not None else existing.status
            )

        updated = BookingResponse(
            appointment_id=existing.appointment_id,
            patient=existing.patient,
            patient_name=existing.patient_name,
            doctor=new_doctor,
            dental_issue=new_issue,
            appointment_slot=new_slot,
            status=new_status,
        )

        row_values = [
            updated.appointment_id,
            updated.patient,
            updated.patient_name,
            updated.doctor,
            updated.dental_issue,
            updated.appointment_slot,
            updated.status,
        ]
        self._sheets.update_row(self._sheet_name, row_number, row_values)

        old_parsed = parse_slot_datetime(existing.appointment_slot)
        is_cancelled = (
            new_status == AppointmentStatus.CANCELLED.value
            and existing.status.lower() != "cancelled"
        )
        is_active_reschedule = (
            is_rescheduling and payload.status != AppointmentStatus.CANCELLED
        )

        if is_cancelled:
            if old_parsed:
                self._availability_service.clear_slot_if_booked(
                    date=old_parsed[0],
                    time=old_parsed[1],
                    doctor=existing.doctor,
                )
        elif is_active_reschedule:
            if old_parsed and (
                old_parsed[0] != new_date
                or old_parsed[1] != new_time
                or existing.doctor.lower() != new_doctor.lower()
            ):
                self._availability_service.clear_slot_if_booked(
                    date=old_parsed[0],
                    time=old_parsed[1],
                    doctor=existing.doctor,
                )
            self._availability_service.set_slot_cell(
                date=new_date,
                time=new_time,
                doctor=new_doctor,
                value=updated.appointment_id,
            )

        if self._email_service is not None and (is_cancelled or is_active_reschedule):
            patient_email = self._resolve_patient_email(updated.patient, updated.patient_name)
            if patient_email:
                if is_cancelled:
                    self._email_service.send_booking_cancelled(
                        to_email=patient_email,
                        booking=updated,
                    )
                elif is_active_reschedule:
                    self._email_service.send_booking_rescheduled(
                        to_email=patient_email,
                        booking=updated,
                    )

        return updated

    def _resolve_patient_email(self, patient_id: str, patient_name: str) -> str:
        if patient_id:
            try:
                return self._patient_service.get_patient(patient_id).email
            except NotFoundError:
                pass
        if patient_name:
            matches = self._patient_service.list_patients(name=patient_name)
            for match in matches:
                if match.email:
                    return match.email
        return ""
