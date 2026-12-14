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


def _interrupts(*decisions):
    """Return a fake interrupt that answers each call from ``decisions``."""
    payloads: list[dict] = []
    queue = iter(decisions)

    def fake_interrupt(payload):
        payloads.append(payload)
        return next(queue)

    return fake_interrupt, payloads


def test_approve_plan_accepts_and_explains_payload(monkeypatch) -> None:
    captured: dict = {}

    def fake_interrupt(payload):
        captured.update(payload)
        return {"approved": True}

    monkeypatch.setattr(nodes, "interrupt", fake_interrupt)

    out = nodes.approve_plan(_state())

    assert captured["type"] == "plan_approval"
    assert captured["search_plan"]["location"] == "Bangalore"
    assert captured["warnings"] == []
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
    assert out["status"] == "plan edited and approved"
    assert out["search_plan"].location == "Dallas"
    assert out["search_plan"].target_postings == 10


def test_approve_plan_reprompts_after_rejection_until_approved(monkeypatch) -> None:
    fake_interrupt, payloads = _interrupts(
        {"approved": False}, {"approved": True}
    )
    monkeypatch.setattr(nodes, "interrupt", fake_interrupt)

    out = nodes.approve_plan(_state())

    assert len(payloads) == 2
    assert out["plan_approved"] is True
    assert out["status"] == "plan approved"
    assert "search_plan" not in out  # original plan is kept
    assert any("rejected" in error for error in out["errors"])
    assert payloads[1]["warnings"]  # the second prompt explains the rejection


def test_approve_plan_uses_a_replacement_offered_after_rejection(monkeypatch) -> None:
    edited = _plan().model_dump(mode="json")
    edited["location"] = "Dallas"
    fake_interrupt, _ = _interrupts(
        {"approved": False}, {"approved": False, "search_plan": edited}
    )
    monkeypatch.setattr(nodes, "interrupt", fake_interrupt)

    out = nodes.approve_plan(_state())

    assert out["plan_approved"] is True
    assert out["status"] == "plan edited and approved"
    assert out["search_plan"].location == "Dallas"


def test_approve_plan_reprompts_after_an_invalid_edit(monkeypatch) -> None:
    invalid = _plan().model_dump(mode="json")
    invalid["days_back"] = 0  # violates SearchPlan's ge=1 constraint
    valid = _plan().model_dump(mode="json")
    valid["target_postings"] = 10
    fake_interrupt, payloads = _interrupts(
        {"search_plan": invalid}, {"search_plan": valid}
    )
    monkeypatch.setattr(nodes, "interrupt", fake_interrupt)

    out = nodes.approve_plan(_state())

    assert len(payloads) == 2
    assert out["plan_approved"] is True
    assert out["status"] == "plan edited and approved"
    assert out["search_plan"].target_postings == 10
    assert any("invalid" in error.lower() for error in out["errors"])
    assert payloads[1]["warnings"]


def test_approve_plan_does_not_treat_an_empty_plan_as_approval(monkeypatch) -> None:
    fake_interrupt, payloads = _interrupts(
        {"search_plan": {}}, {"approved": True}
    )
    monkeypatch.setattr(nodes, "interrupt", fake_interrupt)

    out = nodes.approve_plan(_state())

    assert len(payloads) == 2
    assert out["plan_approved"] is True
    assert out["status"] == "plan approved"
    assert any("invalid" in error.lower() for error in out["errors"])
