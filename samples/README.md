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
- Top skills: ETL (7), SQL (6), AI (5), Python (5), PySpark (4).

## 2. Ambiguous request — `Engineer, Texas`

Command:

```powershell
python -m scripts.generate_samples `
    --name ambiguous_engineer_texas `
    --request "Engineer, Texas" `
    --answers "Software engineer;Austin"
```

What happened:

- Intake paused and asked **two** questions: engineering discipline and city/region.
- The answers changed the search: the plan uses `Software Engineer`, `Software Developer`
  and `Engineer` in `Austin, Texas`, 30 days, target 50, USD.
- The plan paused for approval before any fetch, then one fetch attempt returned 50
  postings with no errors: raw 50, valid 50, rejected 0, duplicates 0, unique 50.
  Country inference sent the query to the US Adzuna endpoint.
- 2 skill batches. 15 postings disclosed usable advertised pay (30%); 35 carried
  Adzuna-predicted pay and are excluded from the salary statistics.
- Top employers: Oracle (7), Amazon (6), Deloitte (3), Accenture (3), NVIDIA (3).

## Reproducing

```powershell
python -m scripts.generate_samples --help
```

Existing files are protected unless `--force` is passed, because each run spends Adzuna
quota. Expect the LLM to word questions and prose slightly differently on each run; the
schema, the deterministic analysis, the ID validation and the controls stay the same.
