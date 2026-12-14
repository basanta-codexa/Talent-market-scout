"""Thin service layer around the existing LangGraph agent.

Routes call this module; this module calls the graph. It keeps a small
process-local run registry so the UI can list runs and download outputs during
the lifetime of the server process.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from langgraph.types import Command

from talent_scout.graph import build_graph
from talent_scout.models import HiringRequest, MarketBrief, SearchPlan
from talent_scout.report import brief_to_markdown

RunStatus = Literal[
    "clarification_required",
    "plan_approval_required",
    "completed",
    "failed",
]


@dataclass
class RunRecord:
    thread_id: str
    created_at: datetime
    updated_at: datetime
    status: RunStatus
    request: HiringRequest
    state: dict[str, Any]
    interrupt: dict[str, Any] | None = None
    error: str | None = None

    @property
    def title(self) -> str:
        plan = self.state.get("search_plan")
        if plan is not None:
            role = plan.title_variants[0] if plan.title_variants else self.request.role
            location = plan.location or self.request.location
            return f"{role} in {location}"
        return f"{self.request.role} in {self.request.location}"


_graph = None
_graph_lock = threading.Lock()
_runs: dict[str, RunRecord] = {}
_runs_lock = threading.Lock()


def get_graph():
    global _graph
    if _graph is None:
        with _graph_lock:
            if _graph is None:
                _graph = build_graph()
    return _graph


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def _current_interrupt(state: dict[str, Any]) -> dict[str, Any] | None:
    interrupts = state.get("__interrupt__") or []
    if not interrupts:
        return None
    value = interrupts[0].value
    return dict(value) if isinstance(value, dict) else {"value": value}


def _status_for(state: dict[str, Any], interrupt: dict[str, Any] | None) -> RunStatus:
    if interrupt is not None:
        kind = interrupt.get("type")
        if kind == "clarification":
            return "clarification_required"
        if kind == "plan_approval":
            return "plan_approval_required"
        return "failed"
    if state.get("brief") is not None:
        return "completed"
    return "failed"


def _store(record: RunRecord) -> RunRecord:
    with _runs_lock:
        _runs[record.thread_id] = record
    return record


def get_run(thread_id: str) -> RunRecord | None:
    with _runs_lock:
        return _runs.get(thread_id)


def list_runs() -> list[RunRecord]:
    with _runs_lock:
        runs = list(_runs.values())
    return sorted(runs, key=lambda r: r.updated_at, reverse=True)


def _record_from_state(
    thread_id: str,
    request: HiringRequest,
    state: dict[str, Any],
    *,
    created_at: datetime | None = None,
) -> RunRecord:
    interrupt = _current_interrupt(state)
    status = _status_for(state, interrupt)
    now = _now()
    existing = get_run(thread_id)
    return RunRecord(
        thread_id=thread_id,
        created_at=created_at or (existing.created_at if existing else now),
        updated_at=now,
        status=status,
        request=request,
        state=state,
        interrupt=interrupt,
        error=None if status != "failed" or interrupt else "The run ended unexpectedly.",
    )


def start_run(request: HiringRequest) -> RunRecord:
    thread_id = uuid.uuid4().hex
    try:
        state = get_graph().invoke({"request": request}, _config(thread_id))
    except Exception as exc:
        now = _now()
        record = RunRecord(
            thread_id=thread_id,
            created_at=now,
            updated_at=now,
            status="failed",
            request=request,
            state={"request": request, "errors": [str(exc)]},
            error=str(exc),
        )
        return _store(record)
    return _store(_record_from_state(thread_id, request, state))


def resume_run(thread_id: str, resume_value: Any) -> RunRecord:
    record = get_run(thread_id)
    if record is None:
        raise KeyError(thread_id)
    if record.status not in {"clarification_required", "plan_approval_required"}:
        return record
    try:
        state = get_graph().invoke(Command(resume=resume_value), _config(thread_id))
    except Exception as exc:
        record.updated_at = _now()
        record.status = "failed"
        record.error = str(exc)
        record.interrupt = None
        record.state = {**record.state, "errors": [*(record.state.get("errors") or []), str(exc)]}
        return _store(record)
    updated = _record_from_state(
        thread_id, record.request, state, created_at=record.created_at
    )
    return _store(updated)


def _require_completed(record: RunRecord) -> None:
    if record.status != "completed" or record.state.get("brief") is None:
        raise ValueError("Run is not completed")


def brief_markdown(record: RunRecord) -> str:
    _require_completed(record)
    state = record.state
    return brief_to_markdown(
        request=state["request"],
        search_plan=state["search_plan"],
        analysis=state["analysis"],
        brief=state["brief"],
        clarifications=state.get("clarifications") or [],
        errors=state.get("errors") or [],
        evidence=state.get("evidence"),
        fetch_stats=state.get("fetch_stats"),
        generated_on=record.updated_at.date(),
    )


def brief_json(record: RunRecord) -> dict[str, Any]:
    _require_completed(record)
    state = record.state
    brief: MarketBrief = state["brief"]
    return {
        "thread_id": record.thread_id,
        "generated_at": record.updated_at.isoformat(),
        "request": state["request"].model_dump(mode="json"),
        "search_plan": state["search_plan"].model_dump(mode="json"),
        "plan_approved": state.get("plan_approved"),
        "clarifications": [
            c.model_dump(mode="json") for c in (state.get("clarifications") or [])
        ],
        "analysis": state["analysis"].model_dump(mode="json"),
        "evidence": [e.model_dump(mode="json") for e in (state.get("evidence") or [])],
        "brief": brief.model_dump(mode="json"),
        "run_notes": state.get("run_notes").model_dump(mode="json")
        if state.get("run_notes")
        else brief.run_notes.model_dump(mode="json"),
        "fetch_stats": state.get("fetch_stats").model_dump(mode="json")
        if state.get("fetch_stats")
        else None,
        "fetch_attempts": state.get("fetch_attempts"),
        "errors": state.get("errors") or [],
        "status": state.get("status"),
    }


def reset_for_tests() -> None:
    """Clear process-local state (used by tests)."""
    global _graph
    with _runs_lock:
        _runs.clear()
    with _graph_lock:
        _graph = None
