"""Tests for the Adzuna tool, using a mocked HTTP transport (no API key needed)."""

from __future__ import annotations

import httpx
import pytest

from talent_scout.tools.jobs_api import _normalize, _search


def _mock_client(payload: dict, captured: dict | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured["url"] = str(request.url)
        return httpx.Response(200, json=payload)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_normalize_maps_adzuna_fields_to_posting() -> None:
    raw = {
        "id": 123,
        "title": "Data Analyst",
        "company": {"display_name": "Acme"},
        "location": {"display_name": "Bangalore, India"},
        "description": "desc",
        "salary_min": 800000,
        "salary_max": 1200000,
        "created": "2026-12-01T10:00:00Z",
        "redirect_url": "https://example.com/job/123",
    }
    out = _normalize(raw, "in")

    assert out["id"] == "123"
    assert out["company"] == "Acme"
    assert out["location"] == "Bangalore, India"
    assert out["salary_currency"] == "INR"
    assert out["salary_period"] == "year"
    assert out["created"] == "2026-12-01"
    assert out["url"] == "https://example.com/job/123"
    assert out["source"] == "adzuna"


def test_normalize_without_salary_or_created() -> None:
    out = _normalize({"id": 1, "title": "X"}, "gb")

    assert out["salary_period"] == "unknown"
    assert out["salary_currency"] == "GBP"
    assert out["salary_min"] is None
    assert out["created"] is None


def test_search_builds_request_and_parses_results() -> None:
    payload = {
        "count": 1,
        "results": [{"id": 1, "title": "Data Analyst", "salary_min": 100}],
    }
    captured: dict = {}
    client = _mock_client(payload, captured)
    try:
        results = _search(
            app_id="id",
            app_key="key",
            country="in",
            query="Data Analyst",
            location="Bangalore",
            client=client,
        )
    finally:
        client.close()

    assert len(results) == 1
    assert results[0]["title"] == "Data Analyst"
    assert "/in/search/1" in captured["url"]
    assert "app_id=id" in captured["url"]
    assert "results_per_page=50" in captured["url"]


def test_search_raises_on_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(httpx.HTTPStatusError):
        _search(
            app_id="id",
            app_key="key",
            country="in",
            query="q",
            location="l",
            client=client,
        )
    client.close()


def test_results_per_page_is_clamped_to_50() -> None:
    captured: dict = {}
    client = _mock_client({"results": []}, captured)
    try:
        _search(
            app_id="id",
            app_key="key",
            country="in",
            query="q",
            location="l",
            results_per_page=999,
            client=client,
        )
    finally:
        client.close()
    assert "results_per_page=50" in captured["url"]
