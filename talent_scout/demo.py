"""Interactive demo of the Talent Market Scout graph.

Examples
--------
    python -m talent_scout.demo "Data Analyst, Bangalore"
    python -m talent_scout.demo "Engineer, Texas"
    python -m talent_scout.demo "Engineer, Texas" --answers "Software engineer;Austin;Mid-level"
    python -m talent_scout.demo "Data Analyst, Bangalore" --approve-plan

Ambiguous requests trigger the clarifying pause. Every run then pauses once more to
approve or edit the plan before fetching; ``--approve-plan`` accepts it automatically,
which is handy for a repeatable demo or a screencast.
"""

from __future__ import annotations

import argparse

from langgraph.types import Command

from talent_scout.graph import build_graph
from talent_scout.intake import parse_request
from talent_scout.models import SearchPlan


def _print_plan(plan: SearchPlan) -> None:
    print("\nProposed search plan:")
    print(f"  Titles:   {', '.join(plan.title_variants)}")
    print(f"  Location: {plan.location}")
    print(f"  Window:   {plan.days_back} days")
    print(f"  Target:   {plan.target_postings} postings")
    print(f"  Currency: {plan.currency or 'auto'}")


def _as_int(text: str, default: int) -> int:
    try:
        return int(text)
    except ValueError:
        return default


def _edit_plan(plan: SearchPlan) -> dict:
    """Prompt for replacements, keeping the current value on a blank answer."""
    variants_input = input(
        f"  Title variants [{'; '.join(plan.title_variants)}]: "
    ).strip()
    location = input(f"  Location [{plan.location}]: ").strip()
    days = input(f"  Days back [{plan.days_back}]: ").strip()
    target = input(f"  Target postings [{plan.target_postings}]: ").strip()

    edited = plan.model_dump(mode="json")
    if variants_input:
        variants = [
            part.strip() for part in variants_input.split(";") if part.strip()
        ]
        if variants:
            edited["title_variants"] = variants
    if location:
        edited["location"] = location
    edited["days_back"] = _as_int(days, plan.days_back)
    edited["target_postings"] = _as_int(target, plan.target_postings)
    return {"approved": False, "search_plan": edited}


def _approval_decision(plan: SearchPlan, auto_approve: bool) -> dict:
    if auto_approve:
        print("Plan auto-approved (--approve-plan).")
        return {"approved": True}
    answer = input(
        "Approve this plan? [Y/n] (type 'edit' to change it): "
    ).strip().lower()
    if answer in {"edit", "e"}:
        return _edit_plan(plan)
    return {"approved": answer not in {"n", "no"}}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Talent Market Scout demo.")
    parser.add_argument(
        "request",
        nargs="?",
        default="Engineer, Texas",
        help='Hiring request as "Role, Location" (default: "Engineer, Texas").',
    )
    parser.add_argument(
        "--answers",
        default=None,
        help="Semicolon-separated answers for the clarifying pause.",
    )
    parser.add_argument(
        "--approve-plan",
        action="store_true",
        help="Accept the proposed search plan without prompting.",
    )
    args = parser.parse_args()

    request = parse_request(args.request)
    graph = build_graph()
    config = {"configurable": {"thread_id": "demo"}}

    print(f"\nHiring request: {request.role} in {request.location}")
    state = graph.invoke({"request": request}, config)

    while "__interrupt__" in state:
        payload = state["__interrupt__"][0].value
        kind = payload.get("type")

        if kind == "clarification":
            questions = payload["questions"]
            print("\nThe agent needs clarification:")
            for i, question in enumerate(questions, 1):
                print(f"  {i}. {question}")

            if args.answers is not None:
                answers = [part.strip() for part in args.answers.split(";")]
            else:
                answers = [
                    input(f"  answer {i}: ").strip()
                    for i in range(1, len(questions) + 1)
                ]
            state = graph.invoke(Command(resume=answers), config)

        elif kind == "plan_approval":
            plan = SearchPlan.model_validate(payload["search_plan"])
            for warning in payload.get("warnings") or []:
                print(f"  ! {warning}")
            _print_plan(plan)
            decision = _approval_decision(plan, args.approve_plan)
            state = graph.invoke(Command(resume=decision), config)

        else:
            raise RuntimeError(f"Unexpected interrupt payload: {payload!r}")

    brief = state["brief"]
    plan = state["search_plan"]
    analysis = state["analysis"]

    print("\n" + "=" * 64)
    print(f"Search plan: {', '.join(plan.title_variants)} in {plan.location}")
    print(f"Postings analysed: {analysis.postings_analyzed}")
    clarifications = state.get("clarifications") or []
    if clarifications:
        print("Clarifications on record:")
        for item in clarifications:
            print(f"  Q: {item.question}")
            print(f"  A: {item.answer}")
    print(f"Summary:  {brief.summary}")
    print(f"Outlook:  {brief.hiring_outlook.value} - {brief.outlook_reason}")
    for insight in brief.insights:
        print(f"  • [{insight.confidence.value}] {insight.statement}")
    if state.get("errors"):
        print("Notes:")
        for error in state["errors"]:
            print(f"  ! {error}")
    print("=" * 64)
    print(brief.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
