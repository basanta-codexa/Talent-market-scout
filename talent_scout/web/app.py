"""Starlette web app for the Talent Market Scout.

Run with:
    uvicorn talent_scout.web.app:app --reload
or:
    python -m talent_scout.web
"""

from __future__ import annotations

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.applications import Starlette
from starlette.datastructures import FormData
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from talent_scout.models import HiringRequest, SearchPlan
from talent_scout.settings import get_settings
from talent_scout.web import service
from talent_scout.web.service import RunRecord

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES = Environment(
    loader=FileSystemLoader(str(BASE_DIR / "templates")),
    autoescape=select_autoescape(["html", "xml"]),
)



def _static_version() -> str:
    # Simple cache bust for local dev.
    return "2"


def _safe_next_url(url: str | None, fallback: str = "/") -> str:
    if not url:
        return fallback
    if url.startswith("/") and not url.startswith("//"):
        return url
    return fallback


def _render(template: str, request: Request, *, status_code: int = 200, **context: Any) -> HTMLResponse:
    settings = get_settings()
    tpl = TEMPLATES.get_template(template)
    body = tpl.render(
        request=request,
        settings=settings,
        runs=service.list_runs(),
        static_version=_static_version(),
        nav_active=context.pop("nav_active", "new"),
        page_title=context.pop("page_title", "Talent Market Scout"),
        **context,
    )
    return HTMLResponse(body, status_code=status_code)


def _run_or_404(thread_id: str) -> RunRecord:
    run = service.get_run(thread_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


def _form_value(form: FormData, name: str) -> str:
    value = form.get(name, "")
    return value.strip() if isinstance(value, str) else ""


async def index(request: Request) -> Response:
    return _render(
        "new_analysis.html",
        request,
        page_title="New market analysis",
        nav_active="new",
        form={},
        errors={},
    )


async def history(request: Request) -> Response:
    return _render(
        "history.html",
        request,
        page_title="Analysis history",
        nav_active="history",
    )


async def new_run(request: Request) -> Response:
    form = await request.form()
    role = _form_value(form, "role")
    location = _form_value(form, "location")
    form_state = {
        "role": role,
        "location": location,
    }
    errors: dict[str, str] = {}
    if not role:
        errors["role"] = "Job title is required."
    if not location:
        errors["location"] = "Location is required."
    if errors:
        return _render(
            "new_analysis.html",
            request,
            page_title="New market analysis",
            nav_active="new",
            form=form_state,
            errors=errors,
            status_code=400,
        )
    try:
        hiring_request = HiringRequest(role=role, location=location)
    except Exception as exc:
        errors["form"] = str(exc)
        return _render(
            "new_analysis.html",
            request,
            page_title="New market analysis",
            nav_active="new",
            form=form_state,
            errors=errors,
            status_code=400,
        )
    run = service.start_run(hiring_request)
    return RedirectResponse(url=f"/runs/{run.thread_id}", status_code=303)


def _clarification_context(run: RunRecord) -> dict[str, Any]:
    interrupt = run.interrupt or {}
    questions = interrupt.get("questions") or []
    # Preserve order and keep shape simple.
    items = []
    for idx, question in enumerate(questions):
        if isinstance(question, str):
            items.append({"key": str(idx), "label": question})
        elif isinstance(question, dict):
            label = question.get("question") or question.get("label") or str(question)
            key = str(question.get("key") or question.get("id") or idx)
            items.append({"key": key, "label": str(label)})
        else:
            items.append({"key": str(idx), "label": str(question)})
    return {"questions": items, "raw": interrupt}


def _plan_context(run: RunRecord, form: dict[str, Any] | None = None) -> dict[str, Any]:
    interrupt = run.interrupt or {}
    plan_data = interrupt.get("search_plan") or {}
    plan = SearchPlan.model_validate(plan_data)
    current = form or {
        "title_variants": "; ".join(plan.title_variants),
        "location": plan.location,
        "days_back": str(plan.days_back),
        "target_postings": str(plan.target_postings),
        "currency": plan.currency or "",
    }
    return {
        "plan": plan,
        "form": current,
        "warnings": interrupt.get("warnings") or [],
        "instructions": interrupt.get("instructions") or "",
    }


def _completed_context(run: RunRecord) -> dict[str, Any]:
    state = run.state
    analysis = state["analysis"]
    brief = state["brief"]
    evidence = state.get("evidence") or []
    evidence_by_id = {item.posting_id: item for item in evidence}
    # Build evidence lookup for insights/outlook.
    def resolve(ids: list[str]) -> list[dict[str, Any]]:
        items = []
        for posting_id in ids:
            item = evidence_by_id.get(posting_id)
            if item is None:
                items.append({"posting_id": posting_id, "missing": True})
            else:
                items.append({"posting_id": posting_id, "evidence": item, "missing": False})
        return items

    insight_cards = []
    for index, insight in enumerate(brief.insights):
        insight_cards.append(
            {
                "index": index,
                "insight": insight,
                "evidence": resolve(insight.evidence_ids),
            }
        )
    outlook_evidence = resolve(brief.outlook_evidence_ids)
    compensation = analysis.compensation
    demand = analysis.demand
    skills = analysis.skills
    max_skill_count = max((s.count for s in skills), default=0)
    skill_rows = []
    for skill in skills:
        pct = (skill.count / analysis.postings_analyzed * 100) if analysis.postings_analyzed else 0
        skill_rows.append({"skill": skill, "pct": pct, "evidence": resolve(skill.posting_ids[:10])})
    employer_rows = []
    for employer in demand.top_employers:
        pct = (employer.count / demand.total_postings * 100) if demand.total_postings else 0
        employer_rows.append({"employer": employer, "pct": pct})
    return {
        "analysis": analysis,
        "brief": brief,
        "demand": demand,
        "compensation": compensation,
        "skills": skill_rows,
        "max_skill_count": max_skill_count,
        "employers": employer_rows,
        "insight_cards": insight_cards,
        "outlook_evidence": outlook_evidence,
        "evidence": evidence,
        "evidence_by_id": evidence_by_id,
        "fetch_stats": state.get("fetch_stats"),
        "errors": state.get("errors") or [],
        "clarifications": state.get("clarifications") or [],
        "search_plan": state.get("search_plan"),
    }


def _render_run(request: Request, run: RunRecord, **extra: Any) -> HTMLResponse:
    context: dict[str, Any] = {
        "page_title": run.title,
        "nav_active": "history" if run.status == "completed" else "new",
        "run": run,
    }
    if run.status == "clarification_required":
        context.update(_clarification_context(run))
        template = "clarification.html"
    elif run.status == "plan_approval_required":
        plan_context = _plan_context(run, form=extra.pop("plan_form", None))
        context.update(plan_context)
        context.update(extra)
        template = "plan_approval.html"
    elif run.status == "completed":
        context.update(_completed_context(run))
        template = "results.html"
    else:
        template = "failed.html"
        context["error"] = run.error or "The run did not complete."
    context.update(extra)
    return _render(template, request, **context)


async def run_detail(request: Request) -> Response:
    run = _run_or_404(request.path_params["thread_id"])
    return _render_run(request, run)


async def submit_clarification(request: Request) -> Response:
    run = _run_or_404(request.path_params["thread_id"])
    if run.status != "clarification_required":
        return RedirectResponse(url=f"/runs/{run.thread_id}", status_code=303)
    form = await request.form()
    interrupt = run.interrupt or {}
    questions = interrupt.get("questions") or []
    answers: list[str] = []
    for idx, _question in enumerate(questions):
        value = form.get(f"answer_{idx}", "")
        if not isinstance(value, str):
            value = ""
        answers.append(value.strip())
    run = service.resume_run(run.thread_id, answers)
    return RedirectResponse(url=f"/runs/{run.thread_id}", status_code=303)


def _parse_plan_form(form: FormData, existing: SearchPlan) -> tuple[dict[str, Any], dict[str, str], SearchPlan | None]:
    raw = {
        "title_variants": _form_value(form, "title_variants"),
        "location": _form_value(form, "location"),
        "days_back": _form_value(form, "days_back"),
        "target_postings": _form_value(form, "target_postings"),
        "currency": _form_value(form, "currency").upper(),
    }
    errors: dict[str, str] = {}
    variants = [v.strip() for v in raw["title_variants"].split(";") if v.strip()]
    if not variants:
        errors["title_variants"] = "Enter at least one job title."
    location = raw["location"]
    if not location:
        errors["location"] = "Location is required."
    try:
        days_back = int(raw["days_back"])
        if days_back < 1 or days_back > 365:
            raise ValueError
    except ValueError:
        errors["days_back"] = "Enter a number between 1 and 365."
        days_back = existing.days_back
    try:
        target_postings = int(raw["target_postings"])
        if target_postings < 1 or target_postings > 200:
            raise ValueError
    except ValueError:
        errors["target_postings"] = "Enter a number between 1 and 200."
        target_postings = existing.target_postings
    currency = raw["currency"] or None
    if currency and (len(currency) != 3 or not currency.isalpha()):
        errors["currency"] = "Use a three-letter currency code."
    if errors:
        return raw, errors, None
    try:
        plan = SearchPlan(
            title_variants=variants,
            location=location,
            days_back=days_back,
            target_postings=target_postings,
            currency=currency,
        )
    except Exception as exc:
        errors["form"] = str(exc)
        return raw, errors, None
    return raw, errors, plan


async def submit_plan(request: Request) -> Response:
    run = _run_or_404(request.path_params["thread_id"])
    if run.status != "plan_approval_required":
        return RedirectResponse(url=f"/runs/{run.thread_id}", status_code=303)
    form = await request.form()
    action = _form_value(form, "action")
    interrupt = run.interrupt or {}
    existing = SearchPlan.model_validate(interrupt.get("search_plan") or {})

    if action == "reject":
        # Rejection is a resume with approved=False. The graph re-prompts.
        run = service.resume_run(run.thread_id, {"approved": False})
        return RedirectResponse(url=f"/runs/{run.thread_id}", status_code=303)

    # Missing action can happen on non-JS/browser edge cases; default to approve.
    if not action:
        action = "approve"

    if action not in {"approve", "edit_approve"}:
        return _render_run(request, run, plan_form=None, form_errors={"form": "Unknown action."})

    raw, errors, plan = _parse_plan_form(form, existing)
    if errors:
        response = _render_run(request, run, plan_form=raw, form_errors=errors)
        response.status_code = 400
        return response

    assert plan is not None
    if action == "approve" and plan == existing:
        resume_value = {"approved": True}
    else:
        resume_value = {"approved": False, "search_plan": plan.model_dump(mode="json")}
    run = service.resume_run(run.thread_id, resume_value)
    return RedirectResponse(url=f"/runs/{run.thread_id}", status_code=303)


async def download_json(request: Request) -> Response:
    run = _run_or_404(request.path_params["thread_id"])
    try:
        payload = service.brief_json(run)
    except ValueError:
        raise HTTPException(status_code=409, detail="Run is not complete")
    name = f"market-brief-{run.thread_id[:8]}.json"
    return Response(
        content=json.dumps(payload, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


async def download_markdown(request: Request) -> Response:
    run = _run_or_404(request.path_params["thread_id"])
    try:
        md = service.brief_markdown(run)
    except ValueError:
        raise HTTPException(status_code=409, detail="Run is not complete")
    name = f"market-brief-{run.thread_id[:8]}.md"
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


async def not_found(request: Request, exc: HTTPException) -> Response:
    return _render(
        "failed.html",
        request,
        page_title="Not found",
        nav_active="new",
        run=None,
        error="The requested page was not found.",
        status_code=404,
    )


async def server_error(request: Request, exc: HTTPException) -> Response:
    return _render(
        "failed.html",
        request,
        page_title="Error",
        nav_active="new",
        run=None,
        error="Something went wrong.",
        status_code=500,
    )


def _suppress_benign_accept_error(
    loop: asyncio.AbstractEventLoop, context: dict[str, Any]
) -> None:
    """Suppress a known benign Windows Proactor accept disconnect.

    When a client disconnects during accept, asyncio's Proactor event loop logs
    "Accept failed on a socket" with OSError WinError 64
    ("The specified network name is no longer available"). This is harmless
    but noisy. Only this specific case is suppressed.
    """
    exc = context.get("exception")
    message = context.get("message", "")
    if (
        isinstance(exc, OSError)
        and getattr(exc, "winerror", None) == 64
        and message == "Accept failed on a socket"
    ):
        return
    loop.default_exception_handler(context)


@asynccontextmanager
async def _lifespan(_app: Starlette):
    if sys.platform == "win32":
        loop = asyncio.get_running_loop()
        previous = loop.get_exception_handler()
        loop.set_exception_handler(_suppress_benign_accept_error)
        try:
            yield
        finally:
            loop.set_exception_handler(previous)
    else:
        yield


routes = [
    Route("/", index, methods=["GET"]),
    Route("/runs", new_run, methods=["POST"]),
    Route("/runs/history", history, methods=["GET"]),
    Route("/runs/{thread_id}", run_detail, methods=["GET"]),
    Route("/runs/{thread_id}/clarification", submit_clarification, methods=["POST"]),
    Route("/runs/{thread_id}/plan", submit_plan, methods=["POST"]),
    Route("/runs/{thread_id}/download.json", download_json, methods=["GET"]),
    Route("/runs/{thread_id}/download.md", download_markdown, methods=["GET"]),
    Mount("/static", app=StaticFiles(directory=str(BASE_DIR / "static")), name="static"),
]

app = Starlette(
    debug=False,
    routes=routes,
    exception_handlers={404: not_found, 500: server_error},
    lifespan=_lifespan,
)
