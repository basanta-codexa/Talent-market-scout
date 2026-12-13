"""Tests for LLM-based intake clarity and answer handling (fake LLM)."""

from __future__ import annotations

from talent_scout import nodes
from talent_scout.intake import (
    ClarificationPlan,
    assess_request,
    heuristic_questions,
    parse_request,
)
from talent_scout.models import Clarification, HiringRequest


class _FakeStructured:
    def __init__(self, result):
        self._result = result

    def invoke(self, _input):
        return self._result


class _FakeLLM:
    def __init__(self, result):
        self._result = result

    def with_structured_output(self, _schema):
        return _FakeStructured(self._result)


def test_assess_request_returns_questions_when_needed():
    plan = ClarificationPlan(
        needs_clarification=True,
        questions=["Which engineering discipline?"],
        reasoning="broad role",
    )
    out = assess_request(
        HiringRequest(role="Engineer", location="Texas"), llm=_FakeLLM(plan)
    )
    assert out.needs_clarification is True
    assert out.questions == ["Which engineering discipline?"]


def test_assess_request_clears_questions_when_not_needed():
    plan = ClarificationPlan(needs_clarification=False, questions=["ignored"])
    out = assess_request(
        HiringRequest(role="Data Analyst", location="Bangalore"), llm=_FakeLLM(plan)
    )
    assert out.needs_clarification is False
    assert out.questions == []


def test_assess_request_drops_blanks_and_caps_at_three():
    plan = ClarificationPlan(
        needs_clarification=True, questions=["  ", "a", "b", "c", "d"]
    )
    out = assess_request(
        HiringRequest(role="Engineer", location="Texas"), llm=_FakeLLM(plan)
    )
    assert out.questions == ["a", "b", "c"]


def test_assess_request_needs_questions_to_ask():
    plan = ClarificationPlan(needs_clarification=True, questions=[])
    out = assess_request(
        HiringRequest(role="Engineer", location="Texas"), llm=_FakeLLM(plan)
    )
    assert out.needs_clarification is False


def test_heuristic_questions():
    assert heuristic_questions(HiringRequest(role="Engineer", location="Texas"))
    assert (
        heuristic_questions(
            HiringRequest(role="Data Analyst", location="Bangalore")
        )
        == []
    )


def test_parse_request_splits_role_and_location():
    request = parse_request("Data Analyst, Bangalore")
    assert request.role == "Data Analyst"
    assert request.location == "Bangalore"

    fallback = parse_request("Data Analyst")
    assert fallback.location == "Unspecified"


def test_apply_answers_fills_blank_and_missing():
    clarifications = [
        Clarification(question="a"),
        Clarification(question="b"),
        Clarification(question="c"),
    ]
    updated = nodes.apply_answers(clarifications, ["", "  "])
    assert [c.answer for c in updated] == [
        "(no answer provided)",
        "(no answer provided)",
        "(no answer provided)",
    ]


def test_apply_answers_keeps_existing_answers():
    clarifications = [
        Clarification(question="a", answer="done"),
        Clarification(question="b"),
    ]
    updated = nodes.apply_answers(clarifications, ["new"])
    assert updated[0].answer == "done"
    assert updated[1].answer == "new"


def test_intake_uses_llm_plan(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "assess_request",
        lambda request, prior: ClarificationPlan(
            needs_clarification=True, questions=["Q1"]
        ),
    )
    out = nodes.intake({"request": HiringRequest(role="Engineer", location="Texas")})
    assert [c.question for c in out["clarifications"]] == ["Q1"]
    assert "needs clarification" in out["status"]


def test_intake_falls_back_to_heuristic_on_failure(monkeypatch):
    def boom(_request, _prior):
        raise RuntimeError("llm down")

    monkeypatch.setattr(nodes, "assess_request", boom)
    out = nodes.intake({"request": HiringRequest(role="Engineer", location="Texas")})
    assert len(out["clarifications"]) == 2


def test_intake_clear_request_has_no_questions(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "assess_request",
        lambda request, prior: ClarificationPlan(
            needs_clarification=False, questions=[]
        ),
    )
    out = nodes.intake(
        {"request": HiringRequest(role="Data Analyst", location="Bangalore")}
    )
    assert out["clarifications"] == []
    assert out["status"] == "intake: clear"
