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
- Plan: `Data Analyst` in `Bangalore`, 30-day window, target 50, INR. Approved before
  fetching.
- One fetch attempt returned 50 postings with no errors: raw 50, valid 50, rejected 0,
  duplicates 0, unique 50.
- 2 skill batches. Only 2 of 50 postings disclosed a usable advertised salary (4%), so the
  INR 1,575,000 median is directional.
- Top employers: Infosys Limited (3), Natwest Group (3), Cisco (2), BlackRock (2),
  Kadel Labs (2).
- Top skills: ETL (7), SQL (6), Python (5), PySpark (4), Power BI (3).
- All four insights are **medium** confidence (5–7 cited postings each); the outlook is
  **Competitive** (50 postings, 43 employers, all recent).

## 2. Ambiguous request — `Engineer, Texas`

Command:

```powershell
python -m scripts.generate_samples `
    --name ambiguous_engineer_texas `
    --request "Engineer, Texas" `
    --answers "Software engineer;Austin"
```

What happened:

- Intake paused and asked **three** questions: engineering discipline, city/region and
  seniority. The first two were answered; the seniority answer was left blank and recorded
  as `(no answer provided)`.
- The answers changed the search: the plan uses `Austin Software Engineer`, `Software
  Engineer` and `Software Developer` in `Austin, Texas`, 30 days, target 50, USD.
- The plan paused for approval before any fetch, then one fetch attempt returned 50
  postings with no errors: raw 50, valid 50, rejected 0, duplicates 0, unique 50.
  Country inference sent the query to the US Adzuna endpoint.
- 2 skill batches. 15 postings disclosed usable advertised pay (30%); 35 carried
  Adzuna-predicted pay and are excluded from the salary statistics.
- Top employers: Oracle (7), Amazon (6), Deloitte (3), Accenture (3), NVIDIA (3).
- Oracle's 7 postings and Amazon's 6 are **medium** confidence: both claims are about a
  single employer, so they are scored on that employer's verified postings. The outlook is
  **Competitive** (50 postings, 29 employers, all recent).

## Reproducing

```powershell
python -m scripts.generate_samples --help
```

Existing files are protected unless `--force` is passed, because each run spends Adzuna
quota. Expect the LLM to word questions and prose slightly differently on each run; the
schema, the deterministic analysis, the ID validation and the controls stay the same.
