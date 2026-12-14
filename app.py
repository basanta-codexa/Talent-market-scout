"""Streamlit interface for the Talent Market Scout agent.

Run from the repository root::

    streamlit run app.py

The UI drives the same graph as the CLI and handles both human pauses in the
browser: clarification, then plan approval before any fetch is made.
"""

from __future__ import annotations

import re
import uuid
from datetime import date

import streamlit as st
from langgraph.types import Command

from talent_scout.graph import build_graph
from talent_scout.models import HiringRequest, SearchPlan, WorkMode
from talent_scout.report import brief_to_markdown
from talent_scout.settings import get_settings
from talent_scout.ui import current_interrupt, edit_plan, plan_decision

WORK_MODES = ("unspecified", "onsite", "remote", "hybrid")


@st.cache_resource
def graph():
    """One compiled graph per process, so paused threads survive reruns."""
    return build_graph()


def start(request: HiringRequest) -> None:
    config = {"configurable": {"thread_id": f"ui-{uuid.uuid4().hex}"}}
    with st.spinner("Checking the request..."):
        state = graph().invoke({"request": request}, config)
    st.session_state["run"] = {"config": config, "state": state}
    st.rerun()


def resume(value, message: str) -> None:
    run = st.session_state["run"]
    with st.spinner(message):
        try:
            state = graph().invoke(Command(resume=value), run["config"])
        except Exception as exc:
            st.error(f"Could not continue: {exc}")
            return
    run["state"] = state
    st.rerun()


def render_request() -> None:
    st.subheader("Hiring request")
    with st.form("request"):
        role = st.text_input("Role", placeholder="Data Analyst")
        location = st.text_input("Location", placeholder="Bangalore")
        col1, col2, col3 = st.columns(3)
        seniority = col1.text_input("Seniority", placeholder="Mid-level")
        work_mode = col2.selectbox("Work mode", WORK_MODES)
        currency = col3.text_input("Currency", placeholder="INR")
        notes = st.text_area(
            "Notes", placeholder="Constraints, must-have skills, team context"
        )
        submitted = st.form_submit_button("Search")

    if not submitted:
        return

    role, location = role.strip(), location.strip()
    if not role or not location:
        st.error("Role and location are required.")
        return

    start(
        HiringRequest(
            role=role,
            location=location,
            seniority=seniority.strip() or None,
            work_mode=WorkMode(work_mode),
            currency=currency.strip() or None,
            extra_details=notes.strip() or None,
        )
    )


def render_clarification(payload: dict, run: dict) -> None:
    thread = run["config"]["configurable"]["thread_id"]
    st.subheader("Clarification")
    st.caption("Answer what you can; blank answers are skipped.")
    with st.form(f"clarify-{thread}"):
        answers = [
            st.text_input(question, key=f"{thread}-answer-{index}")
            for index, question in enumerate(payload["questions"])
        ]
        if st.form_submit_button("Continue"):
            resume([answer.strip() for answer in answers], "Planning the search...")


def render_plan(payload: dict, run: dict) -> None:
    original = SearchPlan.model_validate(payload["search_plan"])
    thread = run["config"]["configurable"]["thread_id"]

    for warning in payload.get("warnings") or []:
        st.warning(warning)

    st.subheader("Search plan")
    st.caption("Nothing is fetched until you approve.")
    with st.form(f"plan-{thread}"):
        variants = st.text_input(
            "Title variants",
            value="; ".join(original.title_variants),
            key=f"{thread}-variants",
        )
        location = st.text_input(
            "Location", value=original.location, key=f"{thread}-location"
        )
        col1, col2, col3 = st.columns(3)
        days_back = col1.number_input(
            "Days back", 1, 365, original.days_back, key=f"{thread}-days"
        )
        target_postings = col2.number_input(
            "Target postings",
            1,
            200,
            min(original.target_postings, 200),
            key=f"{thread}-target",
        )
        currency = col3.text_input(
            "Currency", value=original.currency or "", key=f"{thread}-currency"
        )
        submitted = st.form_submit_button("Approve and fetch")

    if not submitted:
        return

    try:
        edited = edit_plan(
            original,
            variants=variants,
            location=location,
            days_back=days_back,
            target_postings=target_postings,
            currency=currency,
        )
    except ValueError as exc:
        st.error(str(exc))
        return

    resume(plan_decision(original, edited), "Fetching postings...")


def render_result(state: dict) -> None:
    plan = state["search_plan"]
    markdown = brief_to_markdown(
        request=state["request"],
        search_plan=plan,
        analysis=state["analysis"],
        brief=state["brief"],
        clarifications=state.get("clarifications") or [],
        errors=state.get("errors") or [],
        evidence=state.get("evidence"),
        fetch_stats=state.get("fetch_stats"),
        generated_on=date.today(),
    )

    st.caption(f"Fetch attempts: {state.get('fetch_attempts', 0)}")
    st.markdown(markdown)

    role = plan.title_variants[0] if plan.title_variants else state["request"].role
    location = plan.location or state["request"].location
    slug = re.sub(r"[^a-z0-9]+", "-", f"{role}-{location}".lower()).strip("-")

    left, right = st.columns([1, 1])
    left.download_button(
        "Download Markdown",
        markdown,
        file_name=f"market-brief-{slug or 'run'}.md",
        mime="text/markdown",
    )
    if right.button("New search"):
        st.session_state.pop("run", None)
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="Talent Market Scout", layout="wide")
    st.title("Talent Market Scout")

    settings = get_settings()
    provider = (settings.llm_provider or "gemini").strip().lower()
    model = settings.groq_model if provider == "groq" else settings.gemini_model
    st.caption(f"Model: {model} · Jobs: Adzuna")

    if not settings.adzuna_configured:
        st.warning("Adzuna credentials are missing; the run will produce no postings.")
    if provider == "groq" and not settings.groq_api_key:
        st.warning("GROQ_API_KEY is missing.")
    if provider == "gemini" and not settings.google_api_key:
        st.warning("GOOGLE_API_KEY is missing.")

    run = st.session_state.get("run")
    if run is None:
        render_request()
        return

    payload = current_interrupt(run["state"])
    if payload is None:
        render_result(run["state"])
    elif payload.get("type") == "clarification":
        render_clarification(payload, run)
    elif payload.get("type") == "plan_approval":
        render_plan(payload, run)
    else:
        st.error("Unexpected state from the agent.")


main()
