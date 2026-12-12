"""Doctor availability parsing and slot lookup backed by 'Doctor Available Slot'."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import re

from app.core.config import Settings
from app.core.exceptions import DuplicateBookingError, SlotUnavailableError, ValidationError
from app.models.availability import AvailabilityResponse, SlotInfo
from app.sheets.client import SheetsClientProtocol

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%m/%d/%Y")
_TIME_FORMATS = ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p")


@dataclass(frozen=True)
class MatrixSlot:
    """Normalized representation of a single cell in 'Doctor Available Slot'."""

    date: str
    start_time: str
    end_time: str
    doctor: str
    raw_value: str
    matrix_available: bool
    source_row: int
    source_col: int = 0


def col_index_to_letter(col_idx: int) -> str:
    """Convert a 0-indexed column number to an A1-notation column letter (e.g., 1 -> 'B')."""
    result = ""
    idx = col_idx
    while idx >= 0:
        result = chr(ord("A") + (idx % 26)) + result
        idx = idx // 26 - 1
    return result


def normalize_date(raw: str) -> str | None:
    """Parse common date string formats into YYYY-MM-DD."""
    cleaned = raw.strip()
    if not cleaned:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def normalize_time(raw: str) -> str | None:
    """Parse common time or time-range strings into HH:MM (24-hour start time)."""
    cleaned = raw.strip()
    if not cleaned:
        return None
    # If a range like "09:00 - 09:30" or "9:00 AM-9:30 AM" is given, take the start time.
    if "-" in cleaned:
        cleaned = cleaned.split("-", 1)[0].strip()
    cleaned_upper = re.sub(r"\s+", " ", cleaned.upper())
    for fmt in _TIME_FORMATS:
        try:
            return datetime.strptime(cleaned_upper, fmt).strftime("%H:%M")
        except ValueError:
            continue
    return None


def compute_end_time(start_time: str, duration_minutes: int = 30) -> str:
    """Compute HH:MM end time given HH:MM start time and slot duration."""
    dt = datetime.strptime(start_time, "%H:%M") + timedelta(minutes=duration_minutes)
    return dt.strftime("%H:%M")


def parse_slot_datetime(raw: str) -> tuple[str, str] | None:
    """Parse a combined date+time string (e.g. '2026-11-28 10:00') into (YYYY-MM-DD, HH:MM)."""
    cleaned = re.sub(r"\s+", " ", raw.strip())
    if not cleaned:
        return None
    if "T" in cleaned and " " not in cleaned:
        date_part, time_part = cleaned.split("T", 1)
        d = normalize_date(date_part)
        t = normalize_time(time_part)
        return (d, t) if d and t else None

    parts = cleaned.split(" ", 1)
    if len(parts) == 2:
        d = normalize_date(parts[0])
        t = normalize_time(parts[1])
        if d and t:
            return d, t
    return None


def parse_availability_matrix(
    rows: list[list[str]],
    slot_duration_minutes: int = 30,
) -> tuple[list[str], list[MatrixSlot]]:
    """
    Parse the 'Doctor Available Slot' matrix into individual MatrixSlot records.

    Supports both:
    - Two leading columns: Date, Time (carrying forward blank Date cells within a day block)
    - One leading column: combined Date & Time (e.g., '2026-11-28 09:00')

    Rules:
    - Blank cell == available
    - 'NA' (case-insensitive) == unavailable
    - Any other non-blank cell == unavailable
    """
    if not rows:
        return [], []

    headers = [h.strip() for h in rows[0]]
    if len(headers) < 2:
        return [], []

    first_col = headers[0].lower()
    second_col = headers[1].lower() if len(headers) > 1 else ""

    two_col_mode = (
        ("date" in first_col and ("time" in second_col or "slot" in second_col))
        or ("day" in first_col and "time" in second_col)
    )

    doctor_start_idx = 2 if two_col_mode else 1
    doctors = [h for h in headers[doctor_start_idx:] if h]
    doctor_indices = [
        (idx, headers[idx]) for idx in range(doctor_start_idx, len(headers)) if headers[idx]
    ]

    slots: list[MatrixSlot] = []
    last_date: str | None = None

    for row_num, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue

        if two_col_mode:
            raw_date = row[0].strip() if len(row) > 0 else ""
            raw_time = row[1].strip() if len(row) > 1 else ""
            if raw_date:
                parsed_date = normalize_date(raw_date)
                if parsed_date:
                    last_date = parsed_date
            date_str = last_date
            time_str = normalize_time(raw_time)
        else:
            raw_dt = row[0].strip() if len(row) > 0 else ""
            parsed_pair = parse_slot_datetime(raw_dt)
            if parsed_pair:
                date_str, time_str = parsed_pair
                last_date = date_str
            else:
                parsed_date = normalize_date(raw_dt)
                if parsed_date:
                    last_date = parsed_date
                    date_str, time_str = None, None
                else:
                    date_str = last_date
                    time_str = normalize_time(raw_dt)

        if not date_str or not time_str:
            continue

        end_time_str = compute_end_time(time_str, slot_duration_minutes)

        for col_idx, doctor_name in doctor_indices:
            raw_cell = row[col_idx].strip() if col_idx < len(row) else ""
            is_available = raw_cell == ""
            slots.append(
                MatrixSlot(
                    date=date_str,
                    start_time=time_str,
                    end_time=end_time_str,
                    doctor=doctor_name,
                    raw_value=raw_cell,
                    matrix_available=is_available,
                    source_row=row_num,
                    source_col=col_idx,
                )
            )

    return doctors, slots


class AvailabilityService:
    """Service for querying doctor slot availability and checking booking conflicts."""

    def __init__(self, sheets_client: SheetsClientProtocol, settings: Settings) -> None:
        self._sheets = sheets_client
        self._availability_sheet = settings.availability_sheet_name
        self._appointments_sheet = settings.appointments_sheet_name
        self._slot_duration = settings.slot_duration_minutes

    def _get_active_booking_keys(
        self, exclude_appointment_id: str | None = None
    ) -> set[tuple[str, str, str]]:
        """Return set of (doctor_lower, date, start_time) for all non-cancelled bookings."""
        rows = self._sheets.get_sheet_values(self._appointments_sheet)
        if not rows:
            return set()

        headers = [h.strip().lower().replace(" ", "_") for h in rows[0]]

        def find_col(candidates: tuple[str, ...], fallback: int) -> int:
            for c in candidates:
                if c in headers:
                    return headers.index(c)
            return fallback

        id_idx = find_col(("appointment__id", "appointment_id"), 0)
        doc_idx = find_col(("doctor",), 2)
        slot_idx = find_col(("appointment_slot",), 4)
        status_idx = find_col(("status",), 5)

        active_keys: set[tuple[str, str, str]] = set()
        for row in rows[1:]:
            if not any(cell.strip() for cell in row):
                continue
            appt_id = row[id_idx].strip() if id_idx < len(row) else ""
            if exclude_appointment_id and appt_id.lower() == exclude_appointment_id.lower():
                continue

            status = row[status_idx].strip().lower() if status_idx < len(row) else ""
            if status == "cancelled":
                continue

            doctor = row[doc_idx].strip() if doc_idx < len(row) else ""
            raw_slot = row[slot_idx].strip() if slot_idx < len(row) else ""
            parsed = parse_slot_datetime(raw_slot)
            if doctor and parsed:
                active_keys.add((doctor.lower(), parsed[0], parsed[1]))

        return active_keys

    def get_slots(self, date: str, doctor: str | None = None) -> AvailabilityResponse:
        """Return available and unavailable 30-minute slots for a given date (and optional doctor)."""
        normalized_date = normalize_date(date)
        if not normalized_date:
            raise ValidationError("Invalid date format. Expected YYYY-MM-DD.")

        rows = self._sheets.get_sheet_values(self._availability_sheet)
        doctors_in_schedule, matrix_slots = parse_availability_matrix(
            rows, slot_duration_minutes=self._slot_duration
        )

        if doctor:
            matched_doctor = next(
                (d for d in doctors_in_schedule if d.lower() == doctor.strip().lower()),
                None,
            )
            if matched_doctor is None:
                return AvailabilityResponse(
                    date=normalized_date,
                    doctor_filter=doctor.strip(),
                    slot_duration_minutes=self._slot_duration,
                    doctors_in_schedule=doctors_in_schedule,
                    available_slots=[],
                    unavailable_slots=[],
                    message=(
                        f"No availability column found for '{doctor.strip()}'. "
                        "Availability is only tracked for doctors in the schedule."
                    ),
                )
        else:
            matched_doctor = None

        active_bookings = self._get_active_booking_keys()

        available_slots: list[SlotInfo] = []
        unavailable_slots: list[SlotInfo] = []

        for slot in matrix_slots:
            if slot.date != normalized_date:
                continue
            if matched_doctor and slot.doctor.lower() != matched_doctor.lower():
                continue

            is_booked = (slot.doctor.lower(), slot.date, slot.start_time) in active_bookings

            if is_booked:
                unavailable_slots.append(
                    SlotInfo(
                        date=slot.date,
                        start_time=slot.start_time,
                        end_time=slot.end_time,
                        doctor=slot.doctor,
                        available=False,
                        reason="Already booked",
                    )
                )
            elif not slot.matrix_available:
                reason = "Marked NA" if slot.raw_value.upper() == "NA" else f"Marked '{slot.raw_value}'"
                unavailable_slots.append(
                    SlotInfo(
                        date=slot.date,
                        start_time=slot.start_time,
                        end_time=slot.end_time,
                        doctor=slot.doctor,
                        available=False,
                        reason=reason,
                    )
                )
            else:
                available_slots.append(
                    SlotInfo(
                        date=slot.date,
                        start_time=slot.start_time,
                        end_time=slot.end_time,
                        doctor=slot.doctor,
                        available=True,
                        reason=None,
                    )
                )

        return AvailabilityResponse(
            date=normalized_date,
            doctor_filter=matched_doctor or (doctor.strip() if doctor else None),
            slot_duration_minutes=self._slot_duration,
            doctors_in_schedule=doctors_in_schedule,
            available_slots=available_slots,
            unavailable_slots=unavailable_slots,
        )

    def assert_slot_bookable(
        self,
        date: str,
        time: str,
        doctor: str,
        exclude_appointment_id: str | None = None,
    ) -> str:
        """
        Verify immediately before committing that:
        1. Doctor has an availability column in 'Doctor Available Slot'.
        2. The (date, time) slot exists and is blank (never NA or non-blank).
        3. No active booking already exists for (doctor, date, time).

        Returns canonical doctor name from the schedule.
        """
        rows = self._sheets.get_sheet_values(self._availability_sheet)
        doctors_in_schedule, matrix_slots = parse_availability_matrix(
            rows, slot_duration_minutes=self._slot_duration
        )

        canonical_doctor = next(
            (d for d in doctors_in_schedule if d.lower() == doctor.strip().lower()),
            None,
        )
        if canonical_doctor is None:
            raise SlotUnavailableError(
                f"Doctor '{doctor}' has no availability column in '{self._availability_sheet}'."
            )

        target_slot = next(
            (
                s
                for s in matrix_slots
                if s.date == date
                and s.start_time == time
                and s.doctor.lower() == canonical_doctor.lower()
            ),
            None,
        )
        if target_slot is None:
            raise SlotUnavailableError(
                f"No slot found for {canonical_doctor} on {date} at {time}."
            )

        active_bookings = self._get_active_booking_keys(
            exclude_appointment_id=exclude_appointment_id
        )
        if (canonical_doctor.lower(), date, time) in active_bookings:
            raise DuplicateBookingError(
                f"{canonical_doctor} already has an active booking on {date} at {time}."
            )

        if not target_slot.matrix_available:
            raise SlotUnavailableError(
                f"Slot on {date} at {time} for {canonical_doctor} is marked "
                f"'{target_slot.raw_value}' and cannot be booked."
            )

        return canonical_doctor

    def set_slot_cell(self, date: str, time: str, doctor: str, value: str) -> None:
        """Update the corresponding cell in 'Doctor Available Slot' for a booked slot."""
        rows = self._sheets.get_sheet_values(self._availability_sheet)
        _, matrix_slots = parse_availability_matrix(
            rows, slot_duration_minutes=self._slot_duration
        )
        target_slot = next(
            (
                s
                for s in matrix_slots
                if s.date == date
                and s.start_time == time
                and s.doctor.lower() == doctor.strip().lower()
            ),
            None,
        )
        if target_slot is None:
            return

        col_letter = col_index_to_letter(target_slot.source_col)
        self._sheets.update_row(
            self._availability_sheet,
            target_slot.source_row,
            [value],
            start_col=col_letter,
        )

    def clear_slot_if_booked(self, date: str, time: str, doctor: str) -> None:
        """Clear a booked cell in 'Doctor Available Slot' back to blank (never overwrites 'NA')."""
        rows = self._sheets.get_sheet_values(self._availability_sheet)
        _, matrix_slots = parse_availability_matrix(
            rows, slot_duration_minutes=self._slot_duration
        )
        target_slot = next(
            (
                s
                for s in matrix_slots
                if s.date == date
                and s.start_time == time
                and s.doctor.lower() == doctor.strip().lower()
            ),
            None,
        )
        if target_slot is None or target_slot.raw_value.upper() == "NA":
            return

        col_letter = col_index_to_letter(target_slot.source_col)
        self._sheets.update_row(
            self._availability_sheet,
            target_slot.source_row,
            [""],
            start_col=col_letter,
        )
