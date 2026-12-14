"""Tests for brief generation (fake LLM, no network)."""

from __future__ import annotations

from talent_scout.brief import (
    BriefDraft,
    InsightDraft,
    build_assumptions,
    build_evidence_index,
    build_facts,
    fallback_brief,
    generate_brief,
)
from talent_scout.models import (
    CompensationAnalysis,
    Confidence,
    DemandAnalysis,
    EmployerCount,
    HiringOutlook,
    MarketAnalysis,
    PostingEvidence,
    Recommendation,
    SalaryPeriod,
    SkillCount,
)


def _analysis(**overrides) -> MarketAnalysis:
    base = MarketAnalysis(
        demand=DemandAnalysis(
            total_postings=20,
            recent_postings=15,
            distinct_employers=3,
            posting_ids=[str(i) for i in range(1, 21)],
            recent_posting_ids=[str(i) for i in range(1, 16)],
            top_employers=[
                EmployerCount(
                    employer="Acme", count=4, posting_ids=["1", "2", "3", "4"]
                )
            ],
        ),
        compensation=CompensationAnalysis(
            currency="INR",
            period=SalaryPeriod.year,
            median=1_000_000,
            p25=800_000,
            p75=1_200_000,
            disclosed_share=0.5,
            sample_size=10,
            posting_ids=[str(i) for i in range(1, 11)],
        ),
        skills=[
            SkillCount(
                skill="SQL", count=12, posting_ids=[str(i) for i in range(1, 13)]
            )
        ],
        postings_analyzed=20,
        batch_count=1,
    )
    return base.model_copy(update=overrides)


def _evidence() -> list[PostingEvidence]:
    return [
        PostingEvidence(
            posting_id=str(i),
            title=f"Data Analyst {i}",
            employer="Acme" if i <= 4 else "Other",
            url=f"https://example.com/job/{i}",
        )
        for i in range(1, 6)
    ]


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


def _draft() -> BriefDraft:
    return BriefDraft(
        summary="A solid market.",
        insights=[
            InsightDraft(
                statement="SQL is common.",
                supporting_postings=999,
            )
        ],
        recommendations=Recommendation(
            suggested_title="Data Analyst",
            salary_band="INR 8-12L",
            top_skills=["SQL"],
        ),
    )


def test_generate_brief_composes_run_notes_and_clamps_counts():
    brief = generate_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=_analysis(),
        questions=["Seniority?"],
        answers=["Mid-level"],
        assumptions=["test assumption"],
        llm=_FakeLLM(_draft()),
    )

    assert brief.run_notes.questions_asked == ["Seniority?"]
    assert brief.run_notes.answers_given == ["Mid-level"]
    assert brief.run_notes.postings_analyzed == 20
    assert brief.run_notes.assumptions == ["test assumption"]
    assert brief.insights[0].supporting_postings == 20  # clamped from 999
    assert brief.insights[0].confidence == Confidence.high
    assert brief.hiring_outlook == HiringOutlook.competitive


def test_build_assumptions_flags_shortfall_and_missing_salary():
    analysis = _analysis(
        compensation=CompensationAnalysis(
            currency="INR",
            period=SalaryPeriod.year,
            sample_size=0,
            disclosed_share=0.0,
        )
    )
    notes = build_assumptions(postings_count=5, target=25, analysis=analysis)
    joined = " ".join(notes).lower()

    assert "only 5 postings" in joined
    assert "no posting disclosed a usable salary" in joined


def test_build_assumptions_mentions_batches():
    analysis = _analysis(batch_count=3)
    notes = build_assumptions(postings_count=20, target=20, analysis=analysis)
    assert any("3 batches" in note for note in notes)


def test_build_assumptions_flags_predicted_salaries():
    analysis = _analysis(
        compensation=CompensationAnalysis(
            currency="INR",
            period=SalaryPeriod.year,
            median=1_000_000,
            sample_size=10,
            disclosed_share=0.5,
            predicted_share=0.25,
            predicted_sample_size=5,
        )
    )
    notes = build_assumptions(postings_count=20, target=20, analysis=analysis)
    assert any("predicted" in note.lower() for note in notes)


def test_build_facts_reports_predicted_pay_separately():
    analysis = _analysis(
        compensation=CompensationAnalysis(
            currency="INR",
            period=SalaryPeriod.year,
            median=1_000_000,
            sample_size=10,
            disclosed_share=0.5,
            predicted_share=0.25,
            predicted_sample_size=5,
        )
    )
    facts = build_facts(role="Data Analyst", location="Bangalore", analysis=analysis)

    assert "Predicted-pay postings (excluded from pay statistics): 5" in facts


def test_fallback_brief_is_complete():
    brief = fallback_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=_analysis(),
        questions=[],
        answers=[],
        assumptions=["x"],
    )

    assert brief.summary
    assert isinstance(brief.hiring_outlook, HiringOutlook)
    assert brief.recommendations.top_skills == ["SQL"]
    assert brief.insights[0].evidence_ids == [str(i) for i in range(1, 21)]
    assert brief.outlook_evidence_ids == [str(i) for i in range(1, 9)]
    assert brief.run_notes.assumptions[-1].lower().startswith(
        "brief generated by fallback"
    )


def test_evidence_index_only_contains_real_posting_ids():
    index = build_evidence_index(_analysis())

    assert "All posting IDs: 1, 2, 3" in index
    assert "Acme: 1, 2, 3, 4" in index
    assert "SQL: 1, 2, 3" in index


def test_generate_brief_drops_invented_evidence_ids():
    draft = _draft()
    draft.insights[0].evidence_ids = ["1", "invented", "2"]

    brief = generate_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=_analysis(),
        questions=[],
        answers=[],
        assumptions=[],
        evidence=_evidence(),
        llm=_FakeLLM(draft),
    )

    assert brief.insights[0].evidence_ids == ["1", "2", "3", "4", "5"]
    assert "invented" not in brief.insights[0].evidence_ids
    # Five real postings across two employers is medium confidence, not high.
    assert brief.insights[0].confidence == Confidence.medium


def test_generate_brief_links_insight_to_real_postings_when_model_omits_ids():
    draft = _draft()
    draft.insights[0].evidence_ids = ["not-a-posting"]

    brief = generate_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=_analysis(),
        questions=[],
        answers=[],
        assumptions=[],
        evidence=_evidence(),
        llm=_FakeLLM(draft),
    )

    # The statement mentions SQL, so the SQL postings that exist in the
    # register are attached; every ID is real.
    assert brief.insights[0].evidence_ids == ["1", "2", "3", "4", "5"]
    valid = {item.posting_id for item in _evidence()}
    assert set(brief.insights[0].evidence_ids) <= valid


def test_generate_brief_attaches_outlook_evidence_from_real_postings():
    brief = generate_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=_analysis(),
        questions=[],
        answers=[],
        assumptions=[],
        evidence=_evidence(),
        llm=_FakeLLM(_draft()),
    )

    assert brief.outlook_evidence_ids == ["1", "2", "3", "4", "5"]
    valid = {item.posting_id for item in _evidence()}
    assert set(brief.outlook_evidence_ids) <= valid


def test_generate_brief_without_evidence_register_keeps_model_ids():
    draft = _draft()
    draft.insights[0].evidence_ids = ["kept"]

    brief = generate_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=_analysis(),
        questions=[],
        answers=[],
        assumptions=[],
        llm=_FakeLLM(draft),
    )

    assert brief.insights[0].evidence_ids == ["kept"]


def test_generate_brief_scores_an_employer_claim_from_its_own_postings():
    draft = _draft()
    draft.insights[0] = InsightDraft(
        statement="Acme is hiring.", supporting_postings=4
    )

    brief = generate_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=_analysis(),
        questions=[],
        answers=[],
        assumptions=[],
        evidence=_evidence(),
        llm=_FakeLLM(draft),
    )

    # All four cited postings are Acme's, which is the claim itself, so this is
    # medium confidence rather than the single-employer low band.
    assert brief.insights[0].evidence_ids == ["1", "2", "3", "4"]
    assert brief.insights[0].confidence == Confidence.medium


def test_generate_brief_keeps_a_market_claim_with_one_employer_low():
    draft = _draft()
    draft.insights[0] = InsightDraft(
        statement="SQL is common.", supporting_postings=4
    )

    brief = generate_brief(
        role="Data Analyst",
        location="Bangalore",
        analysis=_analysis(),
        questions=[],
        answers=[],
        assumptions=[],
        evidence=_evidence(),
        llm=_FakeLLM(draft),
    )

    assert brief.insights[0].evidence_ids == ["1", "2", "3", "4"]
    assert brief.insights[0].confidence == Confidence.low
