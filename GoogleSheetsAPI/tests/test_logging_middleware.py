"""Tests for API request/response JSONL logging middleware."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.logging_middleware import APILoggingMiddleware


def test_api_logging_middleware_records_request_and_response(tmp_path: Path) -> None:
    log_path = tmp_path / "api_requests.log"
    app = FastAPI()
    app.add_middleware(APILoggingMiddleware, log_file=str(log_path), enabled=True)

    @app.post("/echo")
    def echo(payload: dict[str, str]) -> dict[str, str]:
        return {"received": payload["name"], "status": "ok"}

    client = TestClient(app)
    resp = client.post("/echo?source=voice", json={"name": "Aarav"})

    assert resp.status_code == 200
    assert resp.json() == {"received": "Aarav", "status": "ok"}
    assert log_path.exists()

    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["method"] == "POST"
    assert record["path"] == "/echo"
    assert record["query"] == "source=voice"
    assert record["status_code"] == 200
    assert record["request"] == {"name": "Aarav"}
    assert record["response"] == {"received": "Aarav", "status": "ok"}
    assert isinstance(record["duration_ms"], float)


def test_api_logging_middleware_skips_when_disabled(tmp_path: Path) -> None:
    log_path = tmp_path / "api_requests.log"
    app = FastAPI()
    app.add_middleware(APILoggingMiddleware, log_file=str(log_path), enabled=False)

    @app.get("/ping")
    def ping() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(app)
    resp = client.get("/ping")

    assert resp.status_code == 200
    assert not log_path.exists()

