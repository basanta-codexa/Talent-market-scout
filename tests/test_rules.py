"""Threshold tests for the deterministic confidence and outlook rules."""

from __future__ import annotations

import pytest

from talent_scout.brief import calculate_confidence, calculate_outlook
from talent_scout.models import (
    CompensationAnalysis,
    Confidence,
    DemandAnalysis,
    EmployerCount,
    HiringOutlook,
    MarketAnalysis,
)


def _analysis(
    *,
    total: int = 10,
    recent: int = 8,
    employers: int = 2,
    top: tuple[str, int] | None = ("Acme", 4),
) -> MarketAnalysis:
    top_employers = []
    if top is not None:
        name, count = top
        top_employers = [
            EmployerCount(
                employer=name,
                count=count,
                posting_ids=[str(i) for i in range(1, count + 1)],
            )
        ]
    return MarketAnalysis(
        demand=DemandAnalysis(
            total_postings=total,
            recent_postings=recent,
            distinct_employers=employers,
            top_employers=top_employers,
        ),
        compensation=CompensationAnalysis(),
    )


@pytest.mark.parametrize(
    ("support", "employers"),
    [
        (0, 0),
        (0, 5),
        (2, 5),
        (20, 0),
        (20, 1),
        (9, 1),
    ],
)
def test_confidence_is_low_for_thin_or_single_employer_evidence(
    support: int, employers: int
) -> None:
    assert (
        calculate_confidence(
            supporting_postings=support, distinct_employers=employers
        )
        is Confidence.low
    )


@pytest.mark.parametrize("support", [3, 5, 9])
def test_confidence_is_medium_for_three_to_nine_postings(support: int) -> None:
    assert (
        calculate_confidence(
            supporting_postings=support, distinct_employers=2
        )
        is Confidence.medium
    )


@pytest.mark.parametrize("support", [10, 25])
def test_confidence_is_high_for_ten_or_more_postings(support: int) -> None:
    assert (
        calculate_confidence(
            supporting_postings=support, distinct_employers=2
        )
        is Confidence.high
    )


def test_confidence_skips_the_single_employer_guard_for_employer_claims() -> None:
    assert (
        calculate_confidence(
            supporting_postings=7,
            distinct_employers=1,
            employer_specific=True,
        )
        is Confidence.medium
    )
    assert (
        calculate_confidence(
            supporting_postings=7, distinct_employers=1
        )
        is Confidence.low
    )
    assert (
        calculate_confidence(
            supporting_postings=15,
            distinct_employers=1,
            employer_specific=True,
        )
        is Confidence.high
    )


def test_outlook_with_no_postings_is_favourable() -> None:
    outlook, reason = calculate_outlook(_analysis(total=0, recent=0, top=None))
    assert outlook is HiringOutlook.favourable
    assert "No postings" in reason


def test_outlook_is_favourable_for_a_thin_market() -> None:
    outlook, reason = calculate_outlook(_analysis(total=4, recent=4))
    assert outlook is HiringOutlook.favourable
    assert "Only 4 posting" in reason


def test_outlook_is_favourable_when_recent_share_is_below_thirty_percent() -> None:
    outlook, reason = calculate_outlook(_analysis(total=10, recent=2))
    assert outlook is HiringOutlook.favourable
    assert "20% of postings" in reason


def test_outlook_is_hard_to_fill_when_one_employer_holds_half_the_market() -> None:
    outlook, reason = calculate_outlook(_analysis(top=("Acme", 5)))
    assert outlook is HiringOutlook.hard_to_fill
    assert "Acme" in reason
    assert "50%" in reason


def test_outlook_is_competitive_for_a_broad_active_market() -> None:
    outlook, reason = calculate_outlook(_analysis(top=("Acme", 4)))
    assert outlook is HiringOutlook.competitive
    assert "10 postings" in reason
    assert "80% published recently" in reason
