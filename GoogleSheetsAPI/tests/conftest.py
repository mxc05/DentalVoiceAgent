"""Shared test fixtures with an in-memory FakeSheetsClient (never touches live Google Sheets)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any
import pytest

from app.core.config import Settings
from app.core.exceptions import SheetsReadOnlyError
from app.services.appointment_service import AppointmentService
from app.services.availability_service import AvailabilityService
from app.services.patient_service import PatientService


class FakeSheetsClient:
    """In-memory Google Sheets double for safe, deterministic local testing."""

    def __init__(self, initial_data: dict[str, list[list[str]]], read_only: bool = False) -> None:
        self._data: dict[str, list[list[str]]] = deepcopy(initial_data)
        self._read_only = read_only

    @property
    def read_only(self) -> bool:
        return self._read_only

    def ping(self) -> dict[str, Any]:
        return {
            "spreadsheet_id": "test-spreadsheet-id",
            "title": "Test Dental Clinic Sheet",
            "worksheets": list(self._data.keys()),
        }

    def get_worksheet_names(self) -> list[str]:
        return list(self._data.keys())

    def get_sheet_values(self, sheet_name: str, cell_range: str = "A:ZZ") -> list[list[str]]:
        return deepcopy(self._data.get(sheet_name, []))

    def append_row(self, sheet_name: str, values: list[Any]) -> dict[str, Any]:
        if self._read_only:
            raise SheetsReadOnlyError()
        self._data.setdefault(sheet_name, []).append([str(v) for v in values])
        return {"updates": {"updatedRows": 1}}

    def update_row(
        self,
        sheet_name: str,
        row_number: int,
        values: list[Any],
        start_col: str = "A",
    ) -> dict[str, Any]:
        if self._read_only:
            raise SheetsReadOnlyError()
        rows = self._data.get(sheet_name, [])
        if row_number < 2 or row_number > len(rows):
            raise IndexError(f"Row {row_number} out of bounds")
        col_idx = 0
        for ch in start_col.upper():
            col_idx = col_idx * 26 + (ord(ch) - ord("A") + 1)
        col_idx -= 1
        row = list(rows[row_number - 1])
        needed_len = col_idx + len(values)
        if len(row) < needed_len:
            row.extend([""] * (needed_len - len(row)))
        for offset, val in enumerate(values):
            row[col_idx + offset] = str(val)
        rows[row_number - 1] = row
        return {"updatedRows": 1}

    def create_worksheet(self, title: str, rows: int = 1000, cols: int = 10) -> dict[str, Any]:
        if self._read_only:
            raise SheetsReadOnlyError()
        self._data.setdefault(title, [])
        return {"title": title}

    def batch_update_values(self, sheet_name: str, values: list[list[Any]]) -> dict[str, Any]:
        if self._read_only:
            raise SheetsReadOnlyError()
        self._data[sheet_name] = [[str(cell) for cell in row] for row in values]
        return {"updatedRows": len(values)}


def build_sample_sheet_data() -> dict[str, list[list[str]]]:
    """Return sample worksheet data matching the exact production schema."""
    return {
        "Patient db": [
            ["Patient_ID", "Patient_Name", "Phone", "Patient_type", "Email"],
            ["PAT-0001", "Aarav Sharma", "+919876543210", "Returning", "aarav@example.com"],
            ["PAT-0002", "Meera Patel", "+919811122233", "New", ""],
        ],
        "Appointments": [
            ["Appointment _ID", "Patient_ID", "Patient_Name", "Doctor", "Dental_Issue", "Appointment_Slot", "Status"],
            ["APT-0001", "PAT-0001", "Aarav Sharma", "Dr. Rohan Mehta", "Routine Cleaning", "2026-12-01 09:00", "Confirmed"],
            ["APT-0002", "PAT-0002", "Meera Patel", "Dr. Priya", "Root Canal Follow-up", "2026-12-01 11:00", "Confirmed"],
        ],
        "Doctor Available Slot": [
            ["Date", "Time", "Dr. Rohan Mehta", "Dr. Neha Shah", "Dr. Ananya Rao"],
            ["2026-12-01", "09:00", "", "NA", ""],
            ["", "09:30", "", "", "NA"],
            ["2026-12-01", "10:00", "NA", "", ""],
            ["2026-12-02", "10:00", "", "", ""],
        ],
    }


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        AGENT_API_KEY="test-secret-key",
        SPREADSHEET_ID="1sH_Js6hgeC60Fe9Ts2YQyozKhe6XHNkr_-ly47p6n0M",
        GOOGLE_APPLICATION_CREDENTIALS="credentials/fake.json",
        SHEETS_READ_ONLY=False,
    )


@pytest.fixture()
def fake_sheets() -> FakeSheetsClient:
    return FakeSheetsClient(build_sample_sheet_data(), read_only=False)


@pytest.fixture()
def patient_service(fake_sheets: FakeSheetsClient, test_settings: Settings) -> PatientService:
    return PatientService(sheets_client=fake_sheets, settings=test_settings)


@pytest.fixture()
def availability_service(
    fake_sheets: FakeSheetsClient, test_settings: Settings
) -> AvailabilityService:
    return AvailabilityService(sheets_client=fake_sheets, settings=test_settings)


@pytest.fixture()
def appointment_service(
    fake_sheets: FakeSheetsClient,
    test_settings: Settings,
    patient_service: PatientService,
    availability_service: AvailabilityService,
) -> AppointmentService:
    return AppointmentService(
        sheets_client=fake_sheets,
        settings=test_settings,
        patient_service=patient_service,
        availability_service=availability_service,
    )
