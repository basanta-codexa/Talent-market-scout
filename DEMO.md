# Demo walkthrough â€” 2:45 script

A screen recording for the Joveo assessment: walk through the graph and code, run the
ambiguous request live, and explain the key design decisions. Keep it under three minutes.

## Before recording

- Repo root, `.venv` activated, terminal font â‰¥16 pt.
- Do **not** open `.env`; only `.env.example` is safe to show.
- Close notifications and unrelated windows.
- If the Adzuna quota is exhausted, run the clear request against the saved
  `samples/` artefacts and say so; do not fake a live result.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -q          # optional quick confidence check: 159 passed
```

Prefer to record the web UI? Run `streamlit run app.py`; it shows the same two pauses as
forms and renders the final brief. The narration and timings below still apply.

---

## 0:00â€“0:20 â€” Context

**Show:** README top section.

**Say:** "This is a human-in-the-loop LangGraph agent. It takes a hiring request, asks for
missing detail, fetches real Adzuna postings, analyses demand, pay and skills, and writes a
structured market brief. I'll run the ambiguous case, then show the graph and the key
decisions."

## 0:20â€“0:50 â€” Graph and state

**Show:** `talent_scout/graph.py` (node wiring and both conditional edges), then
`talent_scout/state.py`.

**Say:** "Seven nodes: intake, clarify, plan, approve_plan, fetch, analyze, brief. There are
two human checkpoints â€” clarify or skip, then approve or edit the plan â€” and two routing
decisions, both explicit conditional edges. State is a typed `TypedDict` of Pydantic models,
so every node returns a validated partial update. Routers compute decisions from the data
instead of storing booleans, so they cannot drift."

Point out: `interrupt()` and `MemorySaver` make both pauses resumable on the same thread.

## 0:50â€“1:35 â€” Live human-in-the-loop run

```powershell
python -m talent_scout.demo "Engineer, Texas" --answers "Software engineer;Austin;Mid-level"
```

**Say while it asks questions:** "It judged 'Engineer, Texas' ambiguous and asked targeted
questions â€” here, discipline and city. I'm answering software and Austin; blank answers are
recorded as '(no answer provided)' and extra answers are harmless."

**When the proposed plan appears, pause on it:** "Before it spends a single Adzuna call, it
stops again with the plan it intends to run. I can press Enter to approve it, or type `edit`
to change titles, location, window or target." Press **Enter** to approve.

**When it finishes, point at the new output:**

- The plan now names **Software Engineer** (with broader variants) in **Austin, TX**.
- `Clarifications on record` shows each question and answer.

**Say:** "The answers are not just logged â€” the plan used them. The retry list is ordered
specific to broad, which is what the fetch loop broadens through if the first query returns
too few postings. Both pauses ride the same checkpoint thread."

## 1:35â€“1:55 â€” The brief and traceability

**Show:** `samples/ambiguous_engineer_texas.md`.

**Say:** "The JSON is the machine-readable record; the Markdown is what a CSM reads. Every
number traces to real postings: the fetch audit shows raw, valid, rejected, duplicate and
unique counts; each insight cites posting IDs that link to the advert; the outlook cites its
evidence; and the appendix is the compact evidence register. The model may only cite IDs it
was given â€” invented ones are dropped. Confidence and the hiring outlook are computed in code
from the verified evidence, so the model can't overstate them. Both samples were regenerated
as full live runs through both pauses."

## 1:55â€“2:25 â€” The interesting code

**Show, briefly:**

1. `talent_scout/search_agent.py` â€” `search_jobs` is bound with `bind_tools`; the model
   picks the first attempt's calls, capped at two.
2. `talent_scout/llm.py` â€” `structured_call` retries on Groq if Gemini errors or returns
   no output.
3. `talent_scout/skills.py` â€” postings are batched; skills are counted once per posting and
   variants like Postgres/PostgreSQL are merged in code, not trusted to the model.
4. `talent_scout/analysis.py` â€” deterministic salary annualisation, median, middle 50%,
   disclosure share, recency and top employers.

**Say:** "The rule is: model for judgement, code for correctness. The brief is produced
through Pydantic models, never parsed from free text. Retries and fallbacks are
deterministic so the free Adzuna quota can't be burned by a bad model plan."

## 2:25â€“2:45 â€” Honest failure modes and close

**Show:** README "Known limitations" (or `WRITEUP.md` failure-modes section).

**Say:** "The main weakness is data quality: Adzuna returns truncated descriptions, so
skill counts show emphasis rather than true prevalence, and salary coverage is often thin.
Country selection is heuristic, and dedupe is by Adzuna ID, so cross-posted jobs can
inflate volume. With more time I'd add durable checkpoints, fuller descriptions, relevance
filtering for broad titles and a golden-set evaluation."

**Close:** "159 offline tests, no network needed; two live samples in `samples/`."

---

## Upload

Upload unlisted to YouTube/Loom/Drive and put the link in the submission email. Keep the
repository public.
