"""Patient management endpoints."""

from fastapi import APIRouter, Depends, Query, status

from app.core.security import verify_agent_api_key
from app.dependencies import get_patient_service
from app.models.patient import PatientCreate, PatientResponse, PatientUpdate
from app.services.patient_service import PatientService

router = APIRouter(
    prefix="/patients",
    tags=["Patients"],
    dependencies=[Depends(verify_agent_api_key)],
)


@router.get("", response_model=list[PatientResponse])
def list_patients(
    phone: str | None = Query(default=None, description="Filter by phone digits"),
    name: str | None = Query(default=None, description="Filter by partial patient name"),
    email: str | None = Query(default=None, description="Filter by exact email"),
    service: PatientService = Depends(get_patient_service),
) -> list[PatientResponse]:
    """List patients from 'Patient db' with optional filters."""
    return service.list_patients(phone=phone, name=name, email=email)


@router.get("/{patient_id}", response_model=PatientResponse)
def get_patient(
    patient_id: str,
    service: PatientService = Depends(get_patient_service),
) -> PatientResponse:
    """Retrieve a single patient by Patient_ID."""
    return service.get_patient(patient_id)


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
def create_patient(
    payload: PatientCreate,
    service: PatientService = Depends(get_patient_service),
) -> PatientResponse:
    """Create a new patient record."""
    return service.create_patient(payload)


@router.patch("/{patient_id}", response_model=PatientResponse)
def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    service: PatientService = Depends(get_patient_service),
) -> PatientResponse:
    """Update an existing patient record."""
    return service.update_patient(patient_id, payload)
