"""API key authentication for agent-facing endpoints."""

import hmac
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer_scheme = HTTPBearer(auto_error=False)


def verify_agent_api_key(
    header_key: str | None = Security(api_key_header),
    bearer_creds: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> str:
    """Verify the caller's API key via X-API-Key header or Bearer token."""
    expected_key = settings.agent_api_key.strip()
    if not expected_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="AGENT_API_KEY is not configured on the server.",
        )

    provided_key = header_key or (bearer_creds.credentials if bearer_creds else None)
    if not provided_key or not hmac.compare_digest(provided_key.strip(), expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing agent API key.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return provided_key
