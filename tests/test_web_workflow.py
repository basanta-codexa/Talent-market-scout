from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import pytest
from starlette.testclient import TestClient

from talent_scout.models import (
    Clarification,
    CompensationAnalysis,
    DemandAnalysis,
    EmployerCount,
    FetchStats,
    HiringOutlook,
    HiringRequest,
    MarketAnalysis,
    MarketBrief,
    Recommendation,
    RunNotes,
    SalaryPeriod,
    SearchPlan,
    SkillCount,
)
from talent_scout.web.app import app
from talent_scout.web import service
from talent_scout.web.service import RunRecord


@pytest.fixture(autouse=True)
def _clean_service():
    service.reset_for_tests()
    yield
    service.reset_for_tests()


@pytest.fixture()
def client():
    return TestClient(app)


def _plan() -> SearchPlan:
    return SearchPlan(
        title_variants=["Data Analyst", "Business Analyst"],
        location="Bangalore",
        days_back=30,
        target_postings=25,
        currency="INR",
    )


def _analysis() -> MarketAnalysis:
    return MarketAnalysis(
        demand=DemandAnalysis(
            total_postings=10,
            recent_postings=8,
            distinct_employers=4,
            top_employers=[EmployerCount(employer="Acme", count=3, posting_ids=["1", "2", "3"])],
            posting_ids=["1", "2", "3"],
            recent_posting_ids=["1", "2"],
        ),
        compensation=CompensationAnalysis(
            currency="INR",
            period=SalaryPeriod.year,
            median=1200000.0,
            p25=1000000.0,
            p75=1500000.0,
            disclosed_share=0.2,
            sample_size=2,
            predicted_share=0.0,
            predicted_sample_size=0,
            posting_ids=["1"],
            salary_observations=[],
        ),
        skills=[SkillCount(skill="SQL", count=5, posting_ids=["1", "2", "3", "4", "5"])],
        postings_analyzed=10,
        batch_count=1,
    )


def _brief() -> MarketBrief:
    return MarketBrief(
        summary="Demand is steady for Data Analysts in Bangalore.",
        insights=[],
        recommendations=Recommendation(
            suggested_title="Data Analyst",
            salary_band="INR 10-15 LPA",
            top_skills=["SQL", "Python"],
        ),
        hiring_outlook=HiringOutlook.competitive,
        outlook_reason=" postings show steady demand.",
        outlook_evidence_ids=["1", "2"],
        run_notes=RunNotes(
            questions_asked=[],
            answers_given=[],
            postings_analyzed=10,
            assumptions=["Sample is limited."],
        ),
    )


def _record(status, **state_extra) -> RunRecord:
    now = datetime.now(timezone.utc)
    state = {
        "request": HiringRequest(role="Data Analyst", location="Bangalore"),
        "search_plan": _plan(),
        "analysis": _analysis(),
        "brief": _brief(),
        "evidence": [],
        "fetch_stats": FetchStats(raw_results=10, valid_postings=10, unique_postings=10, relevant_postings=10),
        "clarifications": [],
        "errors": [],
        "status": "briefed",
    }
    state.update(state_extra)
    interrupt = None
    if status == "clarification_required":
        interrupt = {"type": "clarification", "questions": ["What seniority level?", "Which city?"]}
        state = {"request": HiringRequest(role="Engineer", location="Texas")}
    elif status == "plan_approval_required":
        interrupt = {"type": "plan_approval", "search_plan": _plan().model_dump(mode="json"), "warnings": []}
        state = {"request": HiringRequest(role="Data Analyst", location="Bangalore"), "search_plan": _plan()}
    return RunRecord(
        thread_id="t123",
        created_at=now,
        updated_at=now,
        status=status,
        request=state["request"],
        state=state,
        interrupt=interrupt,
        error=None,
    )


def test_new_analysis_page_renders(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "New market analysis" in res.text
    assert 'name="role"' in res.text
    assert 'name="location"' in res.text


def test_new_analysis_requires_role_and_location(client):
    res = client.post("/runs", data={"role": "", "location": "", "work_mode": "unspecified"})
    assert res.status_code == 400
    assert "Job title is required" in res.text
    assert "Location is required" in res.text


def test_start_run_redirects_to_run_page(client, monkeypatch):
    monkeypatch.setattr(service, "start_run", lambda request: _record("plan_approval_required"))
    res = client.post(
        "/runs",
        data={"role": "Data Analyst", "location": "Bangalore", "work_mode": "unspecified"},
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert res.headers["location"] == "/runs/t123"


def test_clarification_page_renders_questions(client, monkeypatch):
    monkeypatch.setattr(service, "get_run", lambda tid: _record("clarification_required"))
    res = client.get("/runs/t123")
    assert res.status_code == 200
    assert "Clarify the hiring request" in res.text
    assert "What seniority level?" in res.text
    assert "Which city?" in res.text


def test_clarification_submit_resumes_same_thread(client, monkeypatch):
    seen = {}

    def fake_resume(thread_id, resume_value):
        seen["thread_id"] = thread_id
        seen["value"] = resume_value
        return _record("plan_approval_required")

    monkeypatch.setattr(service, "get_run", lambda tid: _record("clarification_required"))
    monkeypatch.setattr(service, "resume_run", fake_resume)

    res = client.post(
        "/runs/t123/clarification",
        data={"answer_0": "Software engineer", "answer_1": "Austin"},
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert seen["thread_id"] == "t123"
    assert seen["value"] == ["Software engineer", "Austin"]


def test_plan_approval_page_renders_plan(client, monkeypatch):
    monkeypatch.setattr(service, "get_run", lambda tid: _record("plan_approval_required"))
    res = client.get("/runs/t123")
    assert res.status_code == 200
    assert "Review search plan" in res.text
    assert "Data Analyst; Business Analyst" in res.text
    assert "Bangalore" in res.text


def test_plan_approval_invalid_edit_shows_error(client, monkeypatch):
    monkeypatch.setattr(service, "get_run", lambda tid: _record("plan_approval_required"))
    res = client.post(
        "/runs/t123/plan",
        data={
            "action": "approve",
            "title_variants": "",
            "location": "Bangalore",
            "days_back": "30",
            "target_postings": "25",
            "currency": "INR",
        },
    )
    assert res.status_code == 400
    assert "Enter at least one job title" in res.text


def test_plan_reject_resumes_with_approved_false(client, monkeypatch):
    seen = {}

    def fake_resume(thread_id, resume_value):
        seen["thread_id"] = thread_id
        seen["value"] = resume_value
        return _record("plan_approval_required")

    monkeypatch.setattr(service, "get_run", lambda tid: _record("plan_approval_required"))
    monkeypatch.setattr(service, "resume_run", fake_resume)

    res = client.post(
        "/runs/t123/plan",
        data={
            "action": "reject",
            "title_variants": "Data Analyst; Business Analyst",
            "location": "Bangalore",
            "days_back": "30",
            "target_postings": "25",
            "currency": "INR",
        },
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert seen["thread_id"] == "t123"
    assert seen["value"] == {"approved": False}


def test_completed_result_renders_and_downloads(client, monkeypatch):
    monkeypatch.setattr(service, "get_run", lambda tid: _record("completed"))
    page = client.get("/runs/t123")
    assert page.status_code == 200
    assert "Market brief" in page.text
    assert "Demand is steady for Data Analysts in Bangalore" in page.text
    assert "Download JSON" in page.text

    md = client.get("/runs/t123/download.md")
    assert md.status_code == 200
    assert "Data Analyst" in md.text

    js = client.get("/runs/t123/download.json")
    assert js.status_code == 200
    payload = js.json()
    assert payload["thread_id"] == "t123"
    assert payload["brief"]["hiring_outlook"] == "Competitive"
