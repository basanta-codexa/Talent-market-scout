"""Tests for model-driven tool calling (fake model and tool, no network)."""

from __future__ import annotations

from langchain_core.messages import AIMessage

from talent_scout.models import SearchPlan
from talent_scout.search_agent import collect_postings


class _FakeModel:
    def __init__(self, responses):
        self._responses = list(responses)
        self.bound_tools = None

    def bind_tools(self, tools):
        self.bound_tools = tools
        return self

    def invoke(self, _messages):
        return self._responses.pop(0)


class _FakeTool:
    def __init__(self, rows=None, error=None):
        self.rows = rows or []
        self.error = error
        self.calls: list[dict] = []

    def invoke(self, args: dict):
        self.calls.append(args)
        if self.error is not None:
            raise self.error
        return self.rows


def _plan(target: int = 2) -> SearchPlan:
    return SearchPlan(
        title_variants=["Data Analyst"],
        location="Bangalore",
        days_back=30,
        target_postings=target,
        currency="INR",
    )


def _row(i: int) -> dict:
    return {
        "id": str(i),
        "title": "Data Analyst",
        "company": None,
        "location": "Bangalore",
        "description": None,
        "salary_min": None,
        "salary_max": None,
        "salary_currency": "INR",
        "salary_period": "unknown",
        "created": None,
        "url": None,
        "source": "adzuna",
    }


def _tool_call(call_id: str = "call_1", args=None) -> dict:
    return {
        "name": "search_jobs",
        "args": args or {"query": "Data Analyst"},
        "id": call_id,
        "type": "tool_call",
    }


def test_collect_postings_executes_model_tool_calls():
    model = _FakeModel(
        [
            AIMessage(content="", tool_calls=[_tool_call()]),
            AIMessage(content="done", tool_calls=[]),
        ]
    )
    tool = _FakeTool([_row(1), _row(2)])

    postings, errors, stats = collect_postings(_plan(), llm=model, tool=tool)

    assert {p.id for p in postings} == {"1", "2"}
    assert errors == []
    assert stats.raw_results == 2
    assert stats.valid_postings == 2
    assert stats.rejected_postings == 0
    assert stats.duplicates_removed == 0
    assert stats.unique_postings == 2
    assert len(tool.calls) == 1
    # Defaults were filled in from the plan.
    assert tool.calls[0]["location"] == "Bangalore"
    assert tool.calls[0]["results_per_page"] == 2
    assert model.bound_tools == [tool]


def test_collect_postings_handles_tool_errors():
    model = _FakeModel(
        [
            AIMessage(content="", tool_calls=[_tool_call(args={})]),
            AIMessage(content="", tool_calls=[]),
        ]
    )
    tool = _FakeTool(error=RuntimeError("rate limited"))

    postings, errors, stats = collect_postings(_plan(), llm=model, tool=tool)

    assert postings == []
    assert any("rate limited" in error for error in errors)
    assert stats.unique_postings == 0
    assert len(tool.calls) == 1


def test_collect_postings_stops_when_model_makes_no_tool_calls():
    model = _FakeModel([AIMessage(content="no calls", tool_calls=[])])
    tool = _FakeTool([_row(1)])

    postings, errors, stats = collect_postings(_plan(), llm=model, tool=tool)

    assert postings == []
    assert errors == []
    assert stats.unique_postings == 0
    assert tool.calls == []


def test_collect_postings_reports_rejected_and_duplicate_rows():
    model = _FakeModel(
        [
            AIMessage(content="", tool_calls=[_tool_call()]),
            AIMessage(content="done", tool_calls=[]),
        ]
    )
    tool = _FakeTool([_row(1), _row(1), {"title": "missing id"}])

    postings, errors, stats = collect_postings(_plan(), llm=model, tool=tool)

    assert [p.id for p in postings] == ["1"]
    assert errors == []
    assert stats.raw_results == 3
    assert stats.valid_postings == 2
    assert stats.rejected_postings == 1
    assert stats.duplicates_removed == 1
    assert stats.unique_postings == 1
