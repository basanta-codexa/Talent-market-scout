"""Graph nodes and routers.

Each node is a plain function ``(state) -> dict`` that returns **only the keys
it changes**; LangGraph merges that partial update into the running state.

These are deliberate stubs. They let us exercise the whole graph — including the
human-in-the-loop pause and the "broaden and retry" loop — before wiring the
real Adzuna API and Gemini analysis. The TODO comments mark where real logic
will replace the synthetic bodies in later steps.
"""

from __future__ import annotations

from typing import Literal

from langgraph.types import interrupt

from talent_scout.models import (
    Clarification,
    CompensationAnalysis,
    DemandAnalysis,
    HiringOutlook,
    MarketAnalysis,
    MarketBrief,
    Posting,
    Recommendation,
    RunNotes,
    SalaryPeriod,
    SearchPlan,
)
from talent_scout.state import AgentState

# Roles vague enough that a CSM would want to narrow them before searching.
GENERIC_ROLES = {"engineer", "developer", "manager", "consultant", "specialist"}

# The assessment allows broadening the search "at most twice" after the first fetch.
MAX_RETRIES = 2


# --------------------------------------------------------------------------- #
# Step 1 — Intake
# --------------------------------------------------------------------------- #
def intake(state: AgentState) -> dict:
    """Normalise the request and decide whether clarification is needed."""
    request = state["request"]
    questions: list[str] = []

    role = request.role.strip().lower()
    if role in GENERIC_ROLES:
        questions.append(
            f"What kind of {request.role} role is this (for example software, "
            "civil or mechanical)?"
        )
        if request.seniority is None:
            questions.append("What seniority level are you hiring for?")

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
def clarify(state: AgentState) -> dict:
    """Pause the graph, collect 1–3 answers, and write them back into state.

    ``interrupt`` suspends execution and returns when the caller resumes the
    same thread with ``Command(resume=answers)``. On resume this function is
    re-executed from the top, and ``interrupt`` now *returns* the answers.
    """
    clarifications = list(state.get("clarifications") or [])
    pending = [i for i, c in enumerate(clarifications) if c.answer is None]
    questions = [clarifications[i].question for i in pending]

    answers = interrupt({"type": "clarification", "questions": questions})
    if not isinstance(answers, list):
        answers = [answers]

    for idx, answer in zip(pending, answers):
        clarifications[idx] = clarifications[idx].model_copy(
            update={"answer": str(answer)}
        )
    return {"clarifications": clarifications, "status": "clarified"}


# --------------------------------------------------------------------------- #
# Step 3 — Plan and gather
# --------------------------------------------------------------------------- #
def plan(state: AgentState) -> dict:
    """Turn the (clarified) request into a concrete search plan."""
    request = state["request"]
    # TODO(step 5): propose title variants, date range and currency properly.
    return {
        "search_plan": SearchPlan(
            title_variants=[request.role],
            location=request.location,
            days_back=30,
            target_postings=25,
            currency=request.currency,
        ),
        "postings": [],
        "sightings": {},
        "fetch_attempts": 0,
        "status": "planned",
    }


def fetch(state: AgentState) -> dict:
    """Fetch postings, dedupe, and record the attempt count.

    STUB: synthesises a few postings per attempt so the retry loop is visible.
    """
    plan_ = state["search_plan"]
    attempt = state.get("fetch_attempts", 0)
    postings = list(state.get("postings") or [])
    sightings = dict(state.get("sightings") or {})

    for n in range(3):
        pid = f"stub-{attempt}-{n}"
        sightings[pid] = sightings.get(pid, 0) + 1
        if sightings[pid] > 1:  # never append the same posting twice
            continue
        postings.append(
            Posting(
                id=pid,
                title=plan_.title_variants[0],
                company=f"Company {attempt}-{n}",
                location=plan_.location,
                salary_min=800_000,
                salary_max=1_200_000,
                salary_currency=plan_.currency or "INR",
                salary_period=SalaryPeriod.year,
                source="stub",
            )
        )

    return {
        "postings": postings,
        "sightings": sightings,
        "fetch_attempts": attempt + 1,
        "status": f"fetched attempt {attempt + 1} ({len(postings)} postings)",
    }


def route_after_fetch(state: AgentState) -> Literal["fetch", "analyze"]:
    """Conditional edge #2: fetch again (max 2 retries) or move on to analysis."""
    plan_ = state["search_plan"]
    postings = state.get("postings") or []
    attempts = state.get("fetch_attempts", 0)
    retries_used = max(0, attempts - 1)

    if len(postings) >= plan_.target_postings:
        return "analyze"
    if retries_used < MAX_RETRIES:
        return "fetch"
    return "analyze"


# --------------------------------------------------------------------------- #
# Step 4 — Analyse
# --------------------------------------------------------------------------- #
def analyze(state: AgentState) -> dict:
    """Analyse postings across demand, compensation and skills.

    STUB: counts postings only; real LLM batching arrives in a later step.
    """
    postings = state.get("postings") or []
    plan_ = state["search_plan"]
    return {
        "analysis": MarketAnalysis(
            demand=DemandAnalysis(
                total_postings=len(postings), recent_postings=len(postings)
            ),
            compensation=CompensationAnalysis(
                currency=plan_.currency, period=SalaryPeriod.year
            ),
            skills=[],
            postings_analyzed=len(postings),
            batch_count=1,
        ),
        "status": "analysed",
    }


# --------------------------------------------------------------------------- #
# Step 5 — Brief
# --------------------------------------------------------------------------- #
def brief(state: AgentState) -> dict:
    """Assemble the structured market brief. STUB content for now."""
    request = state["request"]
    analysis = state["analysis"]
    clarifications = state.get("clarifications") or []

    run_notes = RunNotes(
        questions_asked=[c.question for c in clarifications],
        answers_given=[c.answer for c in clarifications if c.answer],
        postings_analyzed=analysis.postings_analyzed,
        assumptions=["Skeleton run: postings and analysis are synthetic stubs."],
    )
    return {
        "run_notes": run_notes,
        "brief": MarketBrief(
            summary=(
                f"[Stub] {analysis.postings_analyzed} postings found for "
                f"{request.role} in {request.location}."
            ),
            insights=[],
            recommendations=Recommendation(
                suggested_title=request.role, salary_band="n/a", top_skills=[]
            ),
            hiring_outlook=HiringOutlook.competitive,
            outlook_reason="Placeholder until real analysis lands.",
            run_notes=run_notes,
        ),
        "status": "briefed",
    }
