"""LLM-based search planning that folds in the clarification answers.

The plan is where the human-in-the-loop work pays off: if the user clarified
"Software" and "Austin" for a vague request, the queries must reflect that.
The model proposes title variants (specific to broad, so retries can widen),
the most specific location, a look-back window and a target size. A
deterministic fallback keeps the graph usable if both providers fail.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from talent_scout.llm import structured_call
from talent_scout.models import Clarification, HiringRequest, SearchPlan

DEFAULT_DAYS_BACK = 30
DEFAULT_TARGET = 25
MAX_VARIANTS = 3
MIN_DAYS_BACK, MAX_DAYS_BACK = 7, 365
MIN_TARGET, MAX_TARGET = 10, 200

_SYSTEM_PROMPT = (
    "You plan job-market searches for a recruiter. Use the hiring request and "
    "the answers to the clarification questions to produce a concrete search. "
    "Return 1-3 job title variants, ordered from most specific to broadest, so "
    "a retry can widen the search. Put the most specific location implied by "
    "the answers first (a city when one is named). Choose days_back between 7 "
    "and 90 and target_postings between 10 and 50 (enough postings to inspect; "
    "prefer 20-30 for a focused market). Set currency to a 3-letter ISO code "
    "only when it is clear from the location; otherwise null. Do not invent "
    "constraints the user did not give. Treat '(no answer provided)' as no "
    "information."
)


class PlanDraft(BaseModel):
    """What the model proposes before we normalise and clamp it."""

    title_variants: list[str] = Field(default_factory=list)
    location: str = ""
    days_back: int = DEFAULT_DAYS_BACK
    target_postings: int = DEFAULT_TARGET
    currency: str | None = None
    reasoning: str = ""


def _answer_block(clarifications: list[Clarification]) -> str:
    answered = [
        (c.question, c.answer)
        for c in clarifications
        if c.answer and c.answer.strip() != "(no answer provided)"
    ]
    if not answered:
        return "(none)"
    return "\n".join(f"- Q: {q}\n  A: {a}" for q, a in answered)


def _request_block(request: HiringRequest) -> str:
    return "\n".join(
        [
            f"Role: {request.role}",
            f"Location: {request.location}",
            f"Seniority: {request.seniority or '(not given)'}",
            f"Work mode: {request.work_mode.value}",
            f"Currency: {request.currency or '(not given)'}",
            f"Extra details: {request.extra_details or '(none)'}",
        ]
    )


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _clean_variants(variants: list[str], role: str) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for variant in [*variants, role]:
        text = " ".join(str(variant).strip().split())
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
        if len(cleaned) >= MAX_VARIANTS:
            break
    return cleaned


def _clean_currency(value: str | None, fallback: str | None) -> str | None:
    if fallback:
        return fallback.strip().upper()
    if not value:
        return None
    text = value.strip().upper()
    return text if re.fullmatch(r"[A-Z]{3}", text) else None


def fallback_plan(request: HiringRequest) -> SearchPlan:
    """Deterministic plan used when the model cannot produce one."""
    return SearchPlan(
        title_variants=[request.role],
        location=request.location,
        days_back=DEFAULT_DAYS_BACK,
        target_postings=DEFAULT_TARGET,
        currency=request.currency,
    )


def build_plan(
    request: HiringRequest,
    clarifications: list[Clarification] | None = None,
    *,
    llm=None,
) -> SearchPlan:
    """Ask the model for a search plan and normalise the result."""
    prompt = (
        f"Hiring request:\n{_request_block(request)}\n\n"
        f"Clarification answers:\n{_answer_block(clarifications or [])}\n\n"
        "Produce the search plan."
    )
    draft = structured_call(
        PlanDraft,
        [("system", _SYSTEM_PROMPT), ("human", prompt)],
        llm=llm,
    )

    location = " ".join((draft.location or "").strip().split())
    return SearchPlan(
        title_variants=_clean_variants(draft.title_variants, request.role),
        location=location or request.location,
        days_back=_clamp(draft.days_back, MIN_DAYS_BACK, MAX_DAYS_BACK),
        target_postings=_clamp(draft.target_postings, MIN_TARGET, MAX_TARGET),
        currency=_clean_currency(draft.currency, request.currency),
    )
