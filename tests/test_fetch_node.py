"""Tests for the fetch node: storage, dedupe, paging, broadening, errors, fallback."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from talent_scout import nodes
from talent_scout.models import FetchStats, Posting, SearchPlan


class FakeTool:
    def __init__(self, rows_by_page=None, error=None):
        self.rows_by_page = rows_by_page or {}
        self.error = error
        self.calls: list[dict] = []

    def invoke(self, payload: dict):
        self.calls.append(payload)
        if self.error is not None:
            raise self.error
        return self.rows_by_page.get(
            payload.get("page", 1), self.rows_by_page.get("default", [])
        )


def _plan(target: int = 100, variants=None) -> SearchPlan:
    return SearchPlan(
        title_variants=variants or ["Data Analyst"],
        location="Bangalore",
        days_back=30,
        target_postings=target,
        currency="INR",
    )


def _row(i: int, **overrides) -> dict:
    base = {
        "id": str(i),
        "title": "Data Analyst",
        "company": f"Company {i}",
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
    base.update(overrides)
    return base


@pytest.fixture(autouse=True)
def _configured(monkeypatch):
    monkeypatch.setattr(
        nodes, "get_settings", lambda: SimpleNamespace(adzuna_configured=True)
    )
    # Default: model-driven search returns nothing, so tests exercise the
    # deterministic fallback path unless they opt in to the agent.
    monkeypatch.setattr(nodes, "collect_postings", lambda plan: ([], [], FetchStats()))


def test_fetch_stores_postings_and_increments(monkeypatch):
    monkeypatch.setattr(nodes, "search_jobs", FakeTool({"default": [_row(1), _row(2)]}))

    out = nodes.fetch({"search_plan": _plan(target=10)})

    assert len(out["postings"]) == 2
    assert out["fetch_attempts"] == 1
    assert out["sightings"] == {"1": 1, "2": 1}
    assert out["errors"] == []
    assert out["fetch_stats"].raw_results == 2
    assert out["fetch_stats"].valid_postings == 2
    assert out["fetch_stats"].unique_postings == 2


def test_fetch_preserves_rejected_and_deduplicated_counts(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "search_jobs",
        FakeTool({"default": [_row(1), _row(2), {"title": "missing id"}]}),
    )

    out = nodes.fetch({"search_plan": _plan(target=10)})
    stats = out["fetch_stats"]

    assert stats.raw_results == 3
    assert stats.valid_postings == 2
    assert stats.rejected_postings == 1
    assert stats.duplicates_removed == 0
    assert stats.unique_postings == 2


def test_fetch_counts_duplicates_across_attempts(monkeypatch):
    monkeypatch.setattr(nodes, "search_jobs", FakeTool({"default": [_row(1), _row(2)]}))

    first = nodes.fetch({"search_plan": _plan(target=10)})
    second = nodes.fetch({**first, "search_plan": _plan(target=10)})

    stats = second["fetch_stats"]
    assert stats.raw_results == 4
    assert stats.valid_postings == 4
    assert stats.duplicates_removed == 2
    assert stats.unique_postings == 2


def test_fetch_dedupes_across_attempts(monkeypatch):
    monkeypatch.setattr(nodes, "search_jobs", FakeTool({"default": [_row(1), _row(2)]}))

    first = nodes.fetch({"search_plan": _plan(target=10)})
    second = nodes.fetch({**first, "search_plan": _plan(target=10)})

    assert len(second["postings"]) == 2  # ids 1 and 2 are not appended twice
    assert second["sightings"]["1"] == 2
    assert second["fetch_attempts"] == 2


def test_fetch_records_errors_without_crashing(monkeypatch):
    monkeypatch.setattr(nodes, "search_jobs", FakeTool(error=RuntimeError("boom")))

    out = nodes.fetch({"search_plan": _plan(target=10)})

    assert out["postings"] == []
    assert out["fetch_attempts"] == 1
    assert any("boom" in error for error in out["errors"])


def test_fetch_pages_until_target(monkeypatch):
    page1 = [_row(i) for i in range(50)]
    page2 = [_row(i) for i in range(50, 100)]
    tool = FakeTool({1: page1, 2: page2})
    monkeypatch.setattr(nodes, "search_jobs", tool)

    out = nodes.fetch({"search_plan": _plan(target=100)})

    assert len(out["postings"]) == 100
    assert len(tool.calls) == 2
    assert tool.calls[0]["results_per_page"] == 50
    assert tool.calls[0]["page"] == 1
    assert tool.calls[1]["page"] == 2


def test_retry_broadens_variant_and_window(monkeypatch):
    tool = FakeTool({"default": [_row(1)]})
    monkeypatch.setattr(nodes, "search_jobs", tool)
    plan = _plan(target=10, variants=["Data Analyst", "Business Analyst"])

    nodes.fetch({"search_plan": plan})  # attempt 0
    nodes.fetch({"search_plan": plan, "fetch_attempts": 1})  # attempt 1

    assert tool.calls[0]["query"] == "Data Analyst"
    assert tool.calls[0]["max_days_old"] == 30
    assert tool.calls[1]["query"] == "Business Analyst"
    assert tool.calls[1]["max_days_old"] == 60


def test_fetch_falls_back_to_stub_when_unconfigured(monkeypatch):
    monkeypatch.setattr(
        nodes, "get_settings", lambda: SimpleNamespace(adzuna_configured=False)
    )

    out = nodes.fetch({"search_plan": _plan(target=100)})

    assert len(out["postings"]) == 3
    assert all(p.source == "stub" for p in out["postings"])
    assert any("not configured" in error for error in out["errors"])


def test_fetch_uses_model_driven_search_on_first_attempt(monkeypatch):
    posting = Posting(id="model-1", title="Data Analyst")
    monkeypatch.setattr(
        nodes,
        "collect_postings",
        lambda plan: (
            [posting],
            [],
            FetchStats(raw_results=1, valid_postings=1, unique_postings=1),
        ),
    )
    tool = FakeTool({"default": [_row(1)]})
    monkeypatch.setattr(nodes, "search_jobs", tool)

    out = nodes.fetch({"search_plan": _plan(target=10)})

    assert [p.id for p in out["postings"]] == ["model-1"]
    assert tool.calls == []  # deterministic search was not needed


def test_fetch_surfaces_model_search_errors_and_falls_back(monkeypatch):
    monkeypatch.setattr(
        nodes, "collect_postings", lambda plan: ([], ["tool exploded"], FetchStats())
    )
    monkeypatch.setattr(nodes, "search_jobs", FakeTool({"default": [_row(1)]}))

    out = nodes.fetch({"search_plan": _plan(target=10)})

    assert any("tool exploded" in error for error in out["errors"])
    assert [p.id for p in out["postings"]] == ["1"]  # deterministic fallback


def test_fetch_filters_off_target_titles_and_records_audit(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "search_jobs",
        FakeTool(
            {
                "default": [
                    _row(1, title="Software Engineer"),
                    _row(2, title="Building Automation Systems Engineer"),
                    _row(3, title="Tax Credit Property Manager"),
                    _row(4, title="Backend Developer"),
                ]
            }
        ),
    )
    plan = _plan(
        target=10,
        variants=["Software Engineer", "Software Developer", "Engineer"],
    )
    plan = plan.model_copy(update={"location": "Austin, Texas"})

    out = nodes.fetch({"search_plan": plan})

    assert [p.id for p in out["postings"]] == ["1", "4"]
    stats = out["fetch_stats"]
    assert stats.raw_results == 4
    assert stats.valid_postings == 4
    assert stats.unique_postings == 4
    assert stats.irrelevant_postings == 2
    assert stats.relevant_postings == 2
    assert "Building Automation Systems Engineer" in stats.off_target_titles
    assert "Tax Credit Property Manager" in stats.off_target_titles


def test_route_after_fetch_stops_when_enough_unique_seen(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "search_jobs",
        FakeTool({"default": [_row(i, title="Data Analyst") for i in range(10)]}),
    )
    # Target 10, but relevance may reduce relevant count; unique seen meets target.
    out = nodes.fetch({"search_plan": _plan(target=10)})

    assert out["fetch_stats"].unique_postings == 10
    assert out["last_fetch_new_unique"] == 10
    assert nodes.route_after_fetch({**out, "search_plan": _plan(target=10)}) == "analyze"


def test_route_after_fetch_stops_when_unique_inspected_even_if_relevant_low(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "search_jobs",
        FakeTool(
            {
                "default": [
                    _row(1, title="Software Engineer"),
                    _row(2, title="Building Automation Systems Engineer"),
                    _row(3, title="Tax Credit Property Manager"),
                    _row(4, title="Backend Developer"),
                ]
            }
        ),
    )
    plan = _plan(target=4, variants=["Software Engineer", "Software Developer", "Engineer"])
    plan = plan.model_copy(update={"location": "Austin, Texas"})
    out = nodes.fetch({"search_plan": plan})

    assert out["fetch_stats"].relevant_postings == 2
    assert out["fetch_stats"].unique_postings == 4
    # Relevant is below target, but we've already inspected enough unique postings.
    assert nodes.route_after_fetch({**out, "search_plan": plan}) == "analyze"


def test_route_after_fetch_stops_when_no_new_unique(monkeypatch):
    monkeypatch.setattr(nodes, "search_jobs", FakeTool({"default": [_row(1)]}))
    first = nodes.fetch({"search_plan": _plan(target=10)})
    second = nodes.fetch({**first, "search_plan": _plan(target=10)})

    assert second["last_fetch_new_unique"] == 0
    # Even though relevant count is below target, no progress means stop.
    assert nodes.route_after_fetch({**second, "search_plan": _plan(target=10)}) == "analyze"


def test_route_after_fetch_retries_when_below_target_and_making_progress():
    state = {
        "search_plan": _plan(target=10),
        "postings": [Posting(id="1", title="Data Analyst")],
        "fetch_attempts": 1,
        "fetch_stats": FetchStats(raw_results=1, valid_postings=1, unique_postings=1, relevant_postings=1),
        "last_fetch_new_unique": 1,
    }

    assert nodes.route_after_fetch(state) == "fetch"
