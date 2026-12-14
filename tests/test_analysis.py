"""Tests for deterministic demand/compensation analysis (no network, no LLM)."""

from __future__ import annotations

from datetime import date

import pytest

from talent_scout.analysis import (
    analyze_compensation,
    analyze_demand,
    analyze_postings,
    annual_salary,
    build_evidence,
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


def test_annual_salary_excludes_other_and_unknown_currencies():
    usd = _posting(
        salary_min=100_000, salary_currency="USD", salary_period=SalaryPeriod.year
    )
    assert annual_salary(usd, target_currency="INR") is None
    assert annual_salary(usd, target_currency="USD") == 100_000

    unknown = _posting(
        salary_min=100_000, salary_currency=None, salary_period=SalaryPeriod.year
    )
    assert annual_salary(unknown, target_currency="INR") is None
    assert annual_salary(unknown, target_currency=None) == 100_000


def test_annual_salary_rejects_invalid_values_and_ranges():
    assert (
        annual_salary(
            _posting(salary_min=float("inf"), salary_period=SalaryPeriod.year)
        )
        is None
    )
    assert (
        annual_salary(
            _posting(salary_min=float("nan"), salary_period=SalaryPeriod.year)
        )
        is None
    )
    assert (
        annual_salary(
            _posting(
                salary_min=200_000,
                salary_max=100_000,
                salary_period=SalaryPeriod.year,
            )
        )
        is None
    )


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
    assert comp.posting_ids == ["1", "2", "3"]
    assert [o.posting_id for o in comp.salary_observations] == ["1", "2", "3"]
    assert [o.annual_salary for o in comp.salary_observations] == [
        100_000,
        200_000,
        300_000,
    ]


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


def test_predicted_salaries_are_reported_separately():
    postings = [
        _posting(
            id="1",
            salary_min=100_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
            salary_is_predicted=False,
        ),
        _posting(
            id="2",
            salary_min=200_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
            salary_is_predicted=False,
        ),
        _posting(
            id="3",
            salary_min=900_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
            salary_is_predicted=True,
        ),
    ]
    comp = analyze_compensation(postings, target_currency="INR")

    assert comp.median == 150_000
    assert comp.sample_size == 2
    assert comp.disclosed_share == pytest.approx(2 / 3)
    assert comp.predicted_sample_size == 1
    assert comp.predicted_share == pytest.approx(1 / 3)


def test_unknown_currency_is_excluded_from_known_currency_statistics():
    postings = [
        _posting(
            id="1",
            salary_min=100_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
        ),
        _posting(
            id="2",
            salary_min=9_000_000,
            salary_currency=None,
            salary_period=SalaryPeriod.year,
        ),
        _posting(
            id="3",
            salary_min=50_000,
            salary_currency="USD",
            salary_period=SalaryPeriod.year,
        ),
    ]
    comp = analyze_compensation(postings, target_currency="INR")

    assert comp.median == 100_000
    assert comp.sample_size == 1
    assert comp.disclosed_share == 1.0


def test_currency_inference_never_mixes_currencies():
    postings = [
        _posting(
            id="1",
            salary_min=100_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
        ),
        _posting(
            id="2",
            salary_min=120_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
        ),
        _posting(
            id="3",
            salary_min=9_000,
            salary_currency="USD",
            salary_period=SalaryPeriod.year,
        ),
        _posting(
            id="4",
            salary_min=9_000_000,
            salary_currency=None,
            salary_period=SalaryPeriod.year,
        ),
    ]
    comp = analyze_compensation(postings)

    assert comp.currency == "INR"
    assert comp.median == 110_000
    assert comp.sample_size == 2


def test_no_known_currency_means_no_pay_statistics():
    comp = analyze_compensation(
        [
            _posting(
                id="1",
                salary_min=100_000,
                salary_currency=None,
                salary_period=SalaryPeriod.year,
            )
        ]
    )

    assert comp.currency is None
    assert comp.median is None
    assert comp.sample_size == 0
    assert comp.predicted_sample_size == 0
    assert comp.disclosed_share == 1.0
    assert comp.period == SalaryPeriod.unknown


def test_empty_sample_reports_unknown_period():
    comp = analyze_compensation([_posting(id="1")], target_currency="INR")

    assert comp.period == SalaryPeriod.unknown
    assert comp.median is None
    assert comp.sample_size == 0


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
    assert demand.distinct_employers == 2  # Acme and Beta; the blank one is ignored
    assert demand.posting_ids == ["1", "2", "3", "4"]
    assert demand.recent_posting_ids == ["1", "3"]
    assert demand.top_employers[0].employer == "Acme"
    assert demand.top_employers[0].count == 2
    assert demand.top_employers[0].posting_ids == ["1", "2"]
    assert demand.top_employers[1].posting_ids == ["3"]


def test_build_evidence_is_compact_and_keeps_provenance():
    postings = [
        Posting(
            id="42",
            title="Senior Data Analyst",
            company="Acme",
            location="Bangalore",
            description="a very long advertisement that must not be copied",
            salary_min=100_000,
            salary_max=150_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
            salary_is_predicted=False,
            created=date(2026, 12, 10),
            url="https://example.com/job/42",
            source="adzuna",
        )
    ]

    evidence = build_evidence(postings)

    assert len(evidence) == 1
    item = evidence[0]
    assert item.posting_id == "42"
    assert item.employer == "Acme"
    assert item.published_date == date(2026, 12, 10)
    assert item.url == "https://example.com/job/42"
    assert item.salary_min == 100_000
    assert item.salary_is_predicted is False
    # The full advertisement is deliberately not carried into the evidence register.
    assert not hasattr(item, "description")


def test_analyze_postings_assembles_full_result():
    postings = [_posting(id="1"), _posting(id="2")]
    analysis = analyze_postings(
        postings, skills=[SkillCount(skill="SQL", count=2)], batch_count=1
    )

    assert analysis.postings_analyzed == 2
    assert analysis.demand.total_postings == 2
    assert analysis.skills[0].skill == "SQL"
