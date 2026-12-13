"""Deterministic market-analysis helpers (demand + compensation).

These are pure functions over ``Posting`` objects, so they are easy to test and
reason about. Skills extraction needs an LLM and lives in a later step.

Salary handling is deliberately explicit: postings can quote hourly, daily,
monthly or annual pay, and some quote none at all. We annualise only what can be
annualised, and never silently mix currencies.
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import date, timedelta

from talent_scout.models import (
    CompensationAnalysis,
    DemandAnalysis,
    EmployerCount,
    MarketAnalysis,
    Posting,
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


def annual_salary(posting: Posting, *, target_currency: str | None = None) -> float | None:
    """Annualised salary midpoint for a posting, or ``None`` if unusable.

    Uses the average of the min/max that are present. When ``target_currency``
    is given, postings in a different currency are excluded so the median is
    computed in a single currency.
    """
    if posting.salary_period not in ANNUAL_MULTIPLIER:
        return None
    if (
        target_currency
        and posting.salary_currency
        and posting.salary_currency.upper() != target_currency.upper()
    ):
        return None

    values = [
        value
        for value in (posting.salary_min, posting.salary_max)
        if value is not None and value > 0
    ]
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


def analyze_compensation(
    postings: list[Posting], *, target_currency: str | None = None
) -> CompensationAnalysis:
    """Median / middle-50% annual pay and the share of postings disclosing pay."""
    disclosed = [
        posting
        for posting in postings
        if posting.salary_min is not None or posting.salary_max is not None
    ]
    annual = [
        salary
        for posting in postings
        if (salary := annual_salary(posting, target_currency=target_currency))
        is not None
    ]

    median, p25, p75 = _quartiles(annual)

    currency = target_currency
    if currency is None:
        currencies = Counter(
            posting.salary_currency
            for posting in disclosed
            if posting.salary_currency
        )
        currency = currencies.most_common(1)[0][0] if currencies else None

    return CompensationAnalysis(
        currency=currency,
        period=SalaryPeriod.year,
        median=median,
        p25=p25,
        p75=p75,
        disclosed_share=(len(disclosed) / len(postings)) if postings else 0.0,
        sample_size=len(annual),
    )


def analyze_demand(
    postings: list[Posting], *, recent_days: int = 30, today: date | None = None
) -> DemandAnalysis:
    """Posting volume, recency and the employers hiring most."""
    reference = today or date.today()
    cutoff = reference - timedelta(days=recent_days)
    recent = sum(
        1 for posting in postings if posting.created and posting.created >= cutoff
    )

    employer_counts = Counter(
        posting.company.strip()
        for posting in postings
        if posting.company and posting.company.strip()
    )
    top_employers = [
        EmployerCount(employer=employer, count=count)
        for employer, count in employer_counts.most_common(5)
    ]

    return DemandAnalysis(
        total_postings=len(postings),
        recent_postings=recent,
        top_employers=top_employers,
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
