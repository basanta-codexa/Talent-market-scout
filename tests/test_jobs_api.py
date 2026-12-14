"""Tests for the Adzuna tool, using a mocked HTTP transport (no API key needed)."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from talent_scout.tools import jobs_api
from talent_scout.tools.jobs_api import (
    _normalize,
    _search,
    infer_country,
    resolve_country,
    search_jobs,
)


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
        "salary_is_predicted": "0",
        "created": "2026-12-01T10:00:00Z",
        "redirect_url": "https://example.com/job/123",
    }
    out = _normalize(raw, "in")

    assert out["id"] == "123"
    assert out["company"] == "Acme"
    assert out["location"] == "Bangalore, India"
    assert out["salary_currency"] == "INR"
    assert out["salary_period"] == "year"
    assert out["salary_is_predicted"] is False
    assert out["created"] == "2026-12-01"
    assert out["url"] == "https://example.com/job/123"
    assert out["source"] == "adzuna"


def test_normalize_without_salary_or_created() -> None:
    out = _normalize({"id": 1, "title": "X"}, "gb")

    assert out["salary_period"] == "unknown"
    assert out["salary_currency"] == "GBP"
    assert out["salary_min"] is None
    assert out["salary_is_predicted"] is None
    assert out["created"] is None


def test_normalize_strips_tracking_parameters_from_urls() -> None:
    out = _normalize(
        {
            "id": 123,
            "title": "Data Analyst",
            "redirect_url": (
                "https://example.com/job/123?utm_medium=api&utm_source=appid"
            ),
        },
        "in",
    )

    assert out["url"] == "https://example.com/job/123"
    assert "appid" not in out["url"]


def test_normalize_keeps_meaningful_url_parameters() -> None:
    out = _normalize(
        {
            "id": 123,
            "title": "Data Analyst",
            "redirect_url": "https://example.com/job?id=123&utm_source=appid",
        },
        "in",
    )

    assert out["url"] == "https://example.com/job?id=123"


def test_normalize_preserves_salary_prediction_provenance() -> None:
    def normalize(flag):
        return _normalize(
            {
                "id": 1,
                "title": "X",
                "salary_min": 100_000,
                "salary_is_predicted": flag,
            },
            "in",
        )["salary_is_predicted"]

    assert normalize("1") is True
    assert normalize(1) is True
    assert normalize("0") is False
    assert normalize(0) is False
    assert normalize(None) is None
    assert normalize("unexpected") is None


def test_normalize_drops_prediction_flag_without_salary() -> None:
    out = _normalize({"id": 1, "title": "X", "salary_is_predicted": "1"}, "in")

    assert out["salary_is_predicted"] is None
    assert out["salary_period"] == "unknown"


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
    with pytest.raises(RuntimeError) as excinfo:
        _search(
            app_id="secret-id",
            app_key="secret-key",
            country="in",
            query="q",
            location="l",
            client=client,
        )
    client.close()

    message = str(excinfo.value)
    assert "HTTP 500" in message
    assert "secret-id" not in message
    assert "secret-key" not in message
    assert "app_key" not in message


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


def test_infer_country_from_location() -> None:
    assert infer_country("Austin, TX", default="in") == "us"
    assert infer_country("Texas, United States", default="in") == "us"
    assert infer_country("Bangalore, India", default="gb") == "in"
    assert infer_country("London", default="in") == "gb"
    assert infer_country("Toronto, Canada", default="in") == "ca"
    assert infer_country("Remote", default="in") == "in"


def test_resolve_country_prefers_valid_explicit_code() -> None:
    assert resolve_country("Austin, TX", "gb", default="in") == "gb"
    assert resolve_country("Austin, TX", "Texas", default="in") == "us"
    assert resolve_country("Austin, TX", None, default="in") == "us"


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        adzuna_configured=True,
        adzuna_app_id="id",
        adzuna_app_key="key",
        adzuna_country="in",
    )


def test_search_tool_infers_country_endpoint(monkeypatch) -> None:
    captured: dict = {}

    def fake_search(**kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.setattr(jobs_api, "_search", fake_search)
    monkeypatch.setattr(jobs_api, "get_settings", _settings)

    search_jobs.invoke({"query": "Engineer", "location": "Austin, TX"})

    assert captured["country"] == "us"


def test_search_tool_honours_explicit_country(monkeypatch) -> None:
    captured: dict = {}

    def fake_search(**kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.setattr(jobs_api, "_search", fake_search)
    monkeypatch.setattr(jobs_api, "get_settings", _settings)

    search_jobs.invoke(
        {"query": "Engineer", "location": "Austin, TX", "country": "GB"}
    )

    assert captured["country"] == "gb"
