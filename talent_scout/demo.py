"""Interactive demo of the Talent Market Scout graph.

Examples
--------
    python -m talent_scout.demo "Data Analyst, Bangalore"
    python -m talent_scout.demo "Engineer, Texas"
    python -m talent_scout.demo "Engineer, Texas" --answers "Software engineering;Mid-level"

The second and third examples trigger the human-in-the-loop pause. With
``--answers`` you can drive the pause without typing, which is handy for a
repeatable demo or a screencast.
"""

from __future__ import annotations

import argparse

from langgraph.types import Command

from talent_scout.graph import build_graph
from talent_scout.intake import parse_request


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
    args = parser.parse_args()

    request = parse_request(args.request)
    graph = build_graph()
    config = {"configurable": {"thread_id": "demo"}}

    print(f"\nHiring request: {request.role} in {request.location}")
    state = graph.invoke({"request": request}, config)

    while "__interrupt__" in state:
        questions = state["__interrupt__"][0].value["questions"]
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
