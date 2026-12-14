# Talent Market Scout

A small LangGraph + LangChain agent that turns a hiring request into a market brief.
It checks whether the request is specific enough, asks follow-up questions when needed,
builds a search plan for approval, fetches real job postings from Adzuna, and then
summarizes demand, pay, skills, and hiring outlook.

Built for the Joveo Talent Agent technical assessment.

Submission notes: [WRITEUP.md](WRITEUP.md) | [DEMO.md](DEMO.md)

## How it works

```text
intake -> clarify -> plan -> approve plan -> fetch -> analyze -> brief
```

There are two human checkpoints:

- **Clarify**: if the request is too vague (for example, `Engineer, Texas`), the agent asks
  1-3 short questions. The answers are fed back into the search plan.
- **Approve plan**: the proposed titles, location, look-back window, and target count are
  shown before any Adzuna calls are made. The plan can be approved or edited. A rejection or
  invalid edit keeps the run paused instead of fetching.

After fetching, the agent keeps an audit trail and removes obvious off-target titles before
analysis. The numbers in the brief are computed in code: relevance filtering, salary
annualization, medians, pay-disclosure share, recency, employer counts, deduplication, skill
counts, confidence, and hiring outlook. The model is used for the parts that need judgment:
clarity, search planning, skill extraction, and the final narrative.

Each finding includes posting IDs from a compact evidence register. The brief can only cite
IDs that exist in that register.

Confidence is rule-based:
- **Low**: fewer than 3 supporting postings, or a broad claim supported by only one employer.
- **Medium**: 3-9 supporting postings across at least two employers.
- **High**: 10+ supporting postings across at least two employers.

Hiring outlook is also rule-based:
- **Favourable**: thin market (fewer than 5 postings) or stale market (under 30% recent).
- **Hard to fill**: one employer holds at least half of the postings.
- **Competitive**: otherwise.

## Setup

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # then fill in your keys
```

## Run

```powershell
# Web UI (recommended)
python -m talent_scout.web
# then open http://127.0.0.1:8000

# CLI - clear request
python -m talent_scout.demo "Data Analyst, Bangalore"

# CLI - ambiguous request (clarification + plan approval)
python -m talent_scout.demo "Engineer, Texas"

# Legacy Streamlit UI (same graph)
streamlit run app.py
```

## Sample outputs

Two saved runs are in [`samples/`](samples/). Each run includes a JSON record and a
recruiter-facing Markdown brief. The JSON contains the evidence register and fetch audit
(raw/valid/rejected/duplicate/unique/off-target counts).

| Run | Request | What happened |
| --- | --- | --- |
| Clear | `Data Analyst, Bangalore` | No clarification needed. Plan approved before fetch. 70 raw/valid rows, 1 duplicate, 69 unique, 50 off-target removed, 19 relevant postings analyzed. |
| Ambiguous | `Engineer, Texas` | Two clarification questions answered (`Software engineer`, `Austin`). Plan approved before fetch. 106 raw/valid rows, 44 duplicates, 62 unique, 37 off-target removed, 25 relevant postings analyzed. |

Both samples were run against Adzuna and Gemini on 2026-12-14. See
[`samples/README.md`](samples/README.md) for the exact commands.

Regenerate:

```powershell
python -m scripts.generate_samples `
    --name clear_data_analyst_bangalore `
    --request "Data Analyst, Bangalore"

python -m scripts.generate_samples `
    --name ambiguous_engineer_texas `
    --request "Engineer, Texas" `
    --answers "Software engineer;Austin"
```

Each run uses Adzuna quota. Existing files are not overwritten unless `--force` is passed.

## Tests

```powershell
python -m pytest -q
```

The test suite runs offline. No network calls, API keys, or live LLM calls are required.

## Configuration

| Variable | Purpose |
| --- | --- |
| `LLM_PROVIDER` | Primary provider: `gemini` (default) or `groq` |
| `GOOGLE_API_KEY` | Google Gemini API key |
| `GEMINI_MODEL` | Optional Gemini model override (default `gemini-3.5-flash-lite`) |
| `GROQ_API_KEY` | Groq API key (fallback provider) |
| `GROQ_MODEL` | Optional Groq model override (default `openai/gpt-oss-120b`) |
| `ADZUNA_APP_ID` | Adzuna application id |
| `ADZUNA_APP_KEY` | Adzuna application key |
| `ADZUNA_COUNTRY` | Default country code when the location is not recognized |

## Repository layout

```text
app.py                        # Legacy Streamlit UI
talent_scout/
  graph.py                    # StateGraph wiring and checkpointer
  state.py                    # AgentState
  nodes.py                    # Graph nodes and routing
  models.py                   # Pydantic models
  settings.py                 # Environment/config loading
  llm.py                      # Provider selection and fallback
  intake.py                   # Request clarity checks
  planning.py                 # Search plan generation
  relevance.py                # Off-target posting filter
  analysis.py                 # Demand and compensation analysis
  skills.py                   # Skill extraction / normalization
  brief.py                    # Brief generation and evidence checks
  search_agent.py             # Model-driven tool calling
  report.py                   # Markdown report renderer
  demo.py                     # CLI runner
  web/                        # Minimal web UI (Starlette/Jinja2)
  tools/jobs_api.py           # Adzuna client/tool

scripts/generate_samples.py   # Regenerate saved sample runs
samples/                      # Saved sample outputs
tests/                        # Offline tests
```

## Limitations

- **Posting descriptions are truncated.** Adzuna search results often return snippets, so skill counts reflect what is visible in the fetched text.
- **Salary coverage can be thin.** Only employer-disclosed salaries in a known currency are used for pay stats. Predicted values and unknown/mismatched currencies are excluded.
- **Relevance filtering is heuristic.** The off-target title filter removes obvious mismatches, but borderline titles can still slip through or be dropped.
- **Country detection is heuristic.** Common locations are recognized; unknown locations fall back to `ADZUNA_COUNTRY`.
- **Runs are in-memory.** Checkpoints and web run history are process-local and are lost when the server stops. The web UI is local and unauthenticated.
