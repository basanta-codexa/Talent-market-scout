# Demo walkthrough — 2:45 script

A screen recording for the Joveo assessment: walk through the graph and code, run the
ambiguous request live, and explain the key design decisions. Keep it under three minutes.

## Before recording

- Repo root, `.venv` activated, terminal font ≥16 pt.
- Do **not** open `.env`; only `.env.example` is safe to show.
- Close notifications and unrelated windows.
- If the Adzuna quota is exhausted, run the clear request against the saved
  `samples/` artefacts and say so; do not fake a live result.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -q          # optional quick confidence check: 82 passed
```

---

## 0:00–0:20 — Context

**Show:** README top section.

**Say:** "This is a human-in-the-loop LangGraph agent. It takes a hiring request, asks for
missing detail, fetches real Adzuna postings, analyses demand, pay and skills, and writes a
structured market brief. I'll run the ambiguous case, then show the graph and the key
decisions."

## 0:20–0:50 — Graph and state

**Show:** `talent_scout/graph.py` (node wiring and both conditional edges), then
`talent_scout/state.py`.

**Say:** "Six nodes: intake, clarify, plan, fetch, analyze, brief. The two decisions are
explicit conditional edges — clarify or skip, fetch again or analyze. State is a typed
`TypedDict` of Pydantic models, so every node returns a validated partial update. Routers
compute decisions from the data instead of storing booleans, so they cannot drift."

Point out: `interrupt()` and `MemorySaver` make the pause resumable on the same thread.

## 0:50–1:30 — Live human-in-the-loop run

```powershell
python -m talent_scout.demo "Engineer, Texas" --answers "Software engineer;Austin;Mid-level"
```

**Say while it pauses:** "It judged 'Engineer, Texas' ambiguous and asked targeted
questions — discipline, city, and usually seniority. I'm answering software, Austin and
mid-level in order. Blank answers are recorded as '(no answer provided)'; extra answers are
harmless."

**When it finishes, point at the new output:**

- The plan should now name **Software Engineer** (with broader variants) in **Austin,
  Texas**.
- `Clarifications on record` shows each question and answer.

**Say:** "The answers are not just logged — the plan used them. The retry list is ordered
specific to broad, which is what the fetch loop broadens through if the first query returns
too few postings."

## 1:30–1:55 — The brief and traceability

**Show:** `samples/ambiguous_engineer_texas.md`.

**Say:** "The JSON is the machine-readable record; the Markdown is what a CSM reads. Every
number traces to the postings: the snapshot shows 50 analysed and the pay coverage, each
insight carries a confidence tag and its posting count, and the run notes list the
questions, answers and assumptions. The saved version was generated live; this brief was
re-rendered from the saved analysis after a wording fix."

## 1:55–2:25 — The interesting code

**Show, briefly:**

1. `talent_scout/search_agent.py` — `search_jobs` is bound with `bind_tools`; the model
   picks the first attempt's calls, capped at two.
2. `talent_scout/llm.py` — `structured_call` retries on Groq if Gemini errors or returns
   no output.
3. `talent_scout/skills.py` — postings are batched; skills are counted once per posting and
   variants like Postgres/PostgreSQL are merged in code, not trusted to the model.
4. `talent_scout/analysis.py` — deterministic salary annualisation, median, middle 50%,
   disclosure share, recency and top employers.

**Say:** "The rule is: model for judgement, code for correctness. The brief is produced
through Pydantic models, never parsed from free text. Retries and fallbacks are
deterministic so the free Adzuna quota can't be burned by a bad model plan."

## 2:25–2:45 — Honest failure modes and close

**Show:** README "Known limitations" (or `WRITEUP.md` failure-modes section).

**Say:** "The main weakness is data quality: Adzuna returns truncated descriptions, so
skill counts show emphasis rather than true prevalence, and salary coverage is often thin.
Country selection is heuristic, and dedupe is by Adzuna ID, so cross-posted jobs can
inflate volume. With more time I'd add the plan-approval pause, a web UI, `Send`-parallel
batches, durable checkpoints, full job descriptions and posting-level evidence links."

**Close:** "82 offline tests, no network needed; two live samples in `samples/`."

---

## Upload

Upload unlisted to YouTube/Loom/Drive and put the link in the submission email. Keep the
repository public.
