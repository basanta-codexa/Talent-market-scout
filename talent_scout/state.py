"""The LangGraph state schema.

A single state object is threaded through every node. It is a ``TypedDict`` so
LangGraph can merge the partial updates nodes return. ``total=False`` makes
every key optional, because the state is *built up* as the graph runs rather
than known up front. The comment on each field names the node that fills it.

Routing decisions are deliberately **not** stored as booleans here. Things like
"is the request clear?" and "do we have enough postings?" are computed by small
router functions from the data itself, so the flags cannot drift out of sync
with the state they describe.
"""

from __future__ import annotations

from typing import TypedDict

from talent_scout.models import (
    Clarification,
    FetchStats,
    HiringRequest,
    MarketAnalysis,
    MarketBrief,
    Posting,
    PostingEvidence,
    RunNotes,
    SearchPlan,
)


class AgentState(TypedDict, total=False):
    # --- Intake (Step 1): the structured hiring request ---------------------
    request: HiringRequest

    # --- Human-in-the-loop (Step 2) ----------------------------------------
    # Intake populates this when the request is ambiguous. Questions start with
    # ``answer=None``; the clarify node fills them in after the pause.
    clarifications: list[Clarification]

    # --- Planning & fetching (Step 3) --------------------------------------
    search_plan: SearchPlan
    plan_approved: bool  # set after the optional plan-approval pause
    postings: list[Posting]
    fetch_attempts: int  # 0..2; incremented each time we broaden the search
    sightings: dict[str, int]  # posting id -> times seen across queries (dedupe)
    fetch_stats: FetchStats  # raw / valid / rejected / deduplicated counts
    last_fetch_new_unique: int  # new unique postings seen in the latest fetch attempt

    # --- Analysis (Step 4) -------------------------------------------------
    analysis: MarketAnalysis
    evidence: list[PostingEvidence]  # compact register built from the deduplicated postings

    # --- Brief (Step 5) ----------------------------------------------------
    brief: MarketBrief
    run_notes: RunNotes

    # --- Robustness (Step 6) & progress ------------------------------------
    errors: list[str]
    status: str
