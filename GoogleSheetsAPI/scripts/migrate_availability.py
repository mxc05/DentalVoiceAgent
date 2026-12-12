"""
Migration script: 'Doctor Available Slot' (matrix) -> 'Availability' (normalized rows).

Default behavior (no --apply):
  - Connects to Google Sheets in READ-ONLY mode.
  - Reads the existing 'Doctor Available Slot' matrix.
  - Converts matrix cells into individual 30-minute slot records.
  - Prints a preview of the proposed 'Availability' worksheet without modifying anything.

With --apply:
  - Preserves 'Doctor Available Slot' untouched.
  - Creates a new 'Availability' worksheet (aborts if 'Availability' already exists).
  - Writes the normalized slot records to 'Availability'.

Usage:
  python -m scripts.migrate_availability
  python -m scripts.migrate_availability --preview-limit 30
  python -m scripts.migrate_availability --apply
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure project root is on sys.path when invoked as a script
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import get_settings
from app.services.availability_service import MatrixSlot, parse_availability_matrix
from app.sheets.client import GoogleSheetsClient

NEW_WORKSHEET_NAME = "Availability"
NEW_HEADERS = [
    "Slot_ID",
    "Date",
    "Start_Time",
    "End_Time",
    "Doctor",
    "Status",
    "Source_Row",
]


def convert_matrix_to_records(slots: list[MatrixSlot]) -> list[list[str]]:
    """Convert parsed MatrixSlot objects into normalized worksheet rows."""
    records: list[list[str]] = []
    for idx, slot in enumerate(slots, start=1):
        slot_id = f"SLOT-{idx:05d}"
        status = "Available" if slot.matrix_available else "Unavailable"
        records.append(
            [
                slot_id,
                slot.date,
                slot.start_time,
                slot.end_time,
                slot.doctor,
                status,
                str(slot.source_row),
            ]
        )
    return records


def print_preview(
    doctors: list[str],
    records: list[list[str]],
    limit: int = 20,
) -> None:
    """Print a human-readable preview of the proposed 'Availability' worksheet."""
    available_count = sum(1 for r in records if r[5] == "Available")
    unavailable_count = len(records) - available_count

    print("=" * 72)
    print("AVAILABILITY MIGRATION PREVIEW (NO CHANGES APPLIED)")
    print("=" * 72)
    print(f"Proposed target worksheet : {NEW_WORKSHEET_NAME}")
    print(f"Doctors detected          : {', '.join(doctors) if doctors else 'None'}")
    print(f"Total slot records        : {len(records)}")
    print(f"  - Available (blank)     : {available_count}")
    print(f"  - Unavailable (NA/text) : {unavailable_count}")
    print("-" * 72)
    print(" | ".join(NEW_HEADERS))
    print("-" * 72)

    for row in records[:limit]:
        print(" | ".join(row))

    if len(records) > limit:
        print(f"... ({len(records) - limit} more rows omitted; use --preview-limit to show more)")
    print("=" * 72)


def run_migration(apply: bool = False, preview_limit: int = 20) -> int:
    """Execute migration preview or apply changes when --apply is set."""
    settings = get_settings()

    # Always read in read-only mode first; only switch to read-write if --apply is passed.
    client = GoogleSheetsClient.from_settings(settings, read_only_override=not apply)

    raw_matrix = client.get_sheet_values(settings.availability_sheet_name)
    doctors, matrix_slots = parse_availability_matrix(
        raw_matrix,
        slot_duration_minutes=settings.slot_duration_minutes,
    )
    records = convert_matrix_to_records(matrix_slots)

    print_preview(doctors=doctors, records=records, limit=preview_limit)

    if not apply:
        print("\nDry run complete. Re-run with --apply to create the 'Availability' worksheet.")
        return 0

    existing_tabs = client.get_worksheet_names()
    if NEW_WORKSHEET_NAME in existing_tabs:
        print(
            f"\nABORTED: Worksheet '{NEW_WORKSHEET_NAME}' already exists. "
            "No changes were made.",
            file=sys.stderr,
        )
        return 1

    total_rows = max(len(records) + 1, 100)
    client.create_worksheet(title=NEW_WORKSHEET_NAME, rows=total_rows, cols=len(NEW_HEADERS))
    client.batch_update_values(NEW_WORKSHEET_NAME, [NEW_HEADERS, *records])
    print(
        f"\nSUCCESS: Created '{NEW_WORKSHEET_NAME}' with {len(records)} slot records. "
        f"Original '{settings.availability_sheet_name}' worksheet was preserved untouched."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Preview or apply migration from 'Doctor Available Slot' matrix to 'Availability'."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually create and populate the 'Availability' worksheet in Google Sheets.",
    )
    parser.add_argument(
        "--preview-limit",
        type=int,
        default=20,
        help="Number of sample rows to print in the preview (default: 20).",
    )
    args = parser.parse_args()
    return run_migration(apply=args.apply, preview_limit=args.preview_limit)


if __name__ == "__main__":
    raise SystemExit(main())
