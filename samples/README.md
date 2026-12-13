# Sample runs

Two complete end-to-end runs, generated on **2026-12-13** against the live Adzuna API and
Gemini (`gemini-3.5-flash-lite`), with Groq available as the fallback provider.

Each run has two files:

- `<name>.json` — the structured record: request, clarifications, search plan, plan
  approval, analysis, brief, run notes, errors, fetch attempts.
- `<name>.md` — the same result rendered for a recruiter.

Raw postings are intentionally not stored; the JSON keeps the computed evidence
(postings analysed, salaries, skills, employers) rather than republishing job adverts.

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
- Plan: three variants (`Data Analyst`, `Junior Data Analyst`, `Data Analytics
  Professional`) in `Bangalore`, 30-day window, target 50. Approved before fetching.
- One fetch attempt; 50 postings; no errors.
- 2 skill batches. Only 4 of 50 postings disclosed a usable salary.
- Top employers: Natwest Group, Infosys Limited, Novo Nordisk, BlackRock, Kadel Labs.
- Top skills: SQL, Python and ETL (5 postings each), then PySpark and Power BI.

## 2. Ambiguous request — `Engineer, Texas`

Command:

```powershell
python -m scripts.generate_samples `
    --name ambiguous_engineer_texas `
    --request "Engineer, Texas" `
    --answers "Software engineer;Austin"
```

What happened:

- Intake paused and asked **three** questions: discipline, city, seniority.
- Two answers were supplied; seniority was left blank and recorded as
  `(no answer provided)` — the run continued instead of failing.
- Plan: `Software Engineer`, `Software Developer`, `Engineer` in `Austin, TX`, USD.
  This is the proof that the answers change the search rather than just being logged.
- The plan paused for approval before any fetch, then one fetch attempt returned 50
  postings with no errors. Country inference sent the query to the US Adzuna endpoint, so
  salaries are in USD.
- Top employers: Oracle (11), Amazon (5), Google (3), Deloitte (3), IBM (2).

## Reproducing

```powershell
python -m scripts.generate_samples --help
```

Existing files are protected unless `--force` is passed, because each run spends Adzuna
quota. Expect the LLM to word questions and prose slightly differently on each run; the
schema, the deterministic analysis and the controls stay the same.
