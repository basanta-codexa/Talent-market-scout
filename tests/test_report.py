"""Tests for the deterministic Markdown renderer (no network)."""

from __future__ import annotations

from datetime import date

from talent_scout.models import (
    Clarification,
    CompensationAnalysis,
    Confidence,
    DemandAnalysis,
    EmployerCount,
    HiringOutlook,
    HiringRequest,
    Insight,
    MarketAnalysis,
    MarketBrief,
    Recommendation,
    RunNotes,
    SalaryPeriod,
    SearchPlan,
    SkillCount,
)
from talent_scout.report import brief_to_markdown


def _analysis() -> MarketAnalysis:
    return MarketAnalysis(
        demand=DemandAnalysis(
            total_postings=12,
            recent_postings=10,
            top_employers=[EmployerCount(employer="Acme", count=3)],
        ),
        compensation=CompensationAnalysis(
            currency="INR",
            period=SalaryPeriod.year,
            median=1_000_000,
            p25=800_000,
            p75=1_300_000,
            disclosed_share=0.25,
            sample_size=3,
        ),
        skills=[SkillCount(skill="SQL", count=9)],
        postings_analyzed=12,
        batch_count=1,
    )


def _brief() -> MarketBrief:
    return MarketBrief(
        summary="A steady market.",
        insights=[
            Insight(
                statement="SQL dominates.",
                confidence=Confidence.high,
                supporting_postings=9,
            )
        ],
        recommendations=Recommendation(
            suggested_title="Data Analyst",
            salary_band="INR 800,000 - 1,300,000 per year",
            top_skills=["SQL", "Python"],
        ),
        hiring_outlook=HiringOutlook.competitive,
        outlook_reason="Many employers are hiring.",
        run_notes=RunNotes(
            questions_asked=["Seniority?"],
            answers_given=["Mid-level"],
            postings_analyzed=12,
            assumptions=["Salaries are annualised."],
        ),
    )


def _markdown(**overrides) -> str:
    kwargs = {
        "request": HiringRequest(role="Data Analyst", location="Bangalore"),
        "search_plan": SearchPlan(
            title_variants=["Data Analyst", "Business Analyst"],
            location="Bangalore",
            days_back=30,
            target_postings=25,
            currency="INR",
        ),
        "analysis": _analysis(),
        "brief": _brief(),
        "clarifications": [Clarification(question="Seniority?", answer="Mid-level")],
        "errors": [],
        "generated_on": date(2026, 12, 13),
    }
    kwargs.update(overrides)
    return brief_to_markdown(**kwargs)


def test_markdown_has_all_sections():
    text = _markdown()

    for heading in [
        "# Talent Market Brief — Data Analyst in Bangalore",
        "## Summary",
        "## Market snapshot",
        "## Most requested skills",
        "## Employers hiring most",
        "## Key insights",
        "## Recommendations",
        "## Hiring outlook",
        "## Questions asked and answers given",
        "## Assumptions and run notes",
    ]:
        assert heading in text


def test_markdown_formats_numbers_and_evidence():
    text = _markdown()

    assert "| Median annual salary (advertised) | INR 1,000,000 |" in text
    assert "| Middle 50% (advertised) | INR 800,000 – INR 1,300,000 |" in text
    assert "| Postings disclosing advertised pay | 25% (3 usable) |" in text
    assert "| SQL | 9 |" in text
    assert "**[high]** SQL dominates. *(9 posting(s))*" in text
    assert "**Competitive** — Many employers are hiring." in text
    assert "**Q:** Seniority?" in text
    assert "**A:** Mid-level" in text


def test_markdown_marks_clear_requests_and_warnings():
    text = _markdown(clarifications=[], errors=["Adzuna fetch failed"])

    assert "no clarification was needed" in text
    assert "## Run warnings" in text
    assert "Adzuna fetch failed" in text


def test_markdown_handles_missing_salary():
    analysis = _analysis().model_copy(
        update={
            "compensation": CompensationAnalysis(
                currency=None,
                period=SalaryPeriod.year,
                disclosed_share=0.0,
                sample_size=0,
            )
        }
    )
    text = _markdown(analysis=analysis)

    assert "| Median annual salary (advertised) | n/a |" in text


def test_markdown_reports_predicted_pay_separately():
    analysis = _analysis().model_copy(
        update={
            "compensation": CompensationAnalysis(
                currency="INR",
                period=SalaryPeriod.year,
                median=1_000_000,
                p25=800_000,
                p75=1_300_000,
                disclosed_share=0.25,
                sample_size=3,
                predicted_share=0.5,
                predicted_sample_size=6,
            )
        }
    )
    text = _markdown(analysis=analysis)

    assert "| Postings with predicted pay (excluded) | 50% (6) |" in text
