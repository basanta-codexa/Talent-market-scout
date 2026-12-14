# Sample runs

Two complete end-to-end runs, generated on **2026-12-14** against the live Adzuna API and
Gemini (`gemini-3.5-flash-lite`), with Groq available as the fallback provider.

Each run has two files:

- `<name>.json` — the structured record: request, clarifications, search plan, plan
  approval, analysis, brief, compact evidence register, fetch audit, run notes, errors and
  fetch attempts.
- `<name>.md` — the same result rendered for a recruiter.

## Evidence and traceability

The JSON keeps a **compact evidence register** (`evidence`) with one record per analysed
posting: posting ID, title, employer, location, publication date, source, public link and any
advertised salary. Full advertisement text is deliberately not copied.

Posting IDs flow through the analysis and the brief:

- demand counts, recent-posting counts, employers, skills and salary observations each carry
  the posting IDs behind them;
- every insight has `evidence_ids`, and the outlook has `outlook_evidence_ids`;
- IDs invented by the model are discarded and replaced with real postings from the register,
  so every citation resolves to a record in the appendix.

Confidence and the hiring outlook are computed from the verified evidence, not chosen by the
model. Confidence uses the cited postings and their employer breadth (`low` below 3 postings
or one employer, `medium` for 3–9 across at least two employers, `high` for 10+ across at
least two); a claim that is explicitly about one employer is scored on that employer's
postings. The outlook is `Favourable` for a thin or stale market, `Hard to fill` when one
employer holds at least half the postings, and `Competitive` otherwise.

The `fetch_stats` block preserves the audit trail: `raw_results`, `valid_postings`,
`rejected_postings`, `duplicates_removed` and `unique_postings`. In both runs below, the API
returned 50 valid, unique rows, so the unique count equals the raw count.

Both runs pause once to approve the plan before fetching. The generation script accepts the
proposed plan automatically, and the approval is recorded in `plan_approved` and in the
run-notes assumption *"The search plan was reviewed and approved before fetching."*

## 1. Clear request — `Data Analyst, Bangalore`

Command:

```powershell
python -m scripts.generate_samples `
    --name clear_data_analyst_bangalore `
    --request "Data Analyst, Bangalore"
```

What happened:

- Intake judged the request specific enough, so there was **no clarification pause**.
- Plan: `Data Analyst` / `Junior Data Analyst` / `Data Analytics Professional` in
  `Bangalore`, 30-day window, target 50, INR. Approved before fetching.
- The fetch returned 70 valid rows (1 duplicate, 69 unique). Title relevance filtering
  removed 50 off-target rows (for example delivery/AI-tooling roles), leaving **19
  relevant postings** for analysis.
- 2 postings out of 19 disclosed usable advertised pay (11%), so the INR 1,412,500 median
  is directional.
- Top employers: Cisco (2), BlackRock (2), The Cigna Group (2).
- Top skills: SQL (3), Python (2), PySpark (2).
- Confidence is **medium** for the supported employer/SQL claims and **low** for the thin
  2-posting skill claims; the outlook is **Competitive** (19 postings, 16 employers, 89%
  recent).

## 2. Ambiguous request — `Engineer, Texas`

Command:

```powershell
python -m scripts.generate_samples `
    --name ambiguous_engineer_texas `
    --request "Engineer, Texas" `
    --answers "Software engineer;Austin"
```

What happened:

- Intake paused and asked **two** questions: engineering discipline and city/area in Texas.
  Answers ("Software engineer", "Austin") changed the search.
- The plan used `Software Engineer` / `Backend Software Engineer` / `Full Stack Software
  Engineer` in `Austin, Texas` (USD, 30 days, target 50) and was approved before fetching.
- The fetch returned 106 valid rows (44 duplicates, 62 unique). Title relevance filtering
  removed 37 off-target rows (for example lab-tech, SDET/support and unrelated engineer
  titles), leaving **25 relevant software-engineer postings**.
- 6 postings disclosed usable advertised pay (24%); 16 carried Adzuna-predicted pay and are
  excluded from the salary statistics.
- Top employers: Oracle (5), Deloitte (2), Charles Schwab (2).
- Top skills: Java (5), Oracle Cloud Infrastructure (3), SQL (2).
- Oracle's 5 postings and the skill claims are **medium** confidence; the outlook is
  **Competitive** (25 postings, 19 employers, all recent).

## Reproducing

```powershell
python -m scripts.generate_samples --help
```

Existing files are protected unless `--force` is passed, because each run spends Adzuna
quota. Expect the LLM to word questions and prose slightly differently on each run; the
schema, the deterministic analysis, the ID validation and the controls stay the same.
