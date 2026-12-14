"""Tests for the analyze node's skills integration (extraction is mocked)."""

from __future__ import annotations

from talent_scout import nodes
from talent_scout.models import (
    HiringRequest,
    Posting,
    SalaryPeriod,
    SearchPlan,
    SkillCount,
)


def _state(**overrides):
    base = {
        "request": HiringRequest(
            role="Data Analyst", location="Bangalore", currency="INR"
        ),
        "search_plan": SearchPlan(
            title_variants=["Data Analyst"],
            location="Bangalore",
            days_back=30,
            target_postings=10,
            currency="INR",
        ),
        "postings": [
            Posting(
                id="1",
                title="Data Analyst",
                salary_min=100_000,
                salary_max=100_000,
                salary_currency="INR",
                salary_period=SalaryPeriod.year,
            ),
            Posting(id="2", title="Data Analyst"),
        ],
    }
    base.update(overrides)
    return base


def test_analyze_node_includes_extracted_skills(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "extract_skills",
        lambda postings: ([SkillCount(skill="SQL", count=2)], 1),
    )

    out = nodes.analyze(_state())

    assert out["analysis"].skills[0].skill == "SQL"
    assert out["analysis"].skills[0].count == 2
    assert out["analysis"].batch_count == 1
    assert out["analysis"].compensation.median == 100_000
    assert [item.posting_id for item in out["evidence"]] == ["1", "2"]


def test_analyze_node_survives_skill_failure(monkeypatch):
    def boom(_postings):
        raise RuntimeError("llm down")

    monkeypatch.setattr(nodes, "extract_skills", boom)

    out = nodes.analyze(_state())

    assert out["analysis"].skills == []
    assert any("llm down" in error for error in out["errors"])


def test_analyze_node_skips_extraction_without_postings(monkeypatch):
    calls = []

    def fake_extract(postings):
        calls.append(postings)
        return [], 0

    monkeypatch.setattr(nodes, "extract_skills", fake_extract)

    out = nodes.analyze(_state(postings=[]))

    assert calls == []
    assert out["analysis"].postings_analyzed == 0
    assert out["analysis"].batch_count == 1
    assert out["evidence"] == []
