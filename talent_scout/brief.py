"""Structured market-brief generation.

The model writes the judgement calls (summary, insights, recommendations,
outlook); we inject run notes deterministically so the "questions asked /
answers given / assumptions" section is always accurate. If the model call
fails, a factual fallback keeps the graph from crashing.
"""

from __future__ import annotations

from pydantic import BaseModel

from talent_scout.llm import structured_call
from talent_scout.models import (
    Confidence,
    HiringOutlook,
    Insight,
    MarketAnalysis,
    MarketBrief,
    Recommendation,
    RunNotes,
)

_SYSTEM_PROMPT = (
    "You are a labour-market analyst writing concise, evidence-backed briefs for "
    "recruiters. Use ONLY the facts provided; never invent numbers. Every insight "
    "must include a confidence tag and the number of postings supporting it. "
    "Confidence thresholds: high = consistent evidence across many postings "
    "(about 10+ postings or half the sample); medium = partial or mixed evidence "
    "(about 3-9 postings); low = thin evidence (1-2 postings or a single employer). "
    "Hiring outlook must be exactly one of Favourable, Competitive or Hard to fill, "
    "with a one-line reason drawn from the facts."
)


class BriefDraft(BaseModel):
    """What the model produces; run notes are added by us, not the model."""

    summary: str
    insights: list[Insight]
    recommendations: Recommendation
    hiring_outlook: HiringOutlook
    outlook_reason: str


def _fmt(value: float | None) -> str:
    return f"{value:,.0f}" if value is not None else "n/a"


def build_facts(role: str, location: str, analysis: MarketAnalysis) -> str:
    """Render the computed analysis as a compact facts block for the prompt."""
    demand = analysis.demand
    comp = analysis.compensation
    employers = (
        ", ".join(f"{e.employer} ({e.count})" for e in demand.top_employers) or "n/a"
    )
    skills = (
        ", ".join(f"{s.skill} ({s.count})" for s in analysis.skills) or "n/a"
    )
    return "\n".join(
        [
            f"Role: {role}",
            f"Location: {location}",
            f"Total postings analysed: {analysis.postings_analyzed}",
            f"Recent postings: {demand.recent_postings}",
            f"Top employers: {employers}",
            f"Salary currency: {comp.currency or 'unknown'}",
            f"Salary period: {comp.period.value}",
            f"Median annual salary: {_fmt(comp.median)}",
            f"Middle 50% (p25-p75): {_fmt(comp.p25)} - {_fmt(comp.p75)}",
            f"Share of postings disclosing advertised pay: {comp.disclosed_share:.0%}",
            f"Salary sample size: {comp.sample_size}",
            f"Predicted-pay postings (excluded from pay statistics): "
            f"{comp.predicted_sample_size}",
            f"Top skills (postings mentioning): {skills}",
            f"Batches analysed: {analysis.batch_count}",
        ]
    )


def build_assumptions(
    *, postings_count: int, target: int, analysis: MarketAnalysis
) -> list[str]:
    """Deterministic, honest assumptions to include in the run notes."""
    notes = ["Skills are counted once per posting; spelling variants are merged."]
    comp = analysis.compensation
    if comp.sample_size == 0:
        notes.append(
            "No posting disclosed a usable salary, so pay figures are unavailable."
        )
    else:
        notes.append(
            f"Salaries are annualised and reported in {comp.currency or 'the reported currency'}."
        )
    if comp.predicted_sample_size:
        notes.append(
            f"{comp.predicted_sample_size} posting(s) quoted predicted rather than "
            "advertised pay; they are excluded from the salary statistics."
        )
    if postings_count < target:
        notes.append(
            f"Only {postings_count} postings were found (target {target}); "
            "findings are directional."
        )
    if analysis.batch_count > 1:
        notes.append(f"Postings were analysed in {analysis.batch_count} batches.")
    return notes


def generate_brief(
    *,
    role: str,
    location: str,
    analysis: MarketAnalysis,
    questions: list[str],
    answers: list[str],
    assumptions: list[str],
    llm=None,
) -> MarketBrief:
    """Generate the brief with the LLM, then attach deterministic run notes."""
    facts = build_facts(role, location, analysis)

    draft = structured_call(
        BriefDraft,
        [
            ("system", _SYSTEM_PROMPT),
            ("human", f"Facts:\n{facts}\n\nWrite the brief now."),
        ],
        llm=llm,
    )

    # Guardrail: an insight cannot be supported by more postings than we analysed.
    insights = [
        insight.model_copy(
            update={
                "supporting_postings": min(
                    insight.supporting_postings, analysis.postings_analyzed
                )
            }
        )
        for insight in draft.insights
    ]

    run_notes = RunNotes(
        questions_asked=questions,
        answers_given=answers,
        postings_analyzed=analysis.postings_analyzed,
        assumptions=assumptions,
    )
    return MarketBrief(
        summary=draft.summary,
        insights=insights,
        recommendations=draft.recommendations,
        hiring_outlook=draft.hiring_outlook,
        outlook_reason=draft.outlook_reason,
        run_notes=run_notes,
    )


def fallback_brief(
    *,
    role: str,
    location: str,
    analysis: MarketAnalysis,
    questions: list[str],
    answers: list[str],
    assumptions: list[str],
) -> MarketBrief:
    """A factual brief used when the LLM call fails."""
    comp = analysis.compensation
    salary_band = "n/a"
    if comp.median is not None:
        currency = f"{comp.currency} " if comp.currency else ""
        salary_band = (
            f"{currency}{_fmt(comp.p25)} - {_fmt(comp.p75)} per {comp.period.value}"
        )

    insights = []
    if analysis.postings_analyzed:
        insights.append(
            Insight(
                statement=(
                    f"{analysis.postings_analyzed} postings were analysed for "
                    f"{role} in {location}."
                ),
                confidence=Confidence.low,
                supporting_postings=analysis.postings_analyzed,
            )
        )

    return MarketBrief(
        summary=(
            f"{analysis.postings_analyzed} postings were found for {role} in "
            f"{location}. Automated brief generation failed, so this shows the "
            "computed facts only."
        ),
        insights=insights,
        recommendations=Recommendation(
            suggested_title=role,
            salary_band=salary_band,
            top_skills=[skill.skill for skill in analysis.skills[:6]],
        ),
        hiring_outlook=HiringOutlook.competitive,
        outlook_reason="Fallback outlook: automated reasoning was unavailable.",
        run_notes=RunNotes(
            questions_asked=questions,
            answers_given=answers,
            postings_analyzed=analysis.postings_analyzed,
            assumptions=[
                *assumptions,
                "Brief generated by fallback because the LLM call failed.",
            ],
        ),
    )
