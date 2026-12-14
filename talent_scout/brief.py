"""Structured market-brief generation.

The model writes the judgement calls (summary, insights, recommendations,
outlook); we inject run notes deterministically so the "questions asked /
answers given / assumptions" section is always accurate. If the model call
fails, a factual fallback keeps the graph from crashing.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from talent_scout.llm import structured_call
from talent_scout.models import (
    Confidence,
    HiringOutlook,
    Insight,
    MarketAnalysis,
    MarketBrief,
    PostingEvidence,
    Recommendation,
    RunNotes,
)

_SYSTEM_PROMPT = (
    "You are a labour-market analyst writing concise, evidence-backed briefs for "
    "recruiters. Use ONLY the facts provided; never invent numbers. Every insight "
    "must include a confidence tag and the number of postings supporting it. "
    "For each insight, set evidence_ids to posting IDs from the EVIDENCE INDEX "
    "that actually support the statement; use only IDs listed there and never "
    "invent an ID. Do the same for outlook_evidence_ids. "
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
    outlook_evidence_ids: list[str] = Field(default_factory=list)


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


def _sample_ids(ids: list[str], limit: int) -> str:
    """Render an ID list for the prompt, marking any truncation."""
    shown = ids[:limit]
    text = ", ".join(shown) if shown else "n/a"
    if len(ids) > limit:
        text += f" (+{len(ids) - limit} more)"
    return text


def build_evidence_index(analysis: MarketAnalysis) -> str:
    """Compact ID index the model may cite; only real posting IDs appear."""
    demand = analysis.demand
    comp = analysis.compensation
    lines = [
        "EVIDENCE INDEX — cite only IDs from this list in evidence_ids.",
        f"All posting IDs: {_sample_ids(demand.posting_ids, 50)}",
        f"Recent posting IDs: {_sample_ids(demand.recent_posting_ids, 20)}",
    ]
    if demand.top_employers:
        lines.append("Employer -> posting IDs:")
        for employer in demand.top_employers:
            lines.append(f"- {employer.employer}: {_sample_ids(employer.posting_ids, 15)}")
    if analysis.skills:
        lines.append("Skill -> posting IDs:")
        for skill in analysis.skills:
            lines.append(f"- {skill.skill}: {_sample_ids(skill.posting_ids, 15)}")
    if comp.salary_observations:
        lines.append(
            f"Advertised salary observations ({comp.currency or 'unknown'}, "
            f"{comp.period.value}):"
        )
        for observation in comp.salary_observations[:50]:
            lines.append(
                f"- {observation.posting_id}: {_fmt(observation.annual_salary)}"
            )
    return "\n".join(lines)


def _dedupe(ids: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for posting_id in ids:
        if posting_id and posting_id not in seen:
            seen.add(posting_id)
            ordered.append(posting_id)
    return ordered


def _mentions(text: str, term: str) -> bool:
    pattern = rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])"
    return re.search(pattern, text) is not None


def _pick_evidence(
    statement: str, analysis: MarketAnalysis, valid_ids: set[str], limit: int
) -> list[str]:
    """Choose real posting IDs when the model omitted or invented them."""
    text = statement.lower()
    candidates: list[str] = []
    for employer in analysis.demand.top_employers:
        if _mentions(text, employer.employer):
            candidates.extend(employer.posting_ids)
    for skill in analysis.skills:
        if _mentions(text, skill.skill):
            candidates.extend(skill.posting_ids)
    if not candidates and any(
        word in text for word in ("salary", "pay", "compensation", "median", "wage")
    ):
        candidates = list(analysis.compensation.posting_ids)
    if not candidates and any(
        word in text for word in ("recent", "new", "fresh", "this month")
    ):
        candidates = list(analysis.demand.recent_posting_ids)
    if not candidates:
        candidates = list(analysis.demand.posting_ids)

    cap = max(1, limit) if limit else 5
    chosen: list[str] = []
    for posting_id in candidates:
        if posting_id in valid_ids and posting_id not in chosen:
            chosen.append(posting_id)
        if len(chosen) >= cap:
            break
    return chosen


def _pick_outlook_evidence(
    analysis: MarketAnalysis, valid_ids: set[str], limit: int = 8
) -> list[str]:
    candidates = (
        analysis.demand.recent_posting_ids or analysis.demand.posting_ids
    )
    chosen: list[str] = []
    for posting_id in candidates:
        if posting_id in valid_ids and posting_id not in chosen:
            chosen.append(posting_id)
        if len(chosen) >= limit:
            break
    return chosen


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
    evidence: list[PostingEvidence] | None = None,
    llm=None,
) -> MarketBrief:
    """Generate the brief, validate its evidence IDs, and attach run notes."""
    facts = build_facts(role, location, analysis)
    if evidence is not None:
        facts += "\n\n" + build_evidence_index(analysis)

    draft = structured_call(
        BriefDraft,
        [
            ("system", _SYSTEM_PROMPT),
            ("human", f"Facts:\n{facts}\n\nWrite the brief now."),
        ],
        llm=llm,
    )

    valid_ids = {item.posting_id for item in evidence or []}
    insights: list[Insight] = []
    for insight in draft.insights:
        support = min(insight.supporting_postings, analysis.postings_analyzed)
        ids = _dedupe(insight.evidence_ids)
        if evidence is not None:
            ids = [posting_id for posting_id in ids if posting_id in valid_ids]
            if not ids:
                ids = _pick_evidence(insight.statement, analysis, valid_ids, support)
        # A cited insight cannot claim more support than we analysed, and the
        # count must at least cover the postings it actually cites.
        support = min(analysis.postings_analyzed, max(support, len(ids)))
        insights.append(
            insight.model_copy(
                update={"supporting_postings": support, "evidence_ids": ids}
            )
        )

    outlook_ids = _dedupe(draft.outlook_evidence_ids)
    if evidence is not None:
        outlook_ids = [
            posting_id for posting_id in outlook_ids if posting_id in valid_ids
        ]
        if not outlook_ids:
            outlook_ids = _pick_outlook_evidence(analysis, valid_ids)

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
        outlook_evidence_ids=outlook_ids,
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
                evidence_ids=list(analysis.demand.posting_ids[:50]),
            )
        )

    outlook_ids = (
        analysis.demand.recent_posting_ids or analysis.demand.posting_ids
    )[:8]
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
        outlook_evidence_ids=outlook_ids,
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
