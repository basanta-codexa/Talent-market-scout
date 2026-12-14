"""End-to-end evidence contract: every cited ID must exist in the register.

These tests tie the analysis IDs, the compact evidence register and the brief
together. They do not touch the network or an LLM beyond a fake draft.
"""

from __future__ import annotations

from datetime import date

from talent_scout.analysis import analyze_postings, build_evidence
from talent_scout.brief import BriefDraft, generate_brief
from talent_scout.models import (
    Confidence,
    HiringOutlook,
    Insight,
    Posting,
    Recommendation,
    SalaryPeriod,
    SkillCount,
)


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


def _postings() -> list[Posting]:
    thin = [
        Posting(
            id="10",
            title="Data Analyst",
            company="Acme",
            location="Bangalore",
            salary_min=100_000,
            salary_max=100_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
            created=date(2026, 12, 1),
            url="https://example.com/job/10",
        ),
        Posting(
            id="11",
            title="Data Analyst",
            company="Beta",
            location="Bangalore",
            salary_min=200_000,
            salary_max=200_000,
            salary_currency="INR",
            salary_period=SalaryPeriod.year,
            created=date(2026, 11, 1),
            url="https://example.com/job/11",
        ),
        Posting(
            id="12",
            title="Data Analyst",
            company="Acme",
            location="Bangalore",
            created=date(2026, 12, 5),
            url="https://example.com/job/12",
        ),
    ]
    return thin


def _draft() -> BriefDraft:
    return BriefDraft(
        summary="Compact market.",
        insights=[
            Insight(
                statement="SQL appears in several postings.",
                confidence=Confidence.medium,
                supporting_postings=2,
                evidence_ids=["10", "unknown"],
            ),
            Insight(
                statement="Acme is hiring.",
                confidence=Confidence.low,
                supporting_postings=2,
                evidence_ids=["999"],
            ),
        ],
        recommendations=Recommendation(suggested_title="Data Analyst", salary_band="n/a"),
        hiring_outlook=HiringOutlook.competitive,
        outlook_reason="Some employers are hiring.",
        outlook_evidence_ids=["not-real"],
    )


def test_every_cited_id_resolves_to_a_registered_posting():
    postings = _postings()
    analysis = analyze_postings(
        postings,
        target_currency="INR",
        skills=[
            SkillCount(skill="SQL", count=2, posting_ids=["10", "12"]),
        ],
    )
    evidence = build_evidence(postings)
    valid = {item.posting_id for item in evidence}

    brief = generate_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=analysis,
        questions=[],
        answers=[],
        assumptions=[],
        evidence=evidence,
        llm=_FakeLLM(_draft()),
    )

    cited = {posting_id for insight in brief.insights for posting_id in insight.evidence_ids}
    cited |= set(brief.outlook_evidence_ids)

    assert cited  # the brief is never left without traceable evidence
    assert cited <= valid
    assert "unknown" not in cited
    assert "999" not in cited
    assert "not-real" not in cited


def test_supporting_count_covers_the_postings_it_cites():
    postings = _postings()
    analysis = analyze_postings(postings, target_currency="INR")
    evidence = build_evidence(postings)

    brief = generate_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=analysis,
        questions=[],
        answers=[],
        assumptions=[],
        evidence=evidence,
        llm=_FakeLLM(_draft()),
    )

    for insight in brief.insights:
        assert insight.supporting_postings >= len(insight.evidence_ids)
        assert insight.supporting_postings <= analysis.postings_analyzed


def test_analysis_ids_all_come_from_the_register():
    postings = _postings()
    analysis = analyze_postings(
        postings,
        target_currency="INR",
        skills=[SkillCount(skill="SQL", count=2, posting_ids=["10", "12"])],
    )
    valid = {item.posting_id for item in build_evidence(postings)}

    assert set(analysis.demand.posting_ids) <= valid
    assert set(analysis.demand.recent_posting_ids) <= valid
    assert set(analysis.compensation.posting_ids) <= valid
    for employer in analysis.demand.top_employers:
        assert set(employer.posting_ids) <= valid
    for skill in analysis.skills:
        assert set(skill.posting_ids) <= valid
    for observation in analysis.compensation.salary_observations:
        assert observation.posting_id in valid
