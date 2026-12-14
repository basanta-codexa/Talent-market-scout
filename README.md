# Talent Market Scout Agent

A human-in-the-loop agent built with LangGraph and LangChain. It takes a hiring request,
asks for anything it needs, gathers real job postings, and produces a structured market
brief: how many jobs are open, what they pay, which skills employers want, and how hard the
role is to hire.

Built for the Joveo Talent Agent technical assessment.

Submission docs: [one-page write-up](WRITEUP.md) Â· [demo walkthrough](DEMO.md)

## How it works

```
intake â†’ clarify â†’ plan â†’ approve plan â†’ fetch â†’ analyze â†’ brief
```

Two steps pause for a human:

- **clarify** â€” if the request is too vague (e.g. `Engineer, Texas`), the agent asks 1â€“3
  questions. The answers feed the search plan, so they change what is searched rather than
  just being logged.
- **approve plan** â€” the proposed queries, location, window and target are shown before any
  API quota is spent. They can be edited or approved as-is; a rejection or invalid edit
  re-prompts instead of fetching with an unapproved plan.

Fetching keeps an audit trail and drops off-target titles before analysis. Everything after
fetching is deterministic: relevance filtering, salary annualisation, medians, pay-disclosure
share, recency, employer counts, deduplication, skill counting, insight confidence and the
hiring outlook all run in code. The model is used where judgement helps (clarity, planning,
skill extraction, narrative), and the jobs API is a real tool bound with `bind_tools`. Each
finding carries the posting IDs behind it, validated against a compact evidence register.

Confidence is computed from verified support: **low** below 3 postings or when a market-wide
claim cites only one employer, **medium** for 3â€“9 postings across at least two employers, and
**high** for 10 or more across at least two employers. The outlook is also rule-based: a thin
market (fewer than 5 postings) or a stale one (under 30% recent) is *Favourable*; one employer
holding at least half the postings is *Hard to fill*; otherwise it is *Competitive*.

## Setup

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # then fill in your keys
```

## Run

```powershell
# CLI â€” clear request runs straight through
python -m talent_scout.demo "Data Analyst, Bangalore"

# CLI â€” ambiguous request pauses for clarification and plan approval
python -m talent_scout.demo "Engineer, Texas"

# Web UI (recommended)
python -m talent_scout.web
# then open http://127.0.0.1:8000

# Legacy Streamlit UI (same graph)
streamlit run app.py
```

## Sample artefacts

Two completed runs live in [`samples/`](samples/), each as a machine-readable JSON record
and a recruiter-facing Markdown brief. The JSON includes a compact evidence register and a
fetch audit (raw, valid, rejected, duplicate, unique and off-target counts), so every cited
posting ID can be checked against the appendix.

| Run | Request | Result |
| --- | --- | --- |
| Clear | `Data Analyst, Bangalore` | No clarification needed. Plan approved; 19 relevant postings kept after off-target filtering. |
| Ambiguous | `Engineer, Texas` | 2 questions asked; "Software engineer" and "Austin" answered. Plan became a Software Engineer search in Austin, Texas; 25 relevant postings kept. |

Both were executed live against Adzuna and Gemini on 2026-12-14. Provenance and commands are
in [`samples/README.md`](samples/README.md).

Regenerate with:

```powershell
python -m scripts.generate_samples `
    --name clear_data_analyst_bangalore `
    --request "Data Analyst, Bangalore"

python -m scripts.generate_samples `
    --name ambiguous_engineer_texas `
    --request "Engineer, Texas" `
    --answers "Software engineer;Austin"
```

Each run spends Adzuna quota; existing files are protected unless `--force` is passed.

## Tests

```powershell
python -m pytest -q
```

159 offline tests. No test needs a network call, an API key or an LLM: the model and the
Adzuna client are faked at the boundaries.

## Configuration

| Variable | Purpose |
| --- | --- |
| `LLM_PROVIDER` | Primary provider: `gemini` (default) or `groq` |
| `GOOGLE_API_KEY` | Google Gemini API key (free tier) |
| `GEMINI_MODEL` | Optional Gemini model override (default `gemini-3.5-flash-lite`) |
| `GROQ_API_KEY` | Groq API key (second provider / automatic fallback) |
| `GROQ_MODEL` | Optional Groq model override (default `openai/gpt-oss-120b`) |
| `ADZUNA_APP_ID` | Adzuna application id |
| `ADZUNA_APP_KEY` | Adzuna application key |
| `ADZUNA_COUNTRY` | Default country code when the location is not recognised |

## Repository layout

```
app.py                  # Streamlit UI
talent_scout/
â”œâ”€â”€ graph.py            # StateGraph wiring and checkpointer
â”œâ”€â”€ state.py            # AgentState threaded through every node
â”œâ”€â”€ nodes.py            # node functions and the two routers
â”œâ”€â”€ models.py           # Pydantic domain models
â”œâ”€â”€ settings.py         # env/.env config
â”œâ”€â”€ llm.py              # provider factory and fallback
â”œâ”€â”€ intake.py           # clarity assessment
â”œâ”€â”€ planning.py         # search plan from request + answers
â”œâ”€â”€ analysis.py         # demand and compensation helpers
â”œâ”€â”€ skills.py           # skill extraction and variant merging
â”œâ”€â”€ brief.py            # brief generation
â”œâ”€â”€ search_agent.py     # model-driven tool calling
â”œâ”€â”€ report.py           # Markdown renderer
â”œâ”€â”€ ui.py               # helpers shared by the web UI
â”œâ”€â”€ demo.py             # interactive CLI runner
â””â”€â”€ tools/jobs_api.py   # Adzuna client exposed as a @tool

scripts/generate_samples.py   # live run â†’ JSON + Markdown
samples/                      # two completed runs
tests/                        # 159 offline tests
```

## Limitations

- **Truncated descriptions.** Adzuna returns a snippet of each advert, so skill counts show
  which skills are emphasised, not their true prevalence.
- **Salary coverage is uneven.** Salaries are annualised with full-time conventions. Only
  advertised salaries in one known currency feed the medians; predicted salaries and
  unknown-currency figures are excluded and reported separately. The clear sample had 2
  usable salaries out of 19 relevant postings, so its pay figures are directional.
- **Relevance filtering is deterministic, not perfect.** Off-target titles are removed by a
  title/description rule, which improves the Texas case a lot but can still miss or drop
  borderline roles (for example ambiguous "Application Engineer" titles).
- **Country selection is heuristic.** Common cities, states and countries are recognised;
  anything else falls back to `ADZUNA_COUNTRY`.
- **In-memory checkpoints.** Paused runs live in process memory and are lost on restart. The
  web UI is local and unauthenticated.
