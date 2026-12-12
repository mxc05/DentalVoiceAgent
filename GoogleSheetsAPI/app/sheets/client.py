"""Google Sheets API client with read-only Phase 1 safeguard and prepared write operations."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.core.config import Settings
from app.core.exceptions import SheetsConnectionError, SheetsReadOnlyError

READONLY_SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
READWRITE_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def quote_sheet_name(sheet_name: str) -> str:
    """Safely quote worksheet names containing spaces or special characters for A1 notation."""
    escaped = sheet_name.replace("'", "''")
    return f"'{escaped}'"


class SheetsClientProtocol(Protocol):
    """Protocol implemented by both GoogleSheetsClient and test doubles."""

    @property
    def read_only(self) -> bool: ...

    def ping(self) -> dict[str, Any]: ...

    def get_worksheet_names(self) -> list[str]: ...

    def get_sheet_values(self, sheet_name: str, cell_range: str = "A:ZZ") -> list[list[str]]: ...

    def append_row(self, sheet_name: str, values: list[Any]) -> dict[str, Any]: ...

    def update_row(
        self,
        sheet_name: str,
        row_number: int,
        values: list[Any],
        start_col: str = "A",
    ) -> dict[str, Any]: ...

    def create_worksheet(self, title: str, rows: int = 1000, cols: int = 10) -> dict[str, Any]: ...

    def batch_update_values(self, sheet_name: str, values: list[list[Any]]) -> dict[str, Any]: ...


class GoogleSheetsClient:
    """Wrapper around Google Sheets v4 API using a service account."""

    def __init__(
        self,
        credentials_path: str,
        spreadsheet_id: str,
        read_only: bool = True,
    ) -> None:
        self._credentials_path = credentials_path
        self._spreadsheet_id = spreadsheet_id
        self._read_only = read_only
        self._service: Any | None = None

    @classmethod
    def from_settings(cls, settings: Settings, read_only_override: bool | None = None) -> "GoogleSheetsClient":
        """Construct client from application settings."""
        read_only = settings.sheets_read_only if read_only_override is None else read_only_override
        return cls(
            credentials_path=settings.google_application_credentials,
            spreadsheet_id=settings.spreadsheet_id,
            read_only=read_only,
        )

    @property
    def read_only(self) -> bool:
        return self._read_only

    def _ensure_configured(self) -> None:
        if not self._spreadsheet_id:
            raise SheetsConnectionError("SPREADSHEET_ID is not configured.")
        if not self._credentials_path:
            raise SheetsConnectionError("GOOGLE_APPLICATION_CREDENTIALS is not configured.")
        if not Path(self._credentials_path).is_file():
            raise SheetsConnectionError(
                f"Service account credentials file not found at: {self._credentials_path}"
            )

    def _get_service(self) -> Any:
        if self._service is not None:
            return self._service

        self._ensure_configured()
        scopes = READONLY_SCOPES if self._read_only else READWRITE_SCOPES
        try:
            creds = Credentials.from_service_account_file(self._credentials_path, scopes=scopes)
            self._service = build("sheets", "v4", credentials=creds, cache_discovery=False)
            return self._service
        except Exception as exc:
            raise SheetsConnectionError(f"Failed to initialize Google Sheets client: {exc}") from exc

    def _assert_writable(self) -> None:
        if self._read_only:
            raise SheetsReadOnlyError()

    def ping(self) -> dict[str, Any]:
        """Verify connectivity and return spreadsheet metadata."""
        service = self._get_service()
        try:
            result = (
                service.spreadsheets()
                .get(
                    spreadsheetId=self._spreadsheet_id,
                    fields="spreadsheetId,properties.title,sheets.properties.title",
                )
                .execute()
            )
            return {
                "spreadsheet_id": result.get("spreadsheetId"),
                "title": result.get("properties", {}).get("title"),
                "worksheets": [
                    s.get("properties", {}).get("title") for s in result.get("sheets", [])
                ],
            }
        except HttpError as exc:
            raise SheetsConnectionError(f"Google Sheets API error during ping: {exc}") from exc

    def get_worksheet_names(self) -> list[str]:
        """Return exact titles of all worksheets in the spreadsheet."""
        meta = self.ping()
        return [name for name in meta.get("worksheets", []) if name]

    def get_sheet_values(self, sheet_name: str, cell_range: str = "A:ZZ") -> list[list[str]]:
        """Read values from a worksheet range as a 2D list of strings."""
        service = self._get_service()
        a1_range = f"{quote_sheet_name(sheet_name)}!{cell_range}"
        try:
            response = (
                service.spreadsheets()
                .values()
                .get(spreadsheetId=self._spreadsheet_id, range=a1_range)
                .execute()
            )
            raw_rows: list[list[Any]] = response.get("values", [])
            return [[str(cell) for cell in row] for row in raw_rows]
        except HttpError as exc:
            raise SheetsConnectionError(
                f"Failed to read worksheet '{sheet_name}': {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Prepared write operations (blocked when read_only=True in Phase 1)
    # ------------------------------------------------------------------

    def append_row(self, sheet_name: str, values: list[Any]) -> dict[str, Any]:
        """Append a single row to the end of a worksheet."""
        self._assert_writable()
        service = self._get_service()
        a1_range = f"{quote_sheet_name(sheet_name)}!A1"
        try:
            return (
                service.spreadsheets()
                .values()
                .append(
                    spreadsheetId=self._spreadsheet_id,
                    range=a1_range,
                    valueInputOption="USER_ENTERED",
                    insertDataOption="INSERT_ROWS",
                    body={"values": [values]},
                )
                .execute()
            )
        except HttpError as exc:
            raise SheetsConnectionError(
                f"Failed to append row to '{sheet_name}': {exc}"
            ) from exc

    def update_row(
        self,
        sheet_name: str,
        row_number: int,
        values: list[Any],
        start_col: str = "A",
    ) -> dict[str, Any]:
        """Update a specific 1-indexed row in a worksheet."""
        self._assert_writable()
        if row_number < 2:
            raise ValueError("Refusing to overwrite header row (row_number must be >= 2).")
        service = self._get_service()
        a1_range = f"{quote_sheet_name(sheet_name)}!{start_col}{row_number}"
        try:
            return (
                service.spreadsheets()
                .values()
                .update(
                    spreadsheetId=self._spreadsheet_id,
                    range=a1_range,
                    valueInputOption="USER_ENTERED",
                    body={"values": [values]},
                )
                .execute()
            )
        except HttpError as exc:
            raise SheetsConnectionError(
                f"Failed to update row {row_number} in '{sheet_name}': {exc}"
            ) from exc

    def create_worksheet(self, title: str, rows: int = 1000, cols: int = 10) -> dict[str, Any]:
        """Create a new worksheet tab (used only by migration script with --apply)."""
        self._assert_writable()
        service = self._get_service()
        try:
            return (
                service.spreadsheets()
                .batchUpdate(
                    spreadsheetId=self._spreadsheet_id,
                    body={
                        "requests": [
                            {
                                "addSheet": {
                                    "properties": {
                                        "title": title,
                                        "gridProperties": {
                                            "rowCount": rows,
                                            "columnCount": cols,
                                        },
                                    }
                                }
                            }
                        ]
                    },
                )
                .execute()
            )
        except HttpError as exc:
            raise SheetsConnectionError(
                f"Failed to create worksheet '{title}': {exc}"
            ) from exc

    def batch_update_values(self, sheet_name: str, values: list[list[Any]]) -> dict[str, Any]:
        """Write a 2D block of values starting at A1 of the target worksheet."""
        self._assert_writable()
        service = self._get_service()
        a1_range = f"{quote_sheet_name(sheet_name)}!A1"
        try:
            return (
                service.spreadsheets()
                .values()
                .update(
                    spreadsheetId=self._spreadsheet_id,
                    range=a1_range,
                    valueInputOption="USER_ENTERED",
                    body={"values": values},
                )
                .execute()
            )
        except HttpError as exc:
            raise SheetsConnectionError(
                f"Failed to write values to '{sheet_name}': {exc}"
            ) from exc
