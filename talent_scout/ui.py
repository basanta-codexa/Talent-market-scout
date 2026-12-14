"""Framework-free helpers shared by the Streamlit app and its tests.

The web UI is a thin presentation layer: it starts the same compiled graph, reads
the same ``interrupt()`` payloads and resumes with the same ``Command`` values as
the CLI. Everything that can be tested without a browser lives here.
"""

from __future__ import annotations

import re
from typing import Any

from talent_scout.models import SearchPlan

_CURRENCY = re.compile(r"[A-Z]{3}")


def current_interrupt(state: dict[str, Any]) -> dict[str, Any] | None:
    """Return the value of the pending interrupt, or ``None`` when finished."""
    interrupts = state.get("__interrupt__") or []
    if not interrupts:
        return None
    return dict(interrupts[0].value)


def parse_variants(text: str) -> list[str]:
    """Split a ``;``-separated title list, dropping blanks and duplicates."""
    seen: set[str] = set()
    variants: list[str] = []
    for part in (text or "").split(";"):
        variant = " ".join(part.split())
        key = variant.lower()
        if variant and key not in seen:
            seen.add(key)
            variants.append(variant)
    return variants


def normalize_currency(text: str | None) -> str | None:
    """Normalise an optional ISO currency code, raising on malformed input."""
    value = (text or "").strip().upper()
    if not value:
        return None
    if not _CURRENCY.fullmatch(value):
        raise ValueError("Currency must be a three-letter ISO code, e.g. INR or USD.")
    return value


def edit_plan(
    original: SearchPlan,
    *,
    variants: str,
    location: str,
    days_back: int,
    target_postings: int,
    currency: str | None,
) -> SearchPlan:
    """Build an edited plan, keeping the original value for blank fields."""
    titles = parse_variants(variants)
    return SearchPlan(
        title_variants=titles or original.title_variants,
        location=location.strip() or original.location,
        days_back=int(days_back),
        target_postings=int(target_postings),
        currency=normalize_currency(currency),
    )


def plan_decision(original: SearchPlan, edited: SearchPlan | None) -> dict[str, Any]:
    """Build the resume value for the plan-approval pause.

    An unchanged plan is a plain approval; any edit is sent as a replacement
    plan, which the node validates again before using it.
    """
    if edited is None or edited == original:
        return {"approved": True}
    return {"approved": False, "search_plan": edited.model_dump(mode="json")}
