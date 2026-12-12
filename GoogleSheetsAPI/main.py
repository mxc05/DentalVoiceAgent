"""FastAPI application entrypoint for the Dental Clinic Voice Agent backend."""

from fastapi import FastAPI

from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging_middleware import APILoggingMiddleware
from app.routes import appointments, availability, health, patients


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Phase 1 operational backend for a dental clinic voice agent "
            "integrating Sarvam AI and Google Sheets."
        ),
    )

    register_exception_handlers(app)
    app.add_middleware(
        APILoggingMiddleware,
        log_file=settings.api_log_file,
        enabled=settings.api_log_enabled,
    )

    app.include_router(health.router)
    app.include_router(patients.router)
    app.include_router(availability.router)
    app.include_router(appointments.router)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
