"""LLM-based intake clarity assessment.

The model decides whether a request is specific enough to search and, when it
is not, returns 1-3 questions that would actually change the search. A keyword
heuristic is kept as a fallback so the graph still works if the model is
unavailable.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from talent_scout.llm import get_llm
from talent_scout.models import Clarification, HiringRequest

# Roles so broad that a search would otherwise return a mix of unrelated jobs.
GENERIC_ROLES = {"engineer", "developer", "manager", "consultant", "specialist"}

_SYSTEM_PROMPT = (
    "You decide whether a hiring request has enough detail to search a job "
    "market. Ask 1-3 concise questions only when the answer would change the "
    "search, for example a broad role such as 'engineer' or 'manager', or a "
    "location that could mean a whole region rather than a city. If the request "
    "is already specific enough to search (for example 'Data Analyst, "
    "Bangalore'), set needs_clarification to false and return no questions. "
    "Never ask for information that is already present. If prior answers are "
    "vague, either ask one more precise question or accept them.")


class ClarificationPlan(BaseModel):
    needs_clarification: bool
    questions: list[str] = Field(default_factory=list)
    reasoning: str = ""


def _prior_block(clarifications: list[Clarification]) -> str:
    if not clarifications:
        return "(none)"
    return "\n".join(
        f"- Q: {c.question}\n  A: {c.answer or '(unanswered)'}"
        for c in clarifications
    )


def _request_block(request: HiringRequest) -> str:
    return "\n".join(
        [
            f"Role: {request.role}",
            f"Location: {request.location}",
            f"Seniority: {request.seniority or '(not given)'}",
            f"Work mode: {request.work_mode.value}",
            f"Currency: {request.currency or '(not given)'}",
            f"Extra details: {request.extra_details or '(none)'}",
        ]
    )


def assess_request(
    request: HiringRequest,
    clarifications: list[Clarification] | None = None,
    *,
    llm=None,
) -> ClarificationPlan:
    """Ask the model whether clarification is needed, and normalise the answer."""
    model = (llm or get_llm()).with_structured_output(ClarificationPlan)
    prompt = (
        f"Request:\n{_request_block(request)}\n\n"
        f"Prior clarification:\n{_prior_block(clarifications or [])}\n\n"
        "Decide whether to ask the user questions before searching."
    )
    plan = model.invoke([("system", _SYSTEM_PROMPT), ("human", prompt)])

    questions = [q.strip() for q in plan.questions if q and q.strip()][:3]
    needs = plan.needs_clarification and bool(questions)
    return ClarificationPlan(
        needs_clarification=needs,
        questions=questions if needs else [],
        reasoning=plan.reasoning,
    )


def heuristic_questions(request: HiringRequest) -> list[str]:
    """Fallback used only when the LLM is unavailable."""
    role = request.role.strip().lower()
    questions: list[str] = []
    if role in GENERIC_ROLES:
        questions.append(
            f"What kind of {request.role} role is this (for example software, "
            "civil or mechanical)?"
        )
        if request.seniority is None:
            questions.append("What seniority level are you hiring for?")
    return questions
