"""FastAPI dependency providers for Sheets client and domain services."""

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.services.appointment_service import AppointmentService
from app.services.availability_service import AvailabilityService
from app.services.email_service import EmailService, EmailServiceProtocol
from app.services.patient_service import PatientService
from app.sheets.client import GoogleSheetsClient, SheetsClientProtocol


def get_sheets_client(
    settings: Settings = Depends(get_settings),
) -> SheetsClientProtocol:
    """Provide a configured GoogleSheetsClient instance."""
    return GoogleSheetsClient.from_settings(settings)


def get_patient_service(
    sheets_client: SheetsClientProtocol = Depends(get_sheets_client),
    settings: Settings = Depends(get_settings),
) -> PatientService:
    """Provide PatientService."""
    return PatientService(sheets_client=sheets_client, settings=settings)


def get_availability_service(
    sheets_client: SheetsClientProtocol = Depends(get_sheets_client),
    settings: Settings = Depends(get_settings),
) -> AvailabilityService:
    """Provide AvailabilityService."""
    return AvailabilityService(sheets_client=sheets_client, settings=settings)


def get_email_service(
    settings: Settings = Depends(get_settings),
) -> EmailServiceProtocol:
    """Provide EmailService."""
    return EmailService(settings=settings)


def get_appointment_service(
    sheets_client: SheetsClientProtocol = Depends(get_sheets_client),
    settings: Settings = Depends(get_settings),
    patient_service: PatientService = Depends(get_patient_service),
    availability_service: AvailabilityService = Depends(get_availability_service),
    email_service: EmailServiceProtocol = Depends(get_email_service),
) -> AppointmentService:
    """Provide AppointmentService."""
    return AppointmentService(
        sheets_client=sheets_client,
        settings=settings,
        patient_service=patient_service,
        availability_service=availability_service,
        email_service=email_service,
    )
