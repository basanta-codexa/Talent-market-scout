"""Render a completed run as a human-readable Markdown brief.

The JSON in ``samples/`` is the machine-readable record; this is the version a
recruiter would actually read. It is deliberately deterministic (no LLM calls)
so the same run always renders the same document.
"""

from __future__ import annotations

from datetime import date

from talent_scout.models import (
    Clarification,
    HiringRequest,
    MarketAnalysis,
    MarketBrief,
    SearchPlan,
)


def _money(value: float | None, currency: str | None) -> str:
    if value is None:
        return "n/a"
    prefix = f"{currency} " if currency else ""
    return f"{prefix}{value:,.0f}"


def _cell(text: str) -> str:
    return " ".join(str(text).split()).replace("|", r"\|")


def brief_to_markdown(
    *,
    request: HiringRequest,
    search_plan: SearchPlan,
    analysis: MarketAnalysis,
    brief: MarketBrief,
    clarifications: list[Clarification] | None = None,
    errors: list[str] | None = None,
    generated_on: date | None = None,
) -> str:
    """Render the request, evidence and brief as a Markdown document."""
    demand = analysis.demand
    comp = analysis.compensation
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
        lines.append(
            f"- **[{insight.confidence.value}]** {insight.statement} "
            f"*({insight.supporting_postings} posting(s))*"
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
    lines.append(f"**{brief.hiring_outlook.value}** — {brief.outlook_reason}")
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

    lines.append("_Data source: Adzuna job search API, analysed with Gemini (Groq fallback)._")
    lines.append("")
    return "\n".join(lines)
