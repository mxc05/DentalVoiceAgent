"""HTTP middleware to record API requests and responses as JSON lines."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import time
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

logger = logging.getLogger(__name__)

_MAX_BODY_CHARS = 10_000


def _decode_body(raw: bytes) -> Any:
    if not raw:
        return None
    text = raw.decode("utf-8", errors="replace")
    if len(text) > _MAX_BODY_CHARS:
        return text[:_MAX_BODY_CHARS] + "...(truncated)"
    try:
        return json.loads(text)
    except ValueError:
        return text


class APILoggingMiddleware(BaseHTTPMiddleware):
    """Records each HTTP request and response payload to a JSONL log file."""

    def __init__(self, app: ASGIApp, log_file: str, enabled: bool = True) -> None:
        super().__init__(app)
        self._log_path = Path(log_file)
        self._enabled = enabled

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not self._enabled:
            return await call_next(request)

        start = time.perf_counter()
        req_bytes = await request.body()

        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)

        resp_chunks: list[bytes] = []
        async for chunk in response.body_iterator:
            resp_chunks.append(chunk)
        resp_bytes = b"".join(resp_chunks)

        self._write_record(
            method=request.method,
            path=request.url.path,
            query=request.url.query,
            status_code=response.status_code,
            duration_ms=duration_ms,
            request_body=_decode_body(req_bytes),
            response_body=_decode_body(resp_bytes),
        )

        headers = dict(response.headers)
        headers.pop("content-length", None)
        return Response(
            content=resp_bytes,
            status_code=response.status_code,
            headers=headers,
            media_type=response.media_type,
        )

    def _write_record(
        self,
        *,
        method: str,
        path: str,
        query: str,
        status_code: int,
        duration_ms: float,
        request_body: Any,
        response_body: Any,
    ) -> None:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "method": method,
            "path": path,
            "query": query or None,
            "status_code": status_code,
            "duration_ms": duration_ms,
            "request": request_body,
            "response": response_body,
        }
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            with self._log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            logger.exception("Failed to write API log entry to %s", self._log_path)

