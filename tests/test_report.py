"""Tests for the deterministic Markdown renderer (no network)."""

from __future__ import annotations

from datetime import date

from talent_scout.models import (
    Clarification,
    CompensationAnalysis,
    Confidence,
    DemandAnalysis,
    EmployerCount,
    FetchStats,
    HiringOutlook,
    HiringRequest,
    Insight,
    MarketAnalysis,
    MarketBrief,
    PostingEvidence,
    Recommendation,
    RunNotes,
    SalaryObservation,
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
            top_employers=[
                EmployerCount(
                    employer="Acme", count=3, posting_ids=["1", "2", "3"]
                )
            ],
            posting_ids=[str(i) for i in range(1, 13)],
            recent_posting_ids=[str(i) for i in range(1, 11)],
        ),
        compensation=CompensationAnalysis(
            currency="INR",
            period=SalaryPeriod.year,
            median=1_000_000,
            p25=800_000,
            p75=1_300_000,
            disclosed_share=0.25,
            sample_size=3,
            posting_ids=["1", "2", "3"],
            salary_observations=[
                SalaryObservation(
                    posting_id="1",
                    annual_salary=800_000,
                    currency="INR",
                    period=SalaryPeriod.year,
                ),
                SalaryObservation(
                    posting_id="2",
                    annual_salary=1_000_000,
                    currency="INR",
                    period=SalaryPeriod.year,
                ),
            ],
        ),
        skills=[
            SkillCount(skill="SQL", count=9, posting_ids=[str(i) for i in range(1, 10)])
        ],
        postings_analyzed=12,
        batch_count=1,
    )


def _evidence() -> list[PostingEvidence]:
    return [
        PostingEvidence(
            posting_id=str(i),
            title=f"Data Analyst {i}",
            employer="Acme",
            location="Bangalore",
            published_date=date(2026, 12, i),
            url=f"https://example.com/job/{i}",
        )
        for i in range(1, 4)
    ]


def _brief() -> MarketBrief:
    return MarketBrief(
        summary="A steady market.",
        insights=[
            Insight(
                statement="SQL dominates.",
                confidence=Confidence.high,
                supporting_postings=9,
                evidence_ids=["1", "2"],
            )
        ],
        recommendations=Recommendation(
            suggested_title="Data Analyst",
            salary_band="INR 800,000 - 1,300,000 per year",
            top_skills=["SQL", "Python"],
        ),
        hiring_outlook=HiringOutlook.competitive,
        outlook_reason="Many employers are hiring.",
        outlook_evidence_ids=["3"],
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
        "evidence": _evidence(),
        "fetch_stats": FetchStats(
            raw_results=40,
            valid_postings=38,
            rejected_postings=2,
            duplicates_removed=26,
            unique_postings=12,
        ),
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
        "## Fetch audit",
        "## Appendix: evidence register",
    ]:
        assert heading in text


def test_markdown_formats_numbers_and_evidence():
    text = _markdown()

    assert "| Median annual salary (advertised) | INR 1,000,000 |" in text
    assert "| Middle 50% (advertised) | INR 800,000 – INR 1,300,000 |" in text
    assert "| Postings disclosing advertised pay | 25% (3 usable) |" in text
    assert "| SQL | 9 |" in text
    assert (
        "**[high]** SQL dominates. *(9 posting(s); evidence: "
        "[1](https://example.com/job/1), [2](https://example.com/job/2))*" in text
    )
    assert "**Competitive** — Many employers are hiring." in text
    assert "**Q:** Seniority?" in text
    assert "**A:** Mid-level" in text


def test_markdown_renders_fetch_audit():
    text = _markdown()

    assert "## Fetch audit" in text
    assert "| Raw API results | 40 |" in text
    assert "| Valid postings | 38 |" in text
    assert "| Rejected (malformed) | 2 |" in text
    assert "| Duplicates removed | 26 |" in text
    assert "| Unique postings seen | 12 |" in text
    assert "| Relevant postings analysed | 12 |" in text


def test_markdown_links_salary_observations_to_postings():
    text = _markdown()

    assert "### Salary observations (advertised)" in text
    assert "| [1](https://example.com/job/1) | INR 800,000 / year |" in text
    assert "| [2](https://example.com/job/2) | INR 1,000,000 / year |" in text


def test_markdown_renders_evidence_register_appendix():
    text = _markdown()

    assert "## Appendix: evidence register" in text
    assert (
        "| 1 | Acme | Data Analyst 1 | 2026-12-01 | n/a | adzuna | "
        "[open](https://example.com/job/1) |" in text
    )
    assert "| 3 | Acme | Data Analyst 3 | 2026-12-03 | n/a | adzuna |" in text


def test_markdown_flags_evidence_not_in_the_register():
    text = _markdown()

    assert "Evidence: [3](https://example.com/job/3)" in text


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
