"""Tests for LLM-based search planning (fake LLM, no network)."""

from __future__ import annotations

from talent_scout import nodes
from talent_scout.models import Clarification, HiringRequest, SearchPlan
from talent_scout.planning import PlanDraft, build_plan, fallback_plan


class _FakeStructured:
    def __init__(self, result):
        self._result = result
        self.messages = None

    def invoke(self, messages):
        self.messages = messages
        return self._result


class _FakeLLM:
    def __init__(self, result):
        self._structured = _FakeStructured(result)

    def with_structured_output(self, _schema):
        return self._structured


def _draft(**overrides) -> PlanDraft:
    base = {
        "title_variants": ["Software Engineer"],
        "location": "Austin",
        "days_back": 30,
        "target_postings": 25,
        "currency": "USD",
    }
    base.update(overrides)
    return PlanDraft(**base)


def _request(**overrides) -> HiringRequest:
    base = {"role": "Engineer", "location": "Texas"}
    base.update(overrides)
    return HiringRequest(**base)


def test_build_plan_uses_draft() -> None:
    plan = build_plan(_request(), [], llm=_FakeLLM(_draft()))

    assert plan.title_variants == ["Software Engineer", "Engineer"]
    assert plan.location == "Austin"
    assert plan.days_back == 30
    assert plan.target_postings == 25
    assert plan.currency == "USD"


def test_build_plan_includes_answers_in_prompt(monkeypatch) -> None:
    fake = _FakeLLM(_draft())
    clarifications = [
        Clarification(question="Which discipline?", answer="Software"),
        Clarification(question="Which city?", answer="Austin"),
        Clarification(question="Work authorisation?", answer="(no answer provided)"),
    ]

    build_plan(_request(), clarifications, llm=fake)

    prompt = fake._structured.messages[-1][1]
    assert "Software" in prompt
    assert "Austin" in prompt
    assert "Work authorisation?" not in prompt  # skipped, not actionable


def test_build_plan_cleans_variants_caps_and_appends_role() -> None:
    draft = _draft(
        title_variants=[
            "  Software   Engineer ",
            "software engineer",
            "Software Developer",
            "Engineer",
            "Tech",
        ]
    )
    plan = build_plan(_request(), [], llm=_FakeLLM(draft))

    assert plan.title_variants == [
        "Software Engineer",
        "Software Developer",
        "Engineer",
    ]


def test_build_plan_falls_back_to_request_location_when_blank() -> None:
    plan = build_plan(_request(), [], llm=_FakeLLM(_draft(location="   ")))
    assert plan.location == "Texas"


def test_build_plan_clamps_ranges_and_normalises_currency() -> None:
    high = build_plan(
        _request(), [], llm=_FakeLLM(_draft(days_back=999, target_postings=999))
    )
    assert high.days_back == 365
    assert high.target_postings == 200

    low = build_plan(
        _request(), [], llm=_FakeLLM(_draft(days_back=0, target_postings=-5))
    )
    assert low.days_back == 7
    assert low.target_postings == 10

    lower = build_plan(_request(), [], llm=_FakeLLM(_draft(currency=" usd ")))
    assert lower.currency == "USD"

    invalid = build_plan(
        _request(), [], llm=_FakeLLM(_draft(currency="dollars"))
    )
    assert invalid.currency is None


def test_build_plan_prefers_explicit_request_currency() -> None:
    plan = build_plan(
        _request(currency="inr"), [], llm=_FakeLLM(_draft(currency="USD"))
    )
    assert plan.currency == "INR"


def test_fallback_plan_mirrors_request() -> None:
    plan = fallback_plan(_request(role="Data Analyst", location="Bangalore"))
    assert plan.title_variants == ["Data Analyst"]
    assert plan.location == "Bangalore"
    assert plan.target_postings == 25


def test_plan_node_uses_builder(monkeypatch) -> None:
    expected = SearchPlan(
        title_variants=["Software Engineer", "Engineer"],
        location="Austin",
        days_back=30,
        target_postings=25,
        currency="USD",
    )
    monkeypatch.setattr(nodes, "build_plan", lambda request, clarifications: expected)

    out = nodes.plan(
        {
            "request": _request(),
            "clarifications": [Clarification(question="q", answer="a")],
        }
    )

    assert out["search_plan"] is expected
    assert out["postings"] == []
    assert out["sightings"] == {}
    assert out["fetch_attempts"] == 0
    assert "Austin" in out["status"]


def test_plan_node_falls_back_when_llm_planning_fails(monkeypatch) -> None:
    def boom(_request, _clarifications):
        raise RuntimeError("llm down")

    monkeypatch.setattr(nodes, "build_plan", boom)

    out = nodes.plan({"request": _request()})

    assert out["search_plan"].title_variants == ["Engineer"]
    assert out["search_plan"].location == "Texas"
    assert any("llm down" in error for error in out["errors"])
