# Talent Market Scout Agent

A human-in-the-loop AI agent (LangGraph + LangChain) that turns a hiring request into an
evidence-backed talent market brief: how many jobs are open, what they pay, which skills
employers want, and how hard the role will be to hire.

> Built for the Joveo Talent Agent technical assessment.

**Submission docs:** [one-page write-up](WRITEUP.md) · [demo walkthrough script](DEMO.md)

## Sample outputs

Two complete runs live in [`samples/`](samples/), each as a machine-readable JSON record
and a recruiter-facing Markdown brief:

| Run | Request | What it demonstrates |
| --- | --- | --- |
| **Clear** | `Data Analyst, Bangalore` | Straight-through run, no clarification pause. Plan approved before fetching. 50 postings, 1 fetch attempt. |
| **Ambiguous** | `Engineer, Texas` | Pauses to ask 3 questions. Answers "Software engineer" and "Austin"; the seniority question is left blank and recorded as `(no answer provided)`. The plan becomes *Software Engineer* in *Austin, TX* — proving the answers actually change the search. |

Both were executed live against Adzuna and Gemini on 2026-12-13, including the plan-approval
pause. See [`samples/README.md`](samples/README.md) for provenance and commands.

## How it works

```
START → intake ─┬─ clarify ─┐
                └─ plan ────┴→ approve_plan → fetch ─┬─ fetch (broaden, max 2)
                                                      └─ analyze → brief → END
```

| Node | Responsibility |
| --- | --- |
| `intake` | LLM clarity check: is the request specific enough? Returns 1–3 questions when not. Keyword heuristic as fallback. |
| `clarify` | Human-in-the-loop pause via `interrupt()`. Resumes with `Command(resume=answers)` on the same checkpoint thread. |
| `plan` | LLM builds the search plan from the request **and the answers**: 1–3 title variants (specific→broad), location, date window, target size, currency. |
| `approve_plan` | Second pause: the user approves the plan or replaces it with an edited one before any Adzuna call is spent. Rejected or invalid edits keep the original and record why. |
| `fetch` | First attempt is **model-driven**: `search_jobs` is bound to the model and it chooses the tool calls (capped at 2). Retries are deterministic and broaden the query. Dedupes across queries. |
| `analyze` | Deterministic demand and compensation (annualised salaries, median + middle 50%, pay-disclosure share, recency, top employers) plus batched LLM skill extraction counted once per posting. |
| `brief` | Pydantic structured output for summary, insights with confidence, recommendations and outlook. Run notes are injected deterministically; a factual fallback keeps the graph alive if the model fails. |

Both conditional edges are explicit in `graph.py`; both decisions are computed from state
data rather than stored flags, so they cannot drift.

## Repository layout

```
talent_scout/
├── models.py       # Pydantic domain models (request, postings, analysis, brief)
├── state.py        # AgentState TypedDict threaded through every graph node
├── nodes.py        # node functions + the two routers
├── graph.py        # StateGraph wiring and checkpointer
├── settings.py     # env/.env config (LLM providers + Adzuna)
├── llm.py          # provider factory, structured_call with fallback, message_text
├── intake.py       # LLM clarity assessment + heuristic fallback
├── planning.py     # LLM search plan built from request + clarification answers
├── analysis.py     # pure demand/compensation analysis helpers
├── skills.py       # batched LLM skills extraction + variant merging
├── brief.py        # LLM brief generation + deterministic run notes/fallback
├── search_agent.py # model-driven tool calling against search_jobs
├── report.py       # deterministic Markdown renderer
├── demo.py         # interactive runner (shows the pause + retry loop)
└── tools/
    └── jobs_api.py     # Adzuna client exposed as the @tool search_jobs

scripts/
└── generate_samples.py # live run → JSON + Markdown artefacts

samples/                # two completed runs (+ README)
tests/                  # 90 offline tests
```

## Quickstart

```powershell
# 1. Create & activate the virtual environment (Python 3.13)
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure secrets
copy .env.example .env   # then fill in your keys
```

## Run the demo

```powershell
# Clear request: goes straight through
python -m talent_scout.demo "Data Analyst, Bangalore"

# Ambiguous request: pauses for clarification (answer interactively)
python -m talent_scout.demo "Engineer, Texas"

# Ambiguous request, scripted answers, auto-approved plan
python -m talent_scout.demo "Engineer, Texas" --answers "Software engineering;Austin;Mid-level" --approve-plan
```

Every run pauses once more to approve the plan. Leave out `--approve-plan` to review it
interactively; type `edit` at that prompt to change titles, location, window or target
before any Adzuna call is made.

## Generate sample artefacts

```powershell
# No Adzuna call is made by these commands beyond the run itself; existing
# samples are protected unless --force is passed.
python -m scripts.generate_samples `
    --name clear_data_analyst_bangalore `
    --request "Data Analyst, Bangalore"

python -m scripts.generate_samples `
    --name ambiguous_engineer_texas `
    --request "Engineer, Texas" `
    --answers "Software engineer;Austin"
```

## Tests

```powershell
python -m pytest -q
```

90 offline tests. No test needs a network call, an API key, or an LLM: models and the
Adzuna client are faked at the boundaries.

## Environment variables

| Variable | Purpose |
| --- | --- |
| `LLM_PROVIDER` | Primary provider: `gemini` (default) or `groq` |
| `GOOGLE_API_KEY` | Google Gemini API key (free tier) |
| `GEMINI_MODEL` | Optional Gemini model override (default `gemini-3.5-flash-lite`) |
| `GROQ_API_KEY` | Groq API key (second provider / automatic fallback) |
| `GROQ_MODEL` | Optional Groq model override (default `openai/gpt-oss-120b`) |
| `ADZUNA_APP_ID` | Adzuna application id |
| `ADZUNA_APP_KEY` | Adzuna application key |
| `ADZUNA_COUNTRY` | Default two-letter country code when the location is not recognised |

## Design decisions

- **Typed state end to end.** `AgentState` is a `TypedDict` of Pydantic models, so nodes
  return partial updates that are validated before they enter the checkpoint.
- **Structured output, never text parsing.** Intake, planning, skills and the brief all use
  `with_structured_output(...)`. Free-text parsing would fail silently on a bad day.
- **Model where judgement helps, code where correctness matters.** The model decides
  clarity, search strategy and narrative. Salary maths, dedupe, counting rules and run
  notes are deterministic.
- **Quota discipline.** The model drives only the first fetch attempt (max 2 tool calls).
  Retries and the fallback path are deterministic, so a bad plan cannot burn the whole
  Adzuna allowance.
- **Two human checkpoints.** Clarification fixes the brief; plan approval fixes the search
  before it costs quota. Both are `interrupt()` pauses on the same checkpoint thread, and
  both degrade gracefully when the user skips or rejects them.
- **Provider fallback.** `structured_call` retries on the other provider when the primary
  errors or returns no output. Gemini and Groq are both verified live.
- **Graceful degradation.** Every LLM-dependent step has a deterministic fallback, and
  every network failure is appended to `errors` instead of crashing the run.

## Known limitations

- **Truncated job descriptions.** Adzuna's search endpoint returns only a snippet of each
  advert, so skill frequencies show which skills are *emphasised*, not their absolute
  prevalence. The brief treats thin evidence as low confidence.
- **Country inference is heuristic.** `search_jobs` maps common cities, states and
  countries onto Adzuna endpoints; anything unrecognised falls back to `ADZUNA_COUNTRY`.
  Ambiguous place names (e.g. Birmingham) are deliberately not guessed.
- **Salary coverage is uneven.** Salaries are annualised with standard full-time
  conventions and only usable disclosures are included. The clear sample had 4 usable
  salaries out of 50, so its pay figures are directional.
- **In-memory checkpoints.** `MemorySaver` keeps paused runs in process memory; a restart
  loses them. A durable checkpointer (SQLite/Postgres) would be the next step for
  production.
- **CLI only.** Both pauses are handled in the terminal; there is no web UI yet.
