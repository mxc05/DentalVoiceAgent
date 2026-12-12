"""Domain-specific exceptions and FastAPI exception handlers."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class DomainError(Exception):
    """Base exception for application domain errors."""

    def __init__(
        self,
        detail: str,
        status_code: int = 400,
        error_code: str = "DOMAIN_ERROR",
    ) -> None:
        self.detail = detail
        self.status_code = status_code
        self.error_code = error_code
        super().__init__(detail)


class NotFoundError(DomainError):
    """Raised when a requested resource cannot be found."""

    def __init__(self, detail: str, error_code: str = "NOT_FOUND") -> None:
        super().__init__(detail=detail, status_code=404, error_code=error_code)


class ValidationError(DomainError):
    """Raised when input data fails business validation."""

    def __init__(self, detail: str, error_code: str = "VALIDATION_ERROR") -> None:
        super().__init__(detail=detail, status_code=400, error_code=error_code)


class SlotUnavailableError(DomainError):
    """Raised when a requested slot is marked NA or otherwise unavailable."""

    def __init__(self, detail: str, error_code: str = "SLOT_UNAVAILABLE") -> None:
        super().__init__(detail=detail, status_code=409, error_code=error_code)


class DuplicateBookingError(DomainError):
    """Raised when an active booking already exists for the same doctor and slot."""

    def __init__(self, detail: str, error_code: str = "DUPLICATE_BOOKING") -> None:
        super().__init__(detail=detail, status_code=409, error_code=error_code)


class ConfirmationRequiredError(DomainError):
    """Raised when a booking or reschedule is attempted without explicit patient confirmation."""

    def __init__(
        self,
        detail: str = "Explicit patient confirmation is required before committing a booking.",
        error_code: str = "CONFIRMATION_REQUIRED",
    ) -> None:
        super().__init__(detail=detail, status_code=400, error_code=error_code)


class SheetsReadOnlyError(DomainError):
    """Raised when a write operation is attempted while SHEETS_READ_ONLY is enabled."""

    def __init__(
        self,
        detail: str = (
            "Google Sheets is currently in read-only mode (SHEETS_READ_ONLY=true). "
            "Write operation was validated and prepared but not executed."
        ),
        error_code: str = "SHEETS_READ_ONLY",
    ) -> None:
        super().__init__(detail=detail, status_code=503, error_code=error_code)


class SheetsConnectionError(DomainError):
    """Raised when communicating with Google Sheets fails."""

    def __init__(self, detail: str, error_code: str = "SHEETS_CONNECTION_ERROR") -> None:
        super().__init__(detail=detail, status_code=502, error_code=error_code)


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application."""

    @app.exception_handler(DomainError)
    async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.error_code,
                "detail": exc.detail,
            },
        )
