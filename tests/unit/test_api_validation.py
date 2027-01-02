"""Regression test: a rejected request body must answer 422, never 500.

A ``ValueError`` raised by a schema validator ends up in ``errors()[...]["ctx"]``,
which is not JSON serialisable: the validation handler itself crashed on it.
"""

import httpx
import pytest

from cats.api import main
from cats.core.security import api_key_bearer


async def test_invalid_timestamp_is_422(monkeypatch):
    # Authentication needs Redis and is not what is under test.
    monkeypatch.setitem(main.app.dependency_overrides, api_key_bearer, lambda: None)
    # raise_app_exceptions=False: a crash shows up as the 500 a client would get.
    transport = httpx.ASGITransport(app=main.app, raise_app_exceptions=False)
    body = {"source_id": "test:source", "messages": [{"timestamp": "yesterday", "text": "msg"}]}

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/cats/evaluate", json=body)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "messages", 0, "timestamp"]


@pytest.mark.parametrize(
    "timestamp, context, field",
    [
        ("2026-01-01T08:00:00Z", {"source_type": []}, "context"),
        ("2026-01-01T08:00:00Z", {"source_type": {}}, "context"),
        ("2026-01-01T08:00:00Z", {"url": "http://[abc"}, "context"),
        ("0001-01-01T00:00:00+01:00", None, "timestamp"),
        ("9999-12-31T23:59:59-01:00", None, "timestamp"),
    ],
)
async def test_input_the_pipeline_cannot_process_is_422(monkeypatch, timestamp, context, field):
    monkeypatch.setitem(main.app.dependency_overrides, api_key_bearer, lambda: None)
    transport = httpx.ASGITransport(app=main.app, raise_app_exceptions=False)
    item = {"source_id": "test:source", "messages": [{"timestamp": timestamp, "text": "msg"}], "context": context}

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        single = await client.post("/v1/cats/evaluate", json=item)
        batch = await client.post("/v1/cats/batch", json={"items": [item]})

    for response in (single, batch):
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"][-1] == field
