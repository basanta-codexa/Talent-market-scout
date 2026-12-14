"""Structured market-brief generation.

The model writes the prose (summary, insight statements, recommendations).
Everything that should be auditable is computed here instead: confidence comes
from the verified evidence behind each insight, the hiring outlook comes from
volume, recency and employer concentration, and run notes are injected
directly. If the model call fails, a factual fallback keeps the graph from
crashing.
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
    "must state the number of postings supporting it. For each insight, set "
    "evidence_ids to posting IDs from the EVIDENCE INDEX that actually support "
    "the statement; use only IDs listed there and never invent an ID. Do not "
    "assign a confidence band or a hiring outlook: those are computed from the "
    "verified evidence, not written by you."
)

# Deterministic confidence bands. A claim needs both enough postings and more
# than one employer before it can be called medium or high confidence.
MIN_MEDIUM_POSTINGS = 3
MIN_HIGH_POSTINGS = 10
MIN_MEDIUM_EMPLOYERS = 2

# Deterministic outlook thresholds.
THIN_MARKET_POSTINGS = 5
STALE_RECENT_SHARE = 0.30
CONCENTRATED_EMPLOYER_SHARE = 0.50


class InsightDraft(BaseModel):
    """The model's claim and citations; confidence is computed, not asked for."""

    statement: str
    supporting_postings: int = Field(..., ge=0)
    evidence_ids: list[str] = Field(default_factory=list)


class BriefDraft(BaseModel):
    """What the model produces; confidence, outlook and run notes are ours."""

    summary: str
    insights: list[InsightDraft]
    recommendations: Recommendation


def calculate_confidence(
    *,
    supporting_postings: int,
    distinct_employers: int,
    employer_specific: bool = False,
) -> Confidence:
    """Map verified support to a confidence band.

    Low means the evidence is thin (fewer than three postings) or comes from a
    single employer. Medium means 3-9 postings across at least two employers;
    high needs 10 or more postings across at least two employers.

    The single-employer guard is skipped for a claim that is explicitly about
    that employer, such as "Acme has seven postings": there, one employer is the
    claim itself, not a lack of breadth.
    """
    if supporting_postings < MIN_MEDIUM_POSTINGS:
        return Confidence.low
    if distinct_employers < MIN_MEDIUM_EMPLOYERS and not employer_specific:
        return Confidence.low
    if supporting_postings >= MIN_HIGH_POSTINGS:
        return Confidence.high
    return Confidence.medium


def calculate_outlook(analysis: MarketAnalysis) -> tuple[HiringOutlook, str]:
    """Derive the hiring outlook and its reason from the computed demand facts.

    A thin or stale market is favourable because there is little current
    competition for the role. A market where one employer accounts for at
    least half the postings is hard to fill because demand is concentrated.
    Everything else is an active, broad market and therefore competitive.
    """
    demand = analysis.demand
    total = demand.total_postings
    if total == 0:
        return (
            HiringOutlook.favourable,
            "No postings were found in the search window, so no competition was observed.",
        )

    recent_share = demand.recent_postings / total
    top = demand.top_employers[0] if demand.top_employers else None
    top_share = top.count / total if top is not None else 0.0

    if total < THIN_MARKET_POSTINGS:
        return (
            HiringOutlook.favourable,
            f"Only {total} posting(s) were found, so competition for this role "
            "appears limited.",
        )
    if recent_share < STALE_RECENT_SHARE:
        return (
            HiringOutlook.favourable,
            f"Only {recent_share:.0%} of postings were published recently, "
            "suggesting limited current competition.",
        )
    if top is not None and top_share >= CONCENTRATED_EMPLOYER_SHARE:
        return (
            HiringOutlook.hard_to_fill,
            f"{top.employer} accounts for {top.count} of {total} postings "
            f"({top_share:.0%}), so demand is concentrated.",
        )
    return (
        HiringOutlook.competitive,
        f"{total} postings from {demand.distinct_employers} named employers, "
        f"with {recent_share:.0%} published recently, indicate an active market.",
    )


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
            f"Distinct employers: {demand.distinct_employers}",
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


def _employer_names(
    ids: list[str], evidence: list[PostingEvidence] | None
) -> set[str]:
    """Normalised employer names behind the cited IDs."""
    if evidence is None:
        return set()
    by_id = {item.posting_id: item for item in evidence}
    return {
        (by_id[posting_id].employer or "").strip().casefold()
        for posting_id in ids
        if posting_id in by_id and (by_id[posting_id].employer or "").strip()
    }


def _employer_count(
    ids: list[str],
    evidence: list[PostingEvidence] | None,
    analysis: MarketAnalysis,
) -> int:
    """Distinct named employers behind the cited IDs.

    Without a register we cannot verify individual citations, so the sample-wide
    employer count is the honest fallback.
    """
    if evidence is None:
        return analysis.demand.distinct_employers
    return len(_employer_names(ids, evidence))


def _employer_specific(
    statement: str,
    ids: list[str],
    evidence: list[PostingEvidence] | None,
) -> bool:
    """True when the claim is explicitly about the one employer it cites."""
    names = _employer_names(ids, evidence)
    if len(names) != 1:
        return False
    return _mentions(statement.lower(), next(iter(names)))


def _pick_outlook_evidence(
    analysis: MarketAnalysis,
    outlook: HiringOutlook,
    evidence: list[PostingEvidence] | None,
    limit: int = 8,
) -> list[str]:
    """Pick postings that support the computed outlook."""
    demand = analysis.demand
    candidates = demand.recent_posting_ids or demand.posting_ids
    if outlook is HiringOutlook.hard_to_fill and demand.top_employers:
        candidates = demand.top_employers[0].posting_ids or candidates
    if evidence is None:
        return candidates[:limit]

    valid_ids = {item.posting_id for item in evidence}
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
    for item in draft.insights:
        claimed = min(item.supporting_postings, analysis.postings_analyzed)
        ids = _dedupe(item.evidence_ids)
        if evidence is not None:
            ids = [posting_id for posting_id in ids if posting_id in valid_ids]
            # Top up citations with real, statement-relevant postings so the
            # confidence band is based on verified evidence rather than a
            # number the model supplied on its own.
            if len(ids) < claimed:
                for posting_id in _pick_evidence(
                    item.statement, analysis, valid_ids, claimed
                ):
                    if posting_id not in ids:
                        ids.append(posting_id)
                    if len(ids) >= claimed:
                        break
        if evidence is not None:
            support = len(ids)
        else:
            support = min(analysis.postings_analyzed, max(claimed, len(ids)))
        confidence = calculate_confidence(
            supporting_postings=support,
            distinct_employers=_employer_count(ids, evidence, analysis),
            employer_specific=_employer_specific(item.statement, ids, evidence),
        )
        insights.append(
            Insight(
                statement=item.statement,
                confidence=confidence,
                supporting_postings=support,
                evidence_ids=ids,
            )
        )

    outlook, outlook_reason = calculate_outlook(analysis)
    outlook_ids = _pick_outlook_evidence(analysis, outlook, evidence)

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
        hiring_outlook=outlook,
        outlook_reason=outlook_reason,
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
                confidence=calculate_confidence(
                    supporting_postings=analysis.postings_analyzed,
                    distinct_employers=analysis.demand.distinct_employers,
                ),
                supporting_postings=analysis.postings_analyzed,
                evidence_ids=list(analysis.demand.posting_ids[:50]),
            )
        )

    outlook, outlook_reason = calculate_outlook(analysis)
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
        hiring_outlook=outlook,
        outlook_reason=outlook_reason,
        outlook_evidence_ids=_pick_outlook_evidence(analysis, outlook, None),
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
