"""Structural and human-in-the-loop tests for the compiled graph (no network)."""

from __future__ import annotations

from langgraph.types import Command

from talent_scout import nodes
from talent_scout.graph import build_graph
from talent_scout.models import (
    Clarification,
    CompensationAnalysis,
    DemandAnalysis,
    FetchStats,
    HiringOutlook,
    HiringRequest,
    MarketAnalysis,
    MarketBrief,
    Posting,
    Recommendation,
    RunNotes,
    SalaryPeriod,
    SearchPlan,
)


def test_graph_has_the_approval_node_between_plan_and_fetch() -> None:
    graph = build_graph().get_graph()
    node_names = set(graph.nodes)
    assert {
        "intake",
        "clarify",
        "plan",
        "approve_plan",
        "fetch",
        "analyze",
        "brief",
    } <= node_names

    edges = {(edge.source, edge.target) for edge in graph.edges}
    assert ("plan", "approve_plan") in edges
    assert ("approve_plan", "fetch") in edges


def test_graph_pauses_twice_and_uses_the_edited_plan(monkeypatch) -> None:
    fetched: dict = {}

    def fake_intake(_state):
        return {
            "clarifications": [Clarification(question="Which discipline?")],
            "status": "intake: needs clarification",
        }

    def fake_plan(_state):
        return {
            "search_plan": SearchPlan(
                title_variants=["Software Engineer"],
                location="Austin",
                days_back=30,
                target_postings=1,
                currency="USD",
            ),
            "postings": [],
            "sightings": {},
            "fetch_attempts": 0,
            "status": "planned",
        }

    def fake_fetch(state):
        fetched["plan"] = state["search_plan"]
        return {
            "postings": [Posting(id="1", title="Software Engineer")],
            "sightings": {"1": 1},
            "fetch_attempts": 1,
            "status": "fetched",
        }

    def fake_analyze(state):
        return {
            "analysis": MarketAnalysis(
                demand=DemandAnalysis(total_postings=1),
                compensation=CompensationAnalysis(period=SalaryPeriod.year),
                postings_analyzed=1,
                batch_count=1,
            ),
            "errors": state.get("errors") or [],
            "status": "analysed",
        }

    def fake_brief(state):
        brief = MarketBrief(
            summary="One posting.",
            insights=[],
            recommendations=Recommendation(
                suggested_title="Software Engineer",
                salary_band="n/a",
                top_skills=[],
            ),
            hiring_outlook=HiringOutlook.competitive,
            outlook_reason="test",
            run_notes=RunNotes(postings_analyzed=1),
        )
        return {
            "brief": brief,
            "run_notes": brief.run_notes,
            "errors": state.get("errors") or [],
            "status": "briefed",
        }

    monkeypatch.setattr(nodes, "intake", fake_intake)
    monkeypatch.setattr(nodes, "plan", fake_plan)
    monkeypatch.setattr(nodes, "fetch", fake_fetch)
    monkeypatch.setattr(nodes, "analyze", fake_analyze)
    monkeypatch.setattr(nodes, "brief", fake_brief)

    graph = build_graph()
    config = {"configurable": {"thread_id": "two-pause-test"}}
    state = graph.invoke(
        {"request": HiringRequest(role="Engineer", location="Texas")}, config
    )

    clarification = state["__interrupt__"][0].value
    assert clarification["type"] == "clarification"
    assert clarification["questions"] == ["Which discipline?"]

    state = graph.invoke(Command(resume=["Software"]), config)

    approval = state["__interrupt__"][0].value
    assert approval["type"] == "plan_approval"
    edited = dict(approval["search_plan"])
    edited["location"] = "Dallas"
    edited["target_postings"] = 1

    state = graph.invoke(Command(resume={"search_plan": edited}), config)

    assert state["plan_approved"] is True
    assert state["search_plan"].location == "Dallas"
    assert state["clarifications"][0].answer == "Software"
    assert fetched["plan"].location == "Dallas"
    assert state["status"] == "briefed"


def test_rejected_plan_pauses_again_before_fetch(monkeypatch) -> None:
    fetched: list[str] = []

    monkeypatch.setattr(nodes, "intake", lambda state: {"status": "clear"})

    def fake_plan(_state):
        return {
            "search_plan": SearchPlan(
                title_variants=["Data Analyst"],
                location="Bangalore",
                days_back=30,
                target_postings=1,
                currency="INR",
            ),
            "postings": [],
            "sightings": {},
            "fetch_attempts": 0,
            "status": "planned",
        }

    def fake_fetch(state):
        fetched.append(state["search_plan"].location)
        return {
            "postings": [Posting(id="1", title="Data Analyst")],
            "sightings": {"1": 1},
            "fetch_stats": FetchStats(
                raw_results=1, valid_postings=1, unique_postings=1
            ),
            "fetch_attempts": 1,
            "status": "fetched",
        }

    def fake_analyze(state):
        return {
            "analysis": MarketAnalysis(
                demand=DemandAnalysis(total_postings=1),
                compensation=CompensationAnalysis(period=SalaryPeriod.year),
                postings_analyzed=1,
                batch_count=1,
            ),
            "evidence": [],
            "errors": state.get("errors") or [],
            "status": "analysed",
        }

    def fake_brief(state):
        brief = MarketBrief(
            summary="One posting.",
            insights=[],
            recommendations=Recommendation(
                suggested_title="Data Analyst", salary_band="n/a"
            ),
            hiring_outlook=HiringOutlook.competitive,
            outlook_reason="test",
            run_notes=RunNotes(postings_analyzed=1),
        )
        return {"brief": brief, "run_notes": brief.run_notes, "status": "briefed"}

    monkeypatch.setattr(nodes, "plan", fake_plan)
    monkeypatch.setattr(nodes, "fetch", fake_fetch)
    monkeypatch.setattr(nodes, "analyze", fake_analyze)
    monkeypatch.setattr(nodes, "brief", fake_brief)

    graph = build_graph()
    config = {"configurable": {"thread_id": "reject-plan-test"}}
    state = graph.invoke(
        {"request": HiringRequest(role="Data Analyst", location="Bangalore")},
        config,
    )

    assert state["__interrupt__"][0].value["type"] == "plan_approval"

    state = graph.invoke(Command(resume={"approved": False}), config)

    assert fetched == []  # nothing is fetched without an approved plan
    approval = state["__interrupt__"][0].value
    assert approval["type"] == "plan_approval"
    assert approval["warnings"]

    state = graph.invoke(Command(resume={"approved": True}), config)

    assert fetched == ["Bangalore"]
    assert state["plan_approved"] is True
    assert state["status"] == "briefed"
