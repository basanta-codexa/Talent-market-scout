# Talent Market Scout Agent

A human-in-the-loop AI agent (LangGraph + LangChain) that turns a hiring request into an
evidence-backed talent market brief: how many jobs are open, what they pay, which skills
employers want, and how hard the role will be to hire.

> Built for the Joveo Talent Agent technical assessment.

## Status

Step 12 — the intake clarity check is now LLM-based: it decides whether a request is specific enough and returns 1–3 targeted questions, with a keyword heuristic as fallback. Blank/vague answers are recorded as "(no answer provided)" instead of breaking the run.

### Layout

```
talent_scout/
├── __init__.py
├── models.py       # Pydantic domain models (request, postings, analysis, brief)
├── state.py        # AgentState TypedDict threaded through every graph node
├── nodes.py        # node functions + the two routers
├── graph.py        # StateGraph wiring and checkpointer
├── settings.py     # env/.env config (Gemini + Adzuna)
├── llm.py          # Gemini client factory + message_text helper
├── intake.py       # LLM clarity assessment + heuristic fallback
├── analysis.py     # pure demand/compensation analysis helpers
├── skills.py       # batched LLM skills extraction + variant merging
├── brief.py        # LLM brief generation + deterministic run notes/fallback
├── search_agent.py # model-driven tool calling against search_jobs
├── demo.py         # interactive runner (shows the pause + retry loop)
└── tools/
    └── jobs_api.py     # Adzuna client exposed as the @tool search_jobs
```

## Run the demo

```powershell
# Clear request: goes straight through
python -m talent_scout.demo "Data Analyst, Bangalore"

# Ambiguous request: pauses for clarification (answer interactively)
python -m talent_scout.demo "Engineer, Texas"

# Ambiguous request, scripted answers
python -m talent_scout.demo "Engineer, Texas" --answers "Software engineering;Mid-level"
```

## Tests

```powershell
python -m pytest -q
```

## Setup

```powershell
# 1. Create & activate the virtual environment (Python 3.13)
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure secrets
copy .env.example .env   # then fill in your keys
```

## Environment variables

| Variable | Purpose |
| --- | --- |
| `GOOGLE_API_KEY` | Google Gemini API key (free tier) |
| `ADZUNA_APP_ID` | Adzuna application id |
| `ADZUNA_APP_KEY` | Adzuna application key |
| `ADZUNA_COUNTRY` | Two-letter country code for Adzuna queries |

## Known limitations

_To be documented as the project develops._
