"""Tests for the optional plan-approval pause (interrupt mocked)."""

from __future__ import annotations

from talent_scout import nodes
from talent_scout.models import SearchPlan


def _plan() -> SearchPlan:
    return SearchPlan(
        title_variants=["Data Analyst", "Business Analyst"],
        location="Bangalore",
        days_back=30,
        target_postings=25,
        currency="INR",
    )


def _state(**overrides) -> dict:
    base = {"search_plan": _plan(), "errors": []}
    base.update(overrides)
    return base


def test_approve_plan_accepts_and_explains_payload(monkeypatch) -> None:
    captured: dict = {}

    def fake_interrupt(payload):
        captured.update(payload)
        return {"approved": True}

    monkeypatch.setattr(nodes, "interrupt", fake_interrupt)

    out = nodes.approve_plan(_state())

    assert captured["type"] == "plan_approval"
    assert captured["search_plan"]["location"] == "Bangalore"
    assert out["plan_approved"] is True
    assert out["status"] == "plan approved"
    assert "search_plan" not in out


def test_approve_plan_accepts_a_plain_yes(monkeypatch) -> None:
    monkeypatch.setattr(nodes, "interrupt", lambda payload: "yes")
    assert nodes.approve_plan(_state())["plan_approved"] is True


def test_approve_plan_applies_an_edit(monkeypatch) -> None:
    edited = _plan().model_dump(mode="json")
    edited["title_variants"] = ["Data Analyst"]
    edited["location"] = "Dallas"
    edited["target_postings"] = 10
    monkeypatch.setattr(
        nodes,
        "interrupt",
        lambda payload: {"approved": False, "search_plan": edited},
    )

    out = nodes.approve_plan(_state())

    assert out["plan_approved"] is True
    assert out["status"] == "plan edited"
    assert out["search_plan"].location == "Dallas"
    assert out["search_plan"].target_postings == 10


def test_approve_plan_keeps_original_when_rejected(monkeypatch) -> None:
    monkeypatch.setattr(nodes, "interrupt", lambda payload: {"approved": False})

    out = nodes.approve_plan(_state())

    assert out["plan_approved"] is False
    assert out["status"] == "plan kept after rejection"
    assert "search_plan" not in out  # original plan is untouched
    assert any("rejected" in error for error in out["errors"])


def test_approve_plan_keeps_original_when_edit_is_invalid(monkeypatch) -> None:
    invalid = _plan().model_dump(mode="json")
    invalid["days_back"] = 0  # violates SearchPlan's ge=1 constraint
    monkeypatch.setattr(
        nodes,
        "interrupt",
        lambda payload: {"search_plan": invalid},
    )

    out = nodes.approve_plan(_state())

    assert out["plan_approved"] is False
    assert out["status"] == "plan kept after invalid edit"
    assert "search_plan" not in out
    assert any("invalid" in error.lower() for error in out["errors"])
