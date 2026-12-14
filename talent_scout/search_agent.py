"""Model-driven search using LangChain tool calling.

The assessment requires the jobs API to be bound to the model and for the model
to decide how to use it. Here the model is given ``search_jobs`` via
``bind_tools``; we execute its tool calls, collect the postings, and feed back a
*compact* summary (counts, not full descriptions) so the next decision is cheap.

A hard cap on total tool calls protects the limited Adzuna quota.
"""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from talent_scout.llm import get_llm
from talent_scout.models import FetchStats, Posting, SearchPlan
from talent_scout.tools.jobs_api import search_jobs

MAX_ROUNDS = 2
MAX_TOOL_CALLS = 2

_SYSTEM_PROMPT = (
    "You are a job-market researcher. Use the search_jobs tool to gather real "
    "postings for the hiring request. Make focused queries (role keywords plus "
    "location), prefer up to 50 results per call, and stop once you have enough "
    "postings. Do not invent postings; only rely on tool output."
)


def _prepare_args(args: dict, plan: SearchPlan) -> dict:
    prepared = dict(args or {})
    prepared.setdefault("query", plan.title_variants[0] if plan.title_variants else "job")
    prepared.setdefault("location", plan.location)
    prepared.setdefault("max_days_old", plan.days_back)
    prepared.setdefault("results_per_page", min(50, max(1, plan.target_postings)))
    prepared.setdefault("page", 1)
    return prepared


def collect_postings(
    plan: SearchPlan,
    *,
    llm=None,
    tool=search_jobs,
    max_rounds: int = MAX_ROUNDS,
    max_calls: int = MAX_TOOL_CALLS,
) -> tuple[list[Posting], list[str], FetchStats]:
    """Let the model call ``search_jobs`` and return postings plus fetch counts."""
    model = (llm or get_llm()).bind_tools([tool])
    messages = [
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"Role: {plan.title_variants[0] if plan.title_variants else 'job'}\n"
                f"Location: {plan.location}\n"
                f"Target postings: {plan.target_postings}\n"
                f"Look back {plan.days_back} days."
            )
        ),
    ]

    seen: dict[str, Posting] = {}
    errors: list[str] = []
    stats = FetchStats()
    total_calls = 0

    for _ in range(max_rounds):
        response = model.invoke(messages)
        messages.append(response)

        tool_calls = getattr(response, "tool_calls", None) or []
        if not tool_calls:
            break

        for call in tool_calls:
            if total_calls >= max_calls:
                break
            total_calls += 1
            args = _prepare_args(call.get("args") or {}, plan)
            try:
                rows = tool.invoke(args)
            except Exception as exc:  # network / rate limit / bad args
                errors.append(f"search_jobs tool call failed: {exc}")
                rows = []

            for row in rows:
                stats.raw_results += 1
                try:
                    posting = Posting(**row)
                except Exception:
                    stats.rejected_postings += 1
                    continue
                stats.valid_postings += 1
                if posting.id in seen:
                    stats.duplicates_removed += 1
                else:
                    seen[posting.id] = posting

            messages.append(
                ToolMessage(
                    content=(
                        f"Added {len(rows)} postings "
                        f"({len(seen)} unique so far)."
                    ),
                    tool_call_id=call.get("id", ""),
                )
            )

        if total_calls >= max_calls or len(seen) >= plan.target_postings:
            break

    stats.unique_postings = len(seen)
    return list(seen.values()), errors, stats
