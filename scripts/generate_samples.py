"""Generate a sample run: full graph execution -> JSON + Markdown artefacts.

Usage (from the project root)::

    python -m scripts.generate_samples ^
        --name clear_data_analyst_bangalore ^
        --request "Data Analyst, Bangalore"

    python -m scripts.generate_samples ^
        --name ambiguous_engineer_texas ^
        --request "Engineer, Texas" ^
        --answers "Software engineer;Austin"

Each run spends Adzuna quota, so existing samples are never overwritten unless
``--force`` is passed.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from langgraph.types import Command

from talent_scout.graph import build_graph
from talent_scout.intake import parse_request
from talent_scout.report import brief_to_markdown

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "samples"
MAX_PAUSES = 4


def _run(request, answers: list[str], name: str) -> dict:
    """Invoke the graph, handling clarification and plan approval."""
    graph = build_graph()
    config = {"configurable": {"thread_id": f"sample-{name}"}}
    state = graph.invoke({"request": request}, config)

    pauses = 0
    while "__interrupt__" in state:
        pauses += 1
        if pauses > MAX_PAUSES:
            raise RuntimeError("human-in-the-loop pauses did not terminate")
        payload = state["__interrupt__"][0].value
        if payload.get("type") == "plan_approval":
            # Samples accept the proposed plan so runs stay reproducible.
            state = graph.invoke(Command(resume={"approved": True}), config)
        else:
            state = graph.invoke(Command(resume=list(answers)), config)

    return state


def _payload(name: str, state: dict, generated_on: date) -> dict:
    request = state["request"]
    analysis = state["analysis"]
    brief = state["brief"]
    return {
        "sample": name,
        "generated_on": generated_on.isoformat(),
        "request": request.model_dump(mode="json"),
        "clarifications": [
            item.model_dump(mode="json")
            for item in state.get("clarifications") or []
        ],
        "search_plan": state["search_plan"].model_dump(mode="json"),
        "plan_approved": state.get("plan_approved", False),
        "analysis": analysis.model_dump(mode="json"),
        "brief": brief.model_dump(mode="json"),
        "evidence": [
            item.model_dump(mode="json") for item in state.get("evidence") or []
        ],
        "run_notes": state["run_notes"].model_dump(mode="json"),
        "fetch_attempts": state.get("fetch_attempts"),
        "fetch_stats": (
            state["fetch_stats"].model_dump(mode="json")
            if state.get("fetch_stats")
            else None
        ),
        "status": state.get("status"),
        "errors": state.get("errors") or [],
    }


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # pragma: no cover - older consoles only
        pass

    parser = argparse.ArgumentParser(description="Generate a sample run.")
    parser.add_argument("--name", required=True, help="File stem, e.g. clear_data_analyst")
    parser.add_argument(
        "--request", required=True, help='Hiring request as "Role, Location".'
    )
    parser.add_argument(
        "--answers",
        default="",
        help="Semicolon-separated answers for the clarifying pause.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for the .json and .md files (default: samples/).",
    )
    parser.add_argument(
        "--force", action="store_true", help="Overwrite existing sample files."
    )
    parser.add_argument(
        "--generated-on",
        default=date.today().isoformat(),
        help="Date recorded in the artefacts (YYYY-MM-DD).",
    )
    args = parser.parse_args()

    output_dir: Path = args.output_dir
    json_path = output_dir / f"{args.name}.json"
    markdown_path = output_dir / f"{args.name}.md"
    if not args.force and (json_path.exists() or markdown_path.exists()):
        raise SystemExit(
            f"{args.name} already exists in {output_dir}; pass --force to regenerate."
        )

    request = parse_request(args.request)
    answers = [part.strip() for part in args.answers.split(";") if part.strip()]
    generated_on = date.fromisoformat(args.generated_on)

    print(f"Running: {request.role} in {request.location}")
    state = _run(request, answers, args.name)

    clarifications = state.get("clarifications") or []
    if clarifications:
        print("Clarification:")
        for item in clarifications:
            print(f"  Q: {item.question}")
            print(f"  A: {item.answer}")
    else:
        print("No clarification needed.")

    payload = _payload(args.name, state, generated_on)
    markdown = brief_to_markdown(
        request=request,
        search_plan=state["search_plan"],
        analysis=state["analysis"],
        brief=state["brief"],
        clarifications=clarifications,
        errors=state.get("errors") or [],
        evidence=state.get("evidence"),
        fetch_stats=state.get("fetch_stats"),
        generated_on=generated_on,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    markdown_path.write_text(markdown, encoding="utf-8")

    print(f"Postings analysed: {state['analysis'].postings_analyzed}")
    fetch_stats = state.get("fetch_stats")
    if fetch_stats:
        print(
            "Fetch audit: "
            f"raw={fetch_stats.raw_results}, valid={fetch_stats.valid_postings}, "
            f"rejected={fetch_stats.rejected_postings}, "
            f"duplicates={fetch_stats.duplicates_removed}"
        )
    print(f"Evidence records: {len(state.get('evidence') or [])}")
    print(f"Saved: {json_path}")
    print(f"Saved: {markdown_path}")


if __name__ == "__main__":
    main()
