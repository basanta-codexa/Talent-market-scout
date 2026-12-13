"""Tests for deterministic demand/compensation analysis (no network, no LLM)."""

from __future__ import annotations

from datetime import date

from talent_scout.analysis import (
    analyze_compensation,
    analyze_demand,
    analyze_postings,
    annual_salary,
)
from talent_scout.models import Posting, SalaryPeriod, SkillCount


def _posting(**overrides) -> Posting:
    base = {"id": "1", "title": "Data Analyst"}
    base.update(overrides)
    return Posting(**base)


def test_annual_salary_converts_each_period():
    assert (
        annual_salary(_posting(salary_min=100_000, salary_period=SalaryPeriod.year))
        == 100_000
    )
    assert (
        annual_salary(_posting(salary_min=10_000, salary_period=SalaryPeriod.month))
        == 120_000
    )
    assert (
        annual_salary(_posting(salary_min=100, salary_period=SalaryPeriod.hour))
        == 208_000
    )
    assert (
        annual_salary(_posting(salary_min=500, salary_period=SalaryPeriod.day))
        == 130_000
    )


def test_annual_salary_uses_midpoint_of_range():
    posting = _posting(
        salary_min=100_000,
        salary_max=200_000,
        salary_period=SalaryPeriod.year,
    )
    assert annual_salary(posting) == 150_000


def test_annual_salary_returns_none_when_unusable():
    assert annual_salary(_posting(salary_period=SalaryPeriod.unknown)) is None
    assert (
        annual_salary(
            _posting(salary_min=None, salary_max=None, salary_period=SalaryPeriod.year)
        )
        is None
    )


def test_annual_salary_excludes_other_currencies():
    usd = _posting(
        salary_min=100_000, salary_currency="USD", salary_period=SalaryPeriod.year
    )
    assert annual_salary(usd, target_currency="INR") is None
    assert annual_salary(usd, target_currency="USD") == 100_000

    unknown = _posting(
        salary_min=100_000, salary_currency=None, salary_period=SalaryPeriod.year
    )
    assert annual_salary(unknown, target_currency="INR") == 100_000


def test_compensation_quartiles_and_disclosure_share():
    postings = [
        _posting(
            id="1",
            salary_min=100_000,
            salary_max=100_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
        ),
        _posting(
            id="2",
            salary_min=200_000,
            salary_max=200_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
        ),
        _posting(
            id="3",
            salary_min=300_000,
            salary_max=300_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
        ),
        _posting(id="4"),  # no salary disclosed
    ]

    comp = analyze_compensation(postings, target_currency="INR")

    assert comp.median == 200_000
    assert comp.p25 == 150_000
    assert comp.p75 == 250_000
    assert comp.sample_size == 3
    assert comp.disclosed_share == 0.75
    assert comp.currency == "INR"
    assert comp.period == SalaryPeriod.year


def test_compensation_handles_single_value():
    comp = analyze_compensation(
        [
            _posting(
                salary_min=100_000,
                salary_currency="INR",
                salary_period=SalaryPeriod.year,
            )
        ],
        target_currency="INR",
    )
    assert (comp.median, comp.p25, comp.p75) == (100_000, 100_000, 100_000)


def test_demand_counts_recency_and_top_employers():
    today = date(2026, 12, 13)
    postings = [
        _posting(id="1", company="Acme", created=date(2026, 12, 10)),
        _posting(id="2", company="Acme", created=date(2026, 11, 1)),
        _posting(id="3", company="Beta", created=date(2026, 12, 12)),
        _posting(id="4", company=None),
    ]

    demand = analyze_demand(postings, recent_days=30, today=today)

    assert demand.total_postings == 4
    assert demand.recent_postings == 2  # Dec 10 and Dec 12 are within 30 days
    assert demand.top_employers[0].employer == "Acme"
    assert demand.top_employers[0].count == 2


def test_analyze_postings_assembles_full_result():
    postings = [_posting(id="1"), _posting(id="2")]
    analysis = analyze_postings(
        postings, skills=[SkillCount(skill="SQL", count=2)], batch_count=1
    )

    assert analysis.postings_analyzed == 2
    assert analysis.demand.total_postings == 2
    assert analysis.skills[0].skill == "SQL"
