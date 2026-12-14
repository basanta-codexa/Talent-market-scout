"""Render a completed run as a human-readable Markdown brief.

The JSON in ``samples/`` is the machine-readable record; this is the version a
recruiter would actually read. It is deliberately deterministic (no LLM calls)
so the same run always renders the same document.
"""

from __future__ import annotations

from datetime import date

from talent_scout.models import (
    Clarification,
    FetchStats,
    HiringRequest,
    MarketAnalysis,
    MarketBrief,
    PostingEvidence,
    SalaryPeriod,
    SearchPlan,
)


def _money(value: float | None, currency: str | None) -> str:
    if value is None:
        return "n/a"
    prefix = f"{currency} " if currency else ""
    return f"{prefix}{value:,.0f}"


def _cell(text: str) -> str:
    return " ".join(str(text).split()).replace("|", r"\|")


def _links(
    ids: list[str], by_id: dict[str, PostingEvidence], limit: int = 5
) -> str:
    """Render posting IDs as Markdown links, flagging truncation."""
    pieces: list[str] = []
    for posting_id in ids[:limit]:
        item = by_id.get(posting_id)
        if item and item.url:
            pieces.append(f"[{posting_id}]({item.url})")
        else:
            pieces.append(posting_id)
    if len(ids) > limit:
        pieces.append(f"+{len(ids) - limit} more")
    return ", ".join(pieces)


def _salary_label(item: PostingEvidence) -> str:
    if item.salary_min is None and item.salary_max is None:
        return "n/a"
    low = _money(item.salary_min, item.salary_currency)
    high = _money(item.salary_max, item.salary_currency)
    if item.salary_min is not None and item.salary_max is not None:
        label = f"{low} - {high}"
    else:
        label = low if item.salary_min is not None else high
    if item.salary_period != SalaryPeriod.unknown:
        label += f" / {item.salary_period.value}"
    if item.salary_is_predicted:
        label += " (predicted)"
    return label


def _evidence_row(item: PostingEvidence) -> str:
    published = item.published_date.isoformat() if item.published_date else "n/a"
    link = f"[open]({item.url})" if item.url else "n/a"
    return (
        f"| {_cell(item.posting_id)} | {_cell(item.employer or 'n/a')} | "
        f"{_cell(item.title)} | {_cell(published)} | "
        f"{_cell(_salary_label(item))} | {_cell(item.source)} | {link} |"
    )


def brief_to_markdown(
    *,
    request: HiringRequest,
    search_plan: SearchPlan,
    analysis: MarketAnalysis,
    brief: MarketBrief,
    clarifications: list[Clarification] | None = None,
    errors: list[str] | None = None,
    evidence: list[PostingEvidence] | None = None,
    fetch_stats: FetchStats | None = None,
    generated_on: date | None = None,
) -> str:
    """Render the request, evidence and brief as a Markdown document."""
    demand = analysis.demand
    comp = analysis.compensation
    by_id = {item.posting_id: item for item in evidence or []}
    lines: list[str] = []

    role = search_plan.title_variants[0] if search_plan.title_variants else request.role
    location = search_plan.location or request.location

    lines.append(f"# Talent Market Brief — {role} in {location}")
    lines.append("")
    if generated_on:
        lines.append(f"*Generated {generated_on.isoformat()} by Talent Market Scout.*")
        lines.append("")

    lines.append("## Summary")
    lines.append("")
    lines.append(brief.summary)
    lines.append("")

    lines.append("## Market snapshot")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("| --- | --- |")
    lines.append(f"| Postings analysed | {analysis.postings_analyzed} |")
    lines.append(
        f"| Recent postings (last {search_plan.days_back} days) | "
        f"{demand.recent_postings} |"
    )
    lines.append(
        f"| Median annual salary (advertised) | {_money(comp.median, comp.currency)} |"
    )
    lines.append(
        "| Middle 50% (advertised) | "
        f"{_money(comp.p25, comp.currency)} – {_money(comp.p75, comp.currency)} |"
    )
    lines.append(
        f"| Postings disclosing advertised pay | {comp.disclosed_share:.0%} "
        f"({comp.sample_size} usable) |"
    )
    if comp.predicted_sample_size:
        lines.append(
            "| Postings with predicted pay (excluded) | "
            f"{comp.predicted_share:.0%} ({comp.predicted_sample_size}) |"
        )
    lines.append(f"| Skills extracted | {len(analysis.skills)} |")
    lines.append("")

    if fetch_stats is not None:
        lines.append("## Fetch audit")
        lines.append("")
        lines.append("| Stage | Count |")
        lines.append("| --- | --- |")
        lines.append(f"| Raw API results | {fetch_stats.raw_results} |")
        lines.append(f"| Valid postings | {fetch_stats.valid_postings} |")
        lines.append(f"| Rejected (malformed) | {fetch_stats.rejected_postings} |")
        lines.append(f"| Duplicates removed | {fetch_stats.duplicates_removed} |")
        lines.append(f"| Unique postings seen | {fetch_stats.unique_postings} |")
        if fetch_stats.irrelevant_postings:
            lines.append(
                f"| Off-target removed | {fetch_stats.irrelevant_postings} |"
            )
        lines.append(
            "| Relevant postings analysed | "
            f"{fetch_stats.relevant_postings or fetch_stats.unique_postings} |"
        )
        lines.append("")
        if fetch_stats.off_target_titles:
            lines.append("Off-target titles removed (sample):")
            lines.append("")
            for title in fetch_stats.off_target_titles:
                lines.append(f"- {title}")
            lines.append("")

    if comp.salary_observations:
        lines.append("### Salary observations (advertised)")
        lines.append("")
        lines.append("| Posting | Annual salary |")
        lines.append("| --- | --- |")
        for observation in comp.salary_observations:
            label = (
                f"{observation.currency} {observation.annual_salary:,.0f} / "
                f"{observation.period.value}"
            )
            lines.append(
                f"| {_links([observation.posting_id], by_id, limit=1)} | {label} |"
            )
        lines.append("")

    if analysis.skills:
        lines.append("## Most requested skills")
        lines.append("")
        lines.append("| Skill | Postings mentioning |")
        lines.append("| --- | --- |")
        for skill in analysis.skills[:10]:
            lines.append(f"| {_cell(skill.skill)} | {skill.count} |")
        lines.append("")

    if demand.top_employers:
        lines.append("## Employers hiring most")
        lines.append("")
        for employer in demand.top_employers:
            lines.append(f"- {employer.employer} — {employer.count} posting(s)")
        lines.append("")

    lines.append("## Key insights")
    lines.append("")
    for insight in brief.insights:
        detail = f"{insight.supporting_postings} posting(s)"
        linked = _links(insight.evidence_ids, by_id)
        if linked:
            detail += f"; evidence: {linked}"
        lines.append(
            f"- **[{insight.confidence.value}]** {insight.statement} *({detail})*"
        )
    lines.append("")

    rec = brief.recommendations
    lines.append("## Recommendations")
    lines.append("")
    lines.append(f"- **Suggested title:** {rec.suggested_title}")
    lines.append(f"- **Salary band:** {rec.salary_band}")
    skills = ", ".join(rec.top_skills) if rec.top_skills else "n/a"
    lines.append(f"- **Skills to prioritise:** {skills}")
    lines.append("")

    lines.append("## Hiring outlook")
    lines.append("")
    outlook = f"**{brief.hiring_outlook.value}** — {brief.outlook_reason}"
    outlook_links = _links(brief.outlook_evidence_ids, by_id)
    if outlook_links:
        outlook += f" *Evidence: {outlook_links}*"
    lines.append(outlook)
    lines.append("")

    lines.append("## Questions asked and answers given")
    lines.append("")
    if clarifications:
        for item in clarifications:
            lines.append(f"- **Q:** {item.question}")
            lines.append(f"  **A:** {item.answer or '(no answer provided)'}")
    else:
        lines.append("_The request was specific enough; no clarification was needed._")
    lines.append("")

    lines.append("## Assumptions and run notes")
    lines.append("")
    for note in brief.run_notes.assumptions:
        lines.append(f"- {note}")
    lines.append("")
    lines.append(
        "**Search executed:** "
        + ", ".join(search_plan.title_variants)
        + f" in {search_plan.location}, looking back {search_plan.days_back} days."
    )
    lines.append("")

    if errors:
        lines.append("## Run warnings")
        lines.append("")
        for error in errors:
            lines.append(f"- {error}")
        lines.append("")

    if evidence:
        lines.append("## Appendix: evidence register")
        lines.append("")
        lines.append(
            "| Posting | Employer | Title | Published | Salary | Source | Link |"
        )
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for item in evidence:
            lines.append(_evidence_row(item))
        lines.append("")

    lines.append("_Data source: Adzuna job search API, analysed with Gemini (Groq fallback)._")
    lines.append("")
    return "\n".join(lines)
