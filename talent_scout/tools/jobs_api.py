"""Adzuna jobs API client, exposed to the model as a LangChain ``@tool``.

The assessment requires the jobs API to be a real tool the model can choose to
call. The low-level helpers (``_search``, ``_normalize``) are kept separate from
the tool so they can be tested with a mocked HTTP transport and no API key.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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

# Adzuna is queried per country endpoint, so the location text decides which
# one to use. Only distinctive place names are listed; ambiguous short codes
# (e.g. "IN" for Indiana) are deliberately avoided.
_COUNTRY_HINTS: dict[str, tuple[str, ...]] = {
    "us": (
        "united states", "usa", "u s a", "texas", "california", "new york",
        "florida", "illinois", "massachusetts", "colorado", "arizona",
        "north carolina", "new jersey", "pennsylvania", "ohio", "michigan",
        "oregon", "tennessee", "virginia", "maryland", "minnesota",
        "missouri", "wisconsin", "alabama", "louisiana", "kentucky",
        "oklahoma", "connecticut", "utah", "nevada", "iowa", "arkansas",
        "mississippi", "kansas", "new mexico", "nebraska", "idaho", "hawaii",
        "new hampshire", "maine", "montana", "rhode island", "delaware",
        "south dakota", "north dakota", "alaska", "vermont", "wyoming",
        "washington", "georgia", "austin", "dallas", "houston",
        "san antonio", "new york city", "nyc", "san francisco", "seattle",
        "boston", "chicago", "los angeles", "atlanta", "denver", "miami",
        "phoenix", "philadelphia", "san diego", "san jose", "detroit",
        "minneapolis", "portland", "salt lake city", "nashville",
    ),
    "gb": (
        "united kingdom", "uk", "england", "scotland", "wales",
        "northern ireland", "london", "manchester", "leeds", "glasgow",
        "edinburgh", "bristol", "liverpool", "sheffield", "newcastle",
        "cardiff", "belfast",
    ),
    "ca": (
        "canada", "toronto", "vancouver", "montreal", "calgary", "ottawa",
        "edmonton", "quebec", "winnipeg",
    ),
    "au": (
        "australia", "sydney", "melbourne", "brisbane", "perth", "adelaide",
        "canberra", "hobart", "darwin",
    ),
    "de": (
        "germany", "berlin", "munich", "frankfurt", "hamburg", "cologne",
        "stuttgart",
    ),
    "fr": ("france", "paris", "lyon", "marseille", "toulouse"),
    "nl": (
        "netherlands", "amsterdam", "rotterdam", "utrecht", "the hague",
        "eindhoven",
    ),
    "sg": ("singapore",),
    "nz": ("new zealand", "auckland", "wellington", "christchurch"),
    "in": (
        "india", "bangalore", "bengaluru", "mumbai", "delhi", "new delhi",
        "gurgaon", "gurugram", "noida", "hyderabad", "pune", "chennai",
        "kolkata", "ahmedabad", "jaipur", "kochi", "coimbatore", "chandigarh",
        "indore", "lucknow",
    ),
}


def infer_country(location: str, default: str = "in") -> str:
    """Infer an Adzuna country code from a free-text location."""
    words = " ".join(re.findall(r"[a-z]+", (location or "").lower()))
    haystack = f" {words} "
    for country, hints in _COUNTRY_HINTS.items():
        if any(f" {hint} " in haystack for hint in hints):
            return country
    return default.strip().lower()


def resolve_country(
    location: str, requested: str | None, default: str = "in"
) -> str:
    """Use a valid 2-letter request, otherwise infer from the location."""
    candidate = (requested or "").strip()
    if re.fullmatch(r"[A-Za-z]{2}", candidate):
        return candidate.lower()
    return infer_country(location, default)


def _parse_created(value: Any) -> str | None:
    """Adzuna returns an ISO timestamp; normalise it to an ISO date."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


def _parse_predicted(value: Any) -> bool | None:
    """Normalise Adzuna's ``salary_is_predicted`` flag to a bool.

    Adzuna sends ``"1"``/``"0"`` strings, but booleans and numbers are accepted
    too so tests and older payloads behave the same way. ``None`` means the
    source did not say; callers treat that as an advertised salary.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes"}:
        return True
    if text in {"0", "false", "no"}:
        return False
    return None


def _clean_url(value: Any) -> str | None:
    """Return the posting URL without tracking parameters.

    Adzuna appends ``utm_*`` parameters that embed our app id. The posting ID
    and path already identify the advert, so the tracking suffix is dropped
    before the URL can end up in a published sample.
    """
    if not value:
        return None
    parts = urlsplit(str(value))
    if not parts.query:
        return str(value)
    kept = [
        (key, item)
        for key, item in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
    ]
    return urlunsplit(parts._replace(query=urlencode(kept)))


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
        "salary_is_predicted": (
            _parse_predicted(raw.get("salary_is_predicted")) if has_salary else None
        ),
        "created": _parse_created(raw.get("created")),
        "url": _clean_url(raw.get("redirect_url")),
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
        try:
            response = client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            # Never let the request URL (which carries app_id/app_key) reach an
            # error message that could be stored in a sample or a report.
            raise RuntimeError(
                f"Adzuna returned HTTP {exc.response.status_code} for {url}"
            ) from None
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"Adzuna request failed ({type(exc).__name__}) for {url}"
            ) from None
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
    country: str | None = None,
) -> list[dict]:
    """Search real job postings on Adzuna.

    Args:
        query: Job title or keywords to search for, e.g. "Data Analyst".
        location: Where to search, e.g. "Bangalore" or "Austin, TX".
        results_per_page: How many postings to return (1-50).
        max_days_old: Only include postings newer than this many days.
        page: Result page to fetch (1-based).
        country: Optional two-letter Adzuna country code. Inferred from the
            location when omitted or invalid.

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
        country=resolve_country(
            location, country, default=settings.adzuna_country
        ),
        query=query,
        location=location,
        results_per_page=results_per_page,
        max_days_old=max_days_old,
        page=page,
    )
