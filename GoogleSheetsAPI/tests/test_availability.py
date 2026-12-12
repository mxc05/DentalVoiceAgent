"""Tests for doctor availability parsing, slot queries, and migration conversion."""

from app.routes.availability import get_available_slots
from app.services.availability_service import AvailabilityService, parse_availability_matrix
from scripts.migrate_availability import convert_matrix_to_records
from tests.conftest import build_sample_sheet_data


def test_parse_availability_matrix_handles_blank_na_and_carried_date() -> None:
    rows = build_sample_sheet_data()["Doctor Available Slot"]
    doctors, slots = parse_availability_matrix(rows, slot_duration_minutes=30)

    assert doctors == ["Dr. Rohan Mehta", "Dr. Neha Shah", "Dr. Ananya Rao"]
    assert len(slots) == 12  # 4 rows * 3 doctors

    # Row 3 had blank Date -> should carry forward 2026-12-01
    rohan_0930 = next(
        s for s in slots if s.doctor == "Dr. Rohan Mehta" and s.date == "2026-12-01" and s.start_time == "09:30"
    )
    assert rohan_0930.end_time == "10:00"
    assert rohan_0930.matrix_available is True

    neha_0900 = next(
        s for s in slots if s.doctor == "Dr. Neha Shah" and s.date == "2026-12-01" and s.start_time == "09:00"
    )
    assert neha_0900.matrix_available is False
    assert neha_0900.raw_value == "NA"


def test_get_slots_for_date_excludes_na_and_booked_slots(
    availability_service: AvailabilityService,
) -> None:
    data = get_available_slots(date="2026-12-01", doctor=None, service=availability_service)

    assert data.date == "2026-12-01"
    assert data.slot_duration_minutes == 30

    # Dr. Rohan Mehta 09:00 is blank in matrix BUT booked in Appointments (APT-0001)
    unavailable = {(s.doctor, s.start_time): s.reason for s in data.unavailable_slots}
    assert unavailable[("Dr. Rohan Mehta", "09:00")] == "Already booked"
    assert unavailable[("Dr. Neha Shah", "09:00")] == "Marked NA"
    assert unavailable[("Dr. Rohan Mehta", "10:00")] == "Marked NA"

    available = {(s.doctor, s.start_time) for s in data.available_slots}
    assert ("Dr. Rohan Mehta", "09:30") in available
    assert ("Dr. Neha Shah", "10:00") in available


def test_get_slots_for_doctor_without_column_does_not_invent_availability(
    availability_service: AvailabilityService,
) -> None:
    data = get_available_slots(date="2026-12-01", doctor="Dr. Priya", service=availability_service)

    assert data.available_slots == []
    assert data.unavailable_slots == []
    assert data.message is not None
    assert "No availability column found" in data.message


def test_migration_conversion_preserves_counts() -> None:
    rows = build_sample_sheet_data()["Doctor Available Slot"]
    _, slots = parse_availability_matrix(rows, slot_duration_minutes=30)
    records = convert_matrix_to_records(slots)

    assert len(records) == 12
    assert records[0][0] == "SLOT-00001"
    available_count = sum(1 for r in records if r[5] == "Available")
    unavailable_count = sum(1 for r in records if r[5] == "Unavailable")
    assert available_count == 9
    assert unavailable_count == 3
