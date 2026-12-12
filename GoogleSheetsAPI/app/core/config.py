"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the Dental Clinic Voice Agent backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="Dental Clinic Voice Agent Backend")
    app_env: str = Field(default="development")

    # Security
    agent_api_key: str = Field(default="", alias="AGENT_API_KEY")

    # Google Sheets
    google_application_credentials: str = Field(
        default="", alias="GOOGLE_APPLICATION_CREDENTIALS"
    )
    spreadsheet_id: str = Field(default="", alias="SPREADSHEET_ID")

    # Exact worksheet names
    patient_sheet_name: str = Field(default="Patient db", alias="PATIENT_SHEET_NAME")
    appointments_sheet_name: str = Field(
        default="Appointments", alias="APPOINTMENTS_SHEET_NAME"
    )
    availability_sheet_name: str = Field(
        default="Doctor Available Slot", alias="AVAILABILITY_SHEET_NAME"
    )

    # Phase 1 safety: read-only by default so existing sheets are never modified unintentionally
    sheets_read_only: bool = Field(default=True, alias="SHEETS_READ_ONLY")

    # Scheduling rules
    slot_duration_minutes: int = Field(default=30, alias="SLOT_DURATION_MINUTES")

    # Email / SMTP Configuration
    email_enabled: bool = Field(default=False, alias="EMAIL_ENABLED")
    smtp_host: str = Field(default="smtp.gmail.com", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_username: str = Field(default="", alias="SMTP_USERNAME")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")
    smtp_use_ssl: bool = Field(default=False, alias="SMTP_USE_SSL")
    email_from: str = Field(default="", alias="EMAIL_FROM")
    email_from_name: str = Field(default="Dental Clinic", alias="EMAIL_FROM_NAME")

    # API Request/Response Logging
    api_log_enabled: bool = Field(default=True, alias="API_LOG_ENABLED")
    api_log_file: str = Field(default="logs/api_requests.log", alias="API_LOG_FILE")


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
