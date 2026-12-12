"""Patient record operations backed by the 'Patient db' worksheet."""

from __future__ import annotations

import uuid
from app.core.config import Settings
from app.core.exceptions import NotFoundError, ValidationError
from app.models.patient import PatientCreate, PatientResponse, PatientUpdate
from app.sheets.client import SheetsClientProtocol

PATIENT_HEADERS = ["Patient_ID", "Patient_Name", "Phone", "Patient_type", "Email"]


def _normalize_header(header: str) -> str:
    return header.strip().lower().replace(" ", "_")


class PatientService:
    """Service for reading, creating, and updating patient records."""

    def __init__(self, sheets_client: SheetsClientProtocol, settings: Settings) -> None:
        self._sheets = sheets_client
        self._sheet_name = settings.patient_sheet_name

    def _read_rows_with_indices(self) -> list[tuple[int, PatientResponse]]:
        rows = self._sheets.get_sheet_values(self._sheet_name)
        if not rows:
            return []

        header_map = {_normalize_header(col): idx for idx, col in enumerate(rows[0])}

        def find_idx(keys: tuple[str, ...], fallback: int) -> int:
            for k in keys:
                if k in header_map:
                    return header_map[k]
            return fallback

        id_idx = find_idx(("patient_id",), 0)
        name_idx = find_idx(("patient_name", "name"), 1)
        phone_idx = find_idx(("phone",), 2)
        type_idx = find_idx(("patient_type",), 3)
        email_idx = find_idx(("email",), 4)

        results: list[tuple[int, PatientResponse]] = []

        for row_idx, row in enumerate(rows[1:], start=2):
            if not any(cell.strip() for cell in row):
                continue

            def get_col(idx: int) -> str:
                return row[idx].strip() if idx < len(row) else ""

            patient = PatientResponse(
                patient_id=get_col(id_idx),
                name=get_col(name_idx),
                phone=get_col(phone_idx),
                patient_type=get_col(type_idx) or "New",
                email=get_col(email_idx),
            )
            results.append((row_idx, patient))

        return results

    def list_patients(
        self,
        phone: str | None = None,
        name: str | None = None,
        email: str | None = None,
    ) -> list[PatientResponse]:
        """Return all patients, optionally filtered by phone, name, or email."""
        patients = [p for _, p in self._read_rows_with_indices()]

        if phone:
            target_phone = "".join(ch for ch in phone if ch.isdigit())
            patients = [
                p
                for p in patients
                if target_phone and target_phone in "".join(ch for ch in p.phone if ch.isdigit())
            ]
        if name:
            target_name = name.strip().lower()
            patients = [p for p in patients if target_name in p.name.lower()]
        if email:
            target_email = email.strip().lower()
            patients = [p for p in patients if target_email == p.email.lower()]

        return patients

    def get_patient(self, patient_id: str) -> PatientResponse:
        """Fetch a single patient by Patient_ID."""
        target = patient_id.strip()
        for _, patient in self._read_rows_with_indices():
            if patient.patient_id.lower() == target.lower():
                return patient
        raise NotFoundError(f"Patient '{patient_id}' not found.", error_code="PATIENT_NOT_FOUND")

    def find_by_phone_and_name(self, phone: str, name: str) -> PatientResponse | None:
        """Find an existing patient matching both normalized phone digits and case-insensitive name."""
        target_digits = "".join(ch for ch in phone if ch.isdigit())
        target_name = name.strip().lower()
        if not target_digits or not target_name:
            return None

        for _, patient in self._read_rows_with_indices():
            existing_digits = "".join(ch for ch in patient.phone if ch.isdigit())
            if existing_digits == target_digits and patient.name.strip().lower() == target_name:
                return patient
        return None

    def resolve_or_upsert_patient(
        self,
        *,
        patient_id: str | None = None,
        name: str | None = None,
        phone: str | None = None,
        patient_type: str | None = None,
        email: str | None = None,
    ) -> PatientResponse:
        """
        Resolve an existing patient (updating changed fields if provided) or register a new one.

        Matching rule when patient_id is omitted: normalized phone digits + case-insensitive name.
        """
        if patient_id:
            existing = self.get_patient(patient_id)
            updates = PatientUpdate(
                name=name if name and name != existing.name else None,
                phone=phone if phone and phone != existing.phone else None,
                patient_type=(
                    patient_type
                    if patient_type and patient_type != existing.patient_type
                    else None
                ),
                email=email if email is not None and email != existing.email else None,
            )
            if any(
                v is not None
                for v in (updates.name, updates.phone, updates.patient_type, updates.email)
            ):
                return self.update_patient(existing.patient_id, updates)
            return existing

        if not name or not phone:
            raise ValidationError(
                "Both patient_name and phone are required when patient_id is omitted."
            )

        matched = self.find_by_phone_and_name(phone=phone, name=name)
        if matched is not None:
            updates = PatientUpdate(
                patient_type=(
                    patient_type
                    if patient_type and patient_type != matched.patient_type
                    else None
                ),
                email=email if email is not None and email != matched.email else None,
            )
            if updates.patient_type is not None or updates.email is not None:
                return self.update_patient(matched.patient_id, updates)
            return matched

        return self.create_patient(
            PatientCreate(
                name=name,
                phone=phone,
                patient_type=patient_type or "New",
                email=email or "",
            )
        )

    def _generate_unique_id(self, existing_ids: set[str]) -> str:
        while True:
            candidate = f"PAT-{uuid.uuid4().hex[:8].upper()}"
            if candidate not in existing_ids:
                return candidate

    def create_patient(self, payload: PatientCreate) -> PatientResponse:
        """Create a new patient record with a unique Patient_ID."""
        existing = self._read_rows_with_indices()
        existing_ids = {p.patient_id.upper() for _, p in existing}
        new_id = self._generate_unique_id(existing_ids)

        row_values = [
            new_id,
            payload.name,
            payload.phone,
            payload.patient_type,
            payload.email,
        ]
        self._sheets.append_row(self._sheet_name, row_values)

        return PatientResponse(
            patient_id=new_id,
            name=payload.name,
            phone=payload.phone,
            patient_type=payload.patient_type,
            email=payload.email,
        )

    def update_patient(self, patient_id: str, payload: PatientUpdate) -> PatientResponse:
        """Update an existing patient record without altering Patient_ID."""
        target = patient_id.strip().lower()
        for row_number, existing in self._read_rows_with_indices():
            if existing.patient_id.lower() == target:
                updated = PatientResponse(
                    patient_id=existing.patient_id,
                    name=payload.name if payload.name is not None else existing.name,
                    phone=payload.phone if payload.phone is not None else existing.phone,
                    patient_type=(
                        payload.patient_type
                        if payload.patient_type is not None
                        else existing.patient_type
                    ),
                    email=payload.email if payload.email is not None else existing.email,
                )
                row_values = [
                    updated.patient_id,
                    updated.name,
                    updated.phone,
                    updated.patient_type,
                    updated.email,
                ]
                self._sheets.update_row(self._sheet_name, row_number, row_values)
                return updated

        raise NotFoundError(f"Patient '{patient_id}' not found.", error_code="PATIENT_NOT_FOUND")
