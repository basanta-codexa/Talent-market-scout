"""Graph nodes and routers.

Each node is a plain function ``(state) -> dict`` that returns **only the keys
it changes**; LangGraph merges that partial update into the running state.

These are deliberate stubs. They let us exercise the whole graph — including the
human-in-the-loop pause and the "broaden and retry" loop — before wiring the
real Adzuna API and Gemini analysis. The TODO comments mark where real logic
will replace the synthetic bodies in later steps.
"""

from __future__ import annotations

import math
from typing import Literal

from langgraph.types import interrupt

from talent_scout.analysis import analyze_postings, build_evidence
from talent_scout.brief import build_assumptions, fallback_brief, generate_brief
from talent_scout.intake import assess_request, heuristic_questions
from talent_scout.models import (
    Clarification,
    FetchStats,
    Posting,
    SalaryPeriod,
    SearchPlan,
)
from talent_scout.planning import build_plan, fallback_plan
from talent_scout.relevance import build_relevance_target, is_relevant
from talent_scout.settings import get_settings
from talent_scout.search_agent import collect_postings
from talent_scout.skills import extract_skills
from talent_scout.state import AgentState
from talent_scout.tools.jobs_api import search_jobs

# The assessment allows broadening the search "at most twice" after the first fetch.
MAX_RETRIES = 2

# Keep the audit readable; the counts carry the full story.
MAX_OFF_TARGET_TITLES = 8


# --------------------------------------------------------------------------- #
# Step 1 — Intake
# --------------------------------------------------------------------------- #
def intake(state: AgentState) -> dict:
    """Ask the model whether the request is clear; fall back to a heuristic."""
    request = state["request"]
    prior = state.get("clarifications") or []

    try:
        plan = assess_request(request, prior)
        questions = plan.questions
    except Exception:
        questions = heuristic_questions(request)

    questions = [q.strip() for q in questions if q and q.strip()][:3]
    clarifications = [Clarification(question=q) for q in questions]
    return {
        "clarifications": clarifications,
        "status": "intake: needs clarification" if questions else "intake: clear",
    }


def route_after_intake(state: AgentState) -> Literal["clarify", "plan"]:
    """Conditional edge #1: ask the user, or go straight to planning."""
    clarifications = state.get("clarifications") or []
    if any(c.answer is None for c in clarifications):
        return "clarify"
    return "plan"


# --------------------------------------------------------------------------- #
# Step 2 — Human-in-the-loop
# --------------------------------------------------------------------------- #
def apply_answers(
    clarifications: list[Clarification], answers
) -> list[Clarification]:
    """Fill unanswered clarifications in order, tolerating vague/blank answers."""
    result = list(clarifications)
    pending = [i for i, c in enumerate(result) if c.answer is None]
    values = list(answers) if isinstance(answers, list) else [answers]

    for offset, index in enumerate(pending):
        raw = values[offset] if offset < len(values) else ""
        text = str(raw).strip()
        result[index] = result[index].model_copy(
            update={"answer": text or "(no answer provided)"}
        )
    return result


def clarify(state: AgentState) -> dict:
    """Pause the graph, collect 1–3 answers, and write them back into state.

    ``interrupt`` suspends execution and returns when the caller resumes the
    same thread with ``Command(resume=answers)``. On resume this function is
    re-executed from the top, and ``interrupt`` now *returns* the answers.
    """
    clarifications = list(state.get("clarifications") or [])
    questions = [c.question for c in clarifications if c.answer is None]

    answers = interrupt({"type": "clarification", "questions": questions})
    return {
        "clarifications": apply_answers(clarifications, answers),
        "status": "clarified",
    }


# --------------------------------------------------------------------------- #
# Step 3 — Plan and gather
# --------------------------------------------------------------------------- #
def plan(state: AgentState) -> dict:
    """Turn the (clarified) request into a concrete search plan."""
    request = state["request"]
    clarifications = state.get("clarifications") or []
    errors = list(state.get("errors") or [])

    try:
        search_plan = build_plan(request, clarifications)
    except Exception as exc:
        errors.append(
            f"LLM planning failed; used the original request: {exc}"
        )
        search_plan = fallback_plan(request)

    return {
        "search_plan": search_plan,
        "postings": [],
        "sightings": {},
        "fetch_attempts": 0,
        "errors": errors,
        "status": (
            f"planned {len(search_plan.title_variants)} variant(s) "
            f"for {search_plan.location}"
        ),
    }


def _approval_decision(decision) -> tuple[object | None, bool, bool | None]:
    """Normalise a resume value into ``(replacement, has_replacement, approved)``.

    ``has_replacement`` records whether the caller sent a plan at all, so an
    empty or null replacement is treated as an invalid edit rather than an
    accidental approval.
    """
    replacement: object | None = None
    has_replacement = False
    approved: bool | None = None

    if isinstance(decision, dict):
        if "search_plan" in decision:
            replacement = decision["search_plan"]
            has_replacement = True
        elif "plan" in decision:
            replacement = decision["plan"]
            has_replacement = True
        approved = decision.get("approved")
    elif isinstance(decision, str):
        approved = decision.strip().lower() in {
            "",
            "y",
            "yes",
            "ok",
            "approve",
            "approved",
        }
    elif decision is None:
        approved = True

    return replacement, has_replacement, approved


def approve_plan(state: AgentState) -> dict:
    """Pause until the plan is approved or replaced with a valid plan.

    Resume with ``{"approved": True}`` to accept, or ``{"search_plan": {...}}``
    to use an edited plan. A rejection or an invalid edit re-prompts instead of
    falling through to ``fetch``; the run never spends API quota without an
    explicit approved plan.
    """
    plan_ = state["search_plan"]
    errors = list(state.get("errors") or [])
    warnings: list[str] = []

    while True:
        decision = interrupt(
            {
                "type": "plan_approval",
                "search_plan": plan_.model_dump(mode="json"),
                "warnings": list(warnings),
                "instructions": (
                    "Resume with {'approved': true} to accept the plan, or "
                    "{'search_plan': {...}} to replace it. Rejecting without a "
                    "replacement pauses again; nothing is fetched."
                ),
            }
        )

        candidate, has_replacement, approved = _approval_decision(decision)

        if has_replacement:
            try:
                plan_ = SearchPlan.model_validate(candidate)
            except Exception as exc:
                warnings.append(
                    f"Edited plan was invalid; still waiting for approval: {exc}"
                )
                continue
            return {
                "search_plan": plan_,
                "plan_approved": True,
                "errors": [*errors, *warnings],
                "status": "plan edited and approved",
            }

        if approved is False:
            warnings.append("Plan was rejected; waiting for an approved replacement.")
            continue

        return {
            "plan_approved": True,
            "errors": [*errors, *warnings],
            "status": "plan approved",
        }


def _query_for(plan_: SearchPlan, attempt: int) -> tuple[str, int]:
    """Pick the query variant and look-back window for this attempt.

    Each retry broadens the search: it advances to the next title variant and
    widens the date window (capped at a year).
    """
    variants = plan_.title_variants or ["job"]
    variant = variants[min(attempt, len(variants) - 1)]
    days_back = min(plan_.days_back * (attempt + 1), 365)
    return variant, days_back


def _search_postings(
    plan_: SearchPlan, attempt: int, remaining: int
) -> tuple[list[Posting], list[str], FetchStats]:
    """Call the Adzuna tool for one attempt, paging up to 200 results."""
    variant, days_back = _query_for(plan_, attempt)
    collected: dict[str, Posting] = {}
    errors: list[str] = []
    stats = FetchStats()
    pages = min(max(1, math.ceil(max(remaining, 1) / 50)), 4)

    for page in range(1, pages + 1):
        limit = min(50, remaining)
        if limit <= 0:
            break
        try:
            rows = search_jobs.invoke(
                {
                    "query": variant,
                    "location": plan_.location,
                    "results_per_page": limit,
                    "max_days_old": days_back,
                    "page": page,
                }
            )
        except Exception as exc:  # network, rate limit, bad response, missing key
            errors.append(f"Adzuna fetch failed ({variant!r}, page {page}): {exc}")
            break

        if not rows:
            break
        stats.raw_results += len(rows)
        for row in rows:
            try:
                posting = Posting(**row)
            except Exception:
                stats.rejected_postings += 1
                continue  # skip a single malformed posting, keep the batch
            stats.valid_postings += 1
            if posting.id in collected:
                stats.duplicates_removed += 1
            else:
                collected[posting.id] = posting
        remaining -= len(rows)
        if remaining <= 0:
            break

    return list(collected.values()), errors, stats


def _stub_postings(plan_: SearchPlan, attempt: int) -> list[Posting]:
    """Synthetic postings used only when Adzuna is not configured."""
    return [
        Posting(
            id=f"stub-{attempt}-{n}",
            title=plan_.title_variants[0] if plan_.title_variants else "job",
            company=f"Company {attempt}-{n}",
            location=plan_.location,
            salary_min=800_000,
            salary_max=1_200_000,
            salary_currency=plan_.currency or "INR",
            salary_period=SalaryPeriod.year,
            source="stub",
        )
        for n in range(3)
    ]


def _add_stats(first: FetchStats, second: FetchStats) -> FetchStats:
    """Add counters from two fetch stages; callers set final unique/relevant totals."""
    off_target = (first.off_target_titles + second.off_target_titles)[
        :MAX_OFF_TARGET_TITLES
    ]
    return FetchStats(
        raw_results=first.raw_results + second.raw_results,
        valid_postings=first.valid_postings + second.valid_postings,
        rejected_postings=first.rejected_postings + second.rejected_postings,
        duplicates_removed=first.duplicates_removed + second.duplicates_removed,
        unique_postings=first.unique_postings + second.unique_postings,
        irrelevant_postings=first.irrelevant_postings + second.irrelevant_postings,
        relevant_postings=first.relevant_postings + second.relevant_postings,
        off_target_titles=off_target,
    )


def fetch(state: AgentState) -> dict:
    """Fetch real postings, dedupe across attempts, and record failures."""
    plan_ = state["search_plan"]
    attempt = state.get("fetch_attempts", 0)
    postings = list(state.get("postings") or [])
    sightings = dict(state.get("sightings") or {})
    errors = list(state.get("errors") or [])
    cumulative = state.get("fetch_stats") or FetchStats()
    attempt_stats = FetchStats()
    role = plan_.title_variants[0] if plan_.title_variants else state["request"].role
    relevance_target = build_relevance_target(
        role=role,
        title_variants=plan_.title_variants,
        location=plan_.location,
    )

    if get_settings().adzuna_configured:
        new_postings: list[Posting] = []
        if attempt == 0:
            # First attempt: let the model decide the tool calls.
            try:
                new_postings, agent_errors, agent_stats = collect_postings(plan_)
                errors.extend(agent_errors)
                attempt_stats = agent_stats
            except Exception as exc:
                errors.append(
                    f"Model-driven search failed; using direct search: {exc}"
                )

        if not new_postings:
            # Fallback, and the broadening path for retries, is deterministic.
            fallback_postings, fetch_errors, fallback_stats = _search_postings(
                plan_, attempt, remaining=plan_.target_postings - len(postings)
            )
            errors.extend(fetch_errors)
            new_postings = fallback_postings
            attempt_stats = _add_stats(attempt_stats, fallback_stats)
    else:
        new_postings = _stub_postings(plan_, attempt)
        attempt_stats = FetchStats(
            raw_results=len(new_postings),
            valid_postings=len(new_postings),
        )
        errors.append(
            "Adzuna is not configured; used synthetic postings. "
            "Set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env for real data."
        )

    # The fetch loop below is the single source of truth for unique/relevant/
    # irrelevant totals because it also applies relevance filtering.
    attempt_stats.unique_postings = 0
    attempt_stats.irrelevant_postings = 0
    attempt_stats.relevant_postings = 0
    attempt_stats.off_target_titles = []

    for posting in new_postings:
        if posting.id in sightings:
            attempt_stats.duplicates_removed += 1
            sightings[posting.id] += 1
            continue  # seen in an earlier query, page or attempt
        sightings[posting.id] = 1
        attempt_stats.unique_postings += 1
        if not is_relevant(posting, relevance_target):
            attempt_stats.irrelevant_postings += 1
            if len(attempt_stats.off_target_titles) < MAX_OFF_TARGET_TITLES:
                attempt_stats.off_target_titles.append(posting.title)
            continue
        attempt_stats.relevant_postings += 1
        postings.append(posting)

    stats = _add_stats(cumulative, attempt_stats)
    # Cumulative totals reflect what survived into the analysed set.
    stats.unique_postings = cumulative.unique_postings + attempt_stats.unique_postings
    stats.relevant_postings = len(postings)
    stats.irrelevant_postings = (
        cumulative.irrelevant_postings + attempt_stats.irrelevant_postings
    )

    return {
        "postings": postings,
        "sightings": sightings,
        "fetch_stats": stats,
        "fetch_attempts": attempt + 1,
        "last_fetch_new_unique": attempt_stats.unique_postings,
        "errors": errors,
        "status": (
            f"fetched attempt {attempt + 1} ({len(postings)} relevant postings)"
        ),
    }


def route_after_fetch(state: AgentState) -> Literal["fetch", "analyze"]:
    """Conditional edge #2: fetch again (max 2 retries) or move on to analysis."""
    plan_ = state["search_plan"]
    postings = state.get("postings") or []
    attempts = state.get("fetch_attempts", 0)
    retries_used = max(0, attempts - 1)
    stats = state.get("fetch_stats")
    unique_seen = stats.unique_postings if stats is not None else len(postings)
    last_new_unique = state.get("last_fetch_new_unique")

    # Enough relevant postings collected.
    if len(postings) >= plan_.target_postings:
        return "analyze"
    # Enough postings inspected (relevance filtering may remove many).
    if unique_seen >= plan_.target_postings:
        return "analyze"
    # No progress after a retry; further broadening is unlikely to help.
    if retries_used >= 1 and last_new_unique is not None and last_new_unique <= 0:
        return "analyze"
    if retries_used < MAX_RETRIES:
        return "fetch"
    return "analyze"


# --------------------------------------------------------------------------- #
# Step 4 — Analyse
# --------------------------------------------------------------------------- #
def analyze(state: AgentState) -> dict:
    """Analyse demand, compensation and skills without failing the whole run."""
    postings = state.get("postings") or []
    plan_ = state["search_plan"]
    currency = plan_.currency or state["request"].currency
    errors = list(state.get("errors") or [])

    skills = []
    batch_count = 1
    if postings:
        try:
            skills, batch_count = extract_skills(postings)
        except Exception as exc:
            errors.append(
                f"Skill extraction failed; continuing without skills: {exc}"
            )

    batch_count = max(1, batch_count)
    analysis = analyze_postings(
        postings,
        target_currency=currency,
        recent_days=plan_.days_back,
        skills=skills,
        batch_count=batch_count,
    )
    return {
        "analysis": analysis,
        "evidence": build_evidence(postings),
        "errors": errors,
        "status": f"analysed {len(postings)} postings in {batch_count} batch(es)",
    }


# --------------------------------------------------------------------------- #
# Step 5 — Brief
# --------------------------------------------------------------------------- #
def brief(state: AgentState) -> dict:
    """Generate the structured market brief, with a factual fallback."""
    request = state["request"]
    plan_ = state["search_plan"]
    analysis = state["analysis"]
    clarifications = state.get("clarifications") or []

    questions = [c.question for c in clarifications]
    answers = [c.answer for c in clarifications if c.answer]
    assumptions = build_assumptions(
        postings_count=analysis.postings_analyzed,
        target=plan_.target_postings,
        analysis=analysis,
    )
    if state.get("plan_approved"):
        assumptions.append(
            "The search plan was reviewed and approved before fetching."
        )
    # The brief describes what was actually searched, not the raw request: after
    # clarification, "Engineer, Texas" may have become "Software Engineer" in
    # "Austin, Texas".
    role = plan_.title_variants[0] if plan_.title_variants else request.role
    location = plan_.location or request.location
    errors = list(state.get("errors") or [])

    try:
        market_brief = generate_brief(
            role=role,
            location=location,
            analysis=analysis,
            questions=questions,
            answers=answers,
            assumptions=assumptions,
            evidence=state.get("evidence") or [],
        )
    except Exception as exc:
        errors.append(f"Brief generation failed; used factual fallback: {exc}")
        market_brief = fallback_brief(
            role=role,
            location=location,
            analysis=analysis,
            questions=questions,
            answers=answers,
            assumptions=assumptions,
        )

    return {
        "brief": market_brief,
        "run_notes": market_brief.run_notes,
        "errors": errors,
        "status": "briefed",
    }
