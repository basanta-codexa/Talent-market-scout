"""Adzuna jobs API client, exposed to the model as a LangChain ``@tool``.

The assessment requires the jobs API to be a real tool the model can choose to
call. The low-level helpers (``_search``, ``_normalize``) are kept separate from
the tool so they can be tested with a mocked HTTP transport and no API key.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
from langchain_core.tools import tool

from talent_scout.settings import get_settings

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api/jobs"

# Adzuna reports salary figures in the local currency of the country endpoint.
CURRENCY_BY_COUNTRY: dict[str, str] = {
    "in": "INR",
    "gb": "GBP",
    "us": "USD",
    "au": "AUD",
    "ca": "CAD",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
    "at": "EUR",
    "be": "EUR",
    "es": "EUR",
    "it": "EUR",
    "nz": "NZD",
    "sg": "SGD",
    "br": "BRL",
    "ch": "CHF",
    "pl": "PLN",
    "za": "ZAR",
    "mx": "MXN",
}


def _parse_created(value: Any) -> str | None:
    """Adzuna returns an ISO timestamp; normalise it to an ISO date."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


def _normalize(raw: dict, country: str) -> dict:
    """Map one raw Adzuna result onto our ``Posting`` fields."""
    salary_min = raw.get("salary_min")
    salary_max = raw.get("salary_max")
    has_salary = salary_min is not None or salary_max is not None
    return {
        "id": str(raw.get("id")),
        "title": raw.get("title") or "",
        "company": (raw.get("company") or {}).get("display_name"),
        "location": (raw.get("location") or {}).get("display_name"),
        "description": raw.get("description"),
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": CURRENCY_BY_COUNTRY.get(country.lower()),
        # Adzuna salaries are annualised unless stated otherwise.
        "salary_period": "year" if has_salary else "unknown",
        "created": _parse_created(raw.get("created")),
        "url": raw.get("redirect_url"),
        "source": "adzuna",
    }


def _search(
    *,
    app_id: str,
    app_key: str,
    country: str,
    query: str,
    location: str,
    results_per_page: int = 50,
    max_days_old: int = 30,
    page: int = 1,
    client: httpx.Client | None = None,
) -> list[dict]:
    """Query one page of Adzuna results and return normalised postings."""
    url = f"{ADZUNA_BASE_URL}/{country.lower()}/search/{page}"
    params = {
        "app_id": app_id,
        "app_key": app_key,
        "what": query,
        "where": location,
        "results_per_page": max(1, min(results_per_page, 50)),
        "max_days_old": max_days_old,
        "content-type": "application/json",
        "sort_by": "date",
    }

    owns_client = client is None
    client = client or httpx.Client(timeout=15.0)
    try:
        response = client.get(url, params=params)
        response.raise_for_status()
        payload = response.json()
    finally:
        if owns_client:
            client.close()

    return [_normalize(item, country) for item in payload.get("results", [])]


@tool
def search_jobs(
    query: str,
    location: str,
    results_per_page: int = 50,
    max_days_old: int = 30,
    page: int = 1,
) -> list[dict]:
    """Search real job postings on Adzuna.

    Args:
        query: Job title or keywords to search for, e.g. "Data Analyst".
        location: Where to search, e.g. "Bangalore".
        results_per_page: How many postings to return (1-50).
        max_days_old: Only include postings newer than this many days.
        page: Result page to fetch (1-based).

    Returns:
        A list of normalised postings (title, company, location, salary, ...).
    """
    settings = get_settings()
    if not settings.adzuna_configured:
        raise RuntimeError(
            "Adzuna credentials missing. Set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env."
        )
    return _search(
        app_id=settings.adzuna_app_id,
        app_key=settings.adzuna_app_key,
        country=settings.adzuna_country,
        query=query,
        location=location,
        results_per_page=results_per_page,
        max_days_old=max_days_old,
        page=page,
    )
