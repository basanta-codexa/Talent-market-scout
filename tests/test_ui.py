"""Offline tests for the web-UI helpers (no Streamlit or network needed)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from talent_scout.models import SearchPlan
from talent_scout.ui import (
    current_interrupt,
    edit_plan,
    normalize_currency,
    parse_variants,
    plan_decision,
)


def _plan(**overrides) -> SearchPlan:
    base = {
        "title_variants": ["Data Analyst", "Business Analyst"],
        "location": "Bangalore",
        "days_back": 30,
        "target_postings": 50,
        "currency": "INR",
    }
    base.update(overrides)
    return SearchPlan(**base)


def test_current_interrupt_returns_none_when_finished() -> None:
    assert current_interrupt({}) is None
    assert current_interrupt({"__interrupt__": []}) is None


def test_current_interrupt_returns_the_pending_payload() -> None:
    state = {
        "__interrupt__": [
            SimpleNamespace(value={"type": "plan_approval", "search_plan": {}})
        ]
    }
    assert current_interrupt(state)["type"] == "plan_approval"


def test_parse_variants_splits_dedupes_and_cleans() -> None:
    assert parse_variants(" Data  Analyst ; Business Analyst ; data analyst ") == [
        "Data Analyst",
        "Business Analyst",
    ]
    assert parse_variants("") == []


def test_normalize_currency_accepts_blank_and_valid_codes() -> None:
    assert normalize_currency(None) is None
    assert normalize_currency("  ") is None
    assert normalize_currency(" usd ") == "USD"


def test_normalize_currency_rejects_malformed_input() -> None:
    with pytest.raises(ValueError):
        normalize_currency("dollars")
    with pytest.raises(ValueError):
        normalize_currency("US")


def test_edit_plan_keeps_original_values_for_blank_fields() -> None:
    original = _plan()
    edited = edit_plan(
        original,
        variants="  ",
        location="  ",
        days_back=45,
        target_postings=25,
        currency="",
    )

    assert edited.title_variants == original.title_variants
    assert edited.location == original.location
    assert edited.days_back == 45
    assert edited.target_postings == 25
    assert edited.currency is None


def test_edit_plan_applies_changes() -> None:
    edited = edit_plan(
        _plan(),
        variants="Software Engineer; Software Developer",
        location="Austin, TX",
        days_back=60,
        target_postings=100,
        currency="usd",
    )

    assert edited.title_variants == ["Software Engineer", "Software Developer"]
    assert edited.location == "Austin, TX"
    assert edited.days_back == 60
    assert edited.target_postings == 100
    assert edited.currency == "USD"


def test_plan_decision_is_plain_approval_when_unchanged() -> None:
    plan = _plan()
    assert plan_decision(plan, None) == {"approved": True}
    assert plan_decision(plan, plan) == {"approved": True}


def test_plan_decision_sends_a_replacement_when_edited() -> None:
    original = _plan()
    edited = original.model_copy(update={"location": "Dallas"})
    decision = plan_decision(original, edited)

    assert decision["approved"] is False
    assert decision["search_plan"]["location"] == "Dallas"
