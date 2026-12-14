# Demo walkthrough (about 2-3 minutes)

This is a short script for a live walkthrough of the project.

## Before recording

- Open the repo root and activate `.venv`.
- Do not show `.env`. Only `.env.example` is safe to show.
- Close unrelated windows/notifications.
- If API quota is low, use the saved files in `samples/` and say they are saved live runs.

Optional quick check:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -q
```

## 0:00-0:20 - What the project does

**Show:** `README.md` (top section).

**Say:** "This project is a LangGraph agent that turns a hiring request into a market brief. It can pause for clarification, propose a search plan for approval, fetch real Adzuna postings, and then produce an evidence-backed summary."

## 0:20-0:50 - Graph and state

**Show:** `talent_scout/graph.py`, then `talent_scout/state.py`.

**Say:** "The graph is explicit: intake, clarify, plan, approve_plan, fetch, analyze, brief. The two pauses are real LangGraph interrupts, and the run resumes on the same thread using a checkpointer. Routing is based on state, not on prompt text."

## 0:50-1:35 - Live ambiguous run (web UI)

Start the app:

```powershell
python -m talent_scout.web
```

Open `http://127.0.0.1:8000`.

**Do:**
1. Enter `Engineer` / `Texas` and submit.
2. Show the clarification questions and answer them (for example: `Software engineer`, `Austin`, `Junior`).
3. Show the proposed search plan. Point out that nothing is fetched until approval.
4. Approve the plan (or edit then approve).

**Say:** "The form only asks for job title and location. Because the request is ambiguous, the agent asks for the missing details. The answers change the search plan. The plan approval is a hard gate before any fetch happens."

## 1:35-2:00 - Result

**Show:** the completed result page.

**Point out:**
- summary and key metrics
- salary range (disclosed salaries only)
- top skills and top employers
- insights with evidence
- hiring outlook with reason
- download JSON / Markdown

**Say:** "The numbers come from deterministic code. The model helps with judgment and wording, but confidence and outlook are calculated from the actual evidence."

## 2:00-2:25 - Code points worth showing

1. `talent_scout/nodes.py` - clarification and plan approval interrupts.
2. `talent_scout/relevance.py` - off-target title filtering before analysis.
3. `talent_scout/brief.py` - evidence validation and deterministic confidence/outlook.
4. `talent_scout/web/service.py` - thin wrapper that starts/resumes the same graph thread.

## 2:25-2:45 - Limits / close

**Say:** "The main limits are data quality and coverage: Adzuna descriptions are snippets, salary disclosure is often sparse, and relevance filtering is heuristic. The tests run offline, and the saved sample runs are in `samples/`."

Optional CLI close:

```powershell
python -m talent_scout.demo "Engineer, Texas" --answers "Software engineer;Austin;Junior" --approve-plan
```
