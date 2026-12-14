"""Deterministic market-analysis helpers (demand + compensation).

These are pure functions over ``Posting`` objects, so they are easy to test and
reason about. Skills extraction needs an LLM and lives in a later step.

Salary handling is deliberately explicit. Postings can quote hourly, daily,
monthly or annual pay, some quote none, and some figures are *predicted* by the
source rather than advertised by the employer. We annualise only advertised
salaries in a single known currency, and report predicted salaries separately so
they never inflate the median or the pay-disclosure share.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from datetime import date, timedelta

from talent_scout.models import (
    CompensationAnalysis,
    DemandAnalysis,
    EmployerCount,
    MarketAnalysis,
    Posting,
    PostingEvidence,
    SalaryObservation,
    SalaryPeriod,
    SkillCount,
)

# How many units of each period fit in a year (standard full-time conventions).
ANNUAL_MULTIPLIER: dict[SalaryPeriod, float] = {
    SalaryPeriod.year: 1.0,
    SalaryPeriod.month: 12.0,
    SalaryPeriod.day: 260.0,  # 5 days * 52 weeks
    SalaryPeriod.hour: 2080.0,  # 40 hours * 52 weeks
}


def _has_salary(posting: Posting) -> bool:
    return posting.salary_min is not None or posting.salary_max is not None


def _is_predicted(posting: Posting) -> bool:
    """A missing ``salary_is_predicted`` flag is treated as advertised pay."""
    return posting.salary_is_predicted is True


def _usable_values(posting: Posting) -> list[float]:
    """Positive, finite salary bounds; an inverted range is rejected."""
    values = [
        float(value)
        for value in (posting.salary_min, posting.salary_max)
        if value is not None and math.isfinite(value) and value > 0
    ]
    if len(values) == 2 and values[0] > values[1]:
        return []
    return values


def annual_salary(posting: Posting, *, target_currency: str | None = None) -> float | None:
    """Annualised salary midpoint for a posting, or ``None`` if unusable.

    Uses the average of the min/max that are present. When ``target_currency``
    is given, the posting must have that exact known currency; unknown
    currencies never enter a known-currency statistic. Predicted salaries are
    filtered by the caller, not here.
    """
    if posting.salary_period not in ANNUAL_MULTIPLIER:
        return None
    if target_currency:
        currency = (posting.salary_currency or "").strip().upper()
        if not currency or currency != target_currency.strip().upper():
            return None

    values = _usable_values(posting)
    if not values:
        return None

    midpoint = sum(values) / len(values)
    return midpoint * ANNUAL_MULTIPLIER[posting.salary_period]


def _quartiles(values: list[float]) -> tuple[float | None, float | None, float | None]:
    """Return (median, p25, p75), handling empty and single-value samples."""
    if not values:
        return None, None, None
    if len(values) == 1:
        single = values[0]
        return single, single, single
    p25, _, p75 = statistics.quantiles(values, n=4, method="inclusive")
    return statistics.median(values), p25, p75


def build_evidence(postings: list[Posting]) -> list[PostingEvidence]:
    """Build the compact evidence register for the deduplicated postings."""
    return [
        PostingEvidence(
            posting_id=posting.id,
            title=posting.title,
            employer=posting.company,
            location=posting.location,
            published_date=posting.created,
            source=posting.source,
            url=posting.url,
            salary_min=posting.salary_min,
            salary_max=posting.salary_max,
            salary_currency=posting.salary_currency,
            salary_period=posting.salary_period,
            salary_is_predicted=posting.salary_is_predicted,
        )
        for posting in postings
    ]


def _resolve_currency(
    postings: list[Posting], target_currency: str | None
) -> str | None:
    """Pick the one currency used for statistics.

    An explicit target wins. Otherwise the most common known ISO code among
    salary-bearing postings is used; postings with no currency never vote and
    never enter the statistics.
    """
    if target_currency and target_currency.strip():
        return target_currency.strip().upper()

    currencies = Counter(
        currency
        for posting in postings
        if _has_salary(posting)
        and (currency := (posting.salary_currency or "").strip().upper())
    )
    return currencies.most_common(1)[0][0] if currencies else None


def analyze_compensation(
    postings: list[Posting], *, target_currency: str | None = None
) -> CompensationAnalysis:
    """Advertised annual pay statistics and separate predicted-pay counts."""
    if not postings:
        return CompensationAnalysis()

    currency = _resolve_currency(postings, target_currency)
    advertised = [
        posting
        for posting in postings
        if _has_salary(posting) and not _is_predicted(posting)
    ]
    predicted = [
        posting
        for posting in postings
        if _has_salary(posting) and _is_predicted(posting)
    ]

    observations: list[SalaryObservation] = []
    if currency is not None:
        for posting in advertised:
            salary = annual_salary(posting, target_currency=currency)
            if salary is None:
                continue
            observations.append(
                SalaryObservation(
                    posting_id=posting.id,
                    annual_salary=salary,
                    currency=currency,
                    period=posting.salary_period,
                )
            )

    annual = [observation.annual_salary for observation in observations]
    median, p25, p75 = _quartiles(annual)
    total = len(postings)

    return CompensationAnalysis(
        currency=currency,
        period=SalaryPeriod.year if annual else SalaryPeriod.unknown,
        median=median,
        p25=p25,
        p75=p75,
        disclosed_share=len(advertised) / total,
        sample_size=len(annual),
        predicted_share=len(predicted) / total,
        predicted_sample_size=len(predicted),
        posting_ids=[observation.posting_id for observation in observations],
        salary_observations=observations,
    )


def analyze_demand(
    postings: list[Posting], *, recent_days: int = 30, today: date | None = None
) -> DemandAnalysis:
    """Posting volume, recency, top employers, and the IDs behind each."""
    reference = today or date.today()
    cutoff = reference - timedelta(days=recent_days)
    recent_ids = [
        posting.id
        for posting in postings
        if posting.created and posting.created >= cutoff
    ]

    employer_ids: dict[str, list[str]] = {}
    for posting in postings:
        name = (posting.company or "").strip()
        if name:
            employer_ids.setdefault(name, []).append(posting.id)

    employer_counts = Counter(
        posting.company.strip()
        for posting in postings
        if posting.company and posting.company.strip()
    )
    top_employers = [
        EmployerCount(
            employer=employer,
            count=count,
            posting_ids=employer_ids[employer],
        )
        for employer, count in employer_counts.most_common(5)
    ]

    return DemandAnalysis(
        total_postings=len(postings),
        recent_postings=len(recent_ids),
        distinct_employers=len(employer_ids),
        top_employers=top_employers,
        posting_ids=[posting.id for posting in postings],
        recent_posting_ids=recent_ids,
    )


def analyze_postings(
    postings: list[Posting],
    *,
    target_currency: str | None = None,
    recent_days: int = 30,
    skills: list[SkillCount] | None = None,
    batch_count: int = 1,
) -> MarketAnalysis:
    """Assemble the full analysis (skills are supplied separately, post-LLM)."""
    return MarketAnalysis(
        demand=analyze_demand(postings, recent_days=recent_days),
        compensation=analyze_compensation(postings, target_currency=target_currency),
        skills=skills or [],
        postings_analyzed=len(postings),
        batch_count=batch_count,
    )
