# Sample runs

Two complete end-to-end runs, generated on **2026-12-13** against the live Adzuna API and
Gemini (`gemini-3.5-flash-lite`), with Groq available as the fallback provider.

Each run has two files:

- `<name>.json` — the structured record: request, clarifications, search plan, analysis,
  brief, run notes, errors, fetch attempts.
- `<name>.md` — the same result rendered for a recruiter.

Raw postings are intentionally not stored; the JSON keeps the computed evidence
(postings analysed, salaries, skills, employers) rather than republishing job adverts.

## 1. Clear request — `Data Analyst, Bangalore`

Command:

```powershell
python -m scripts.generate_samples `
    --name clear_data_analyst_bangalore `
    --request "Data Analyst, Bangalore"
```

What happened:

- Intake judged the request specific enough, so **no clarification pause**.
- Plan: one variant (`Data Analyst`) in `Bangalore`, 30-day window, target 50.
- One fetch attempt; 50 postings; no errors.
- 2 skill batches. Only 4 of 50 postings disclosed a usable salary.
- Top employers: Natwest Group, Infosys Limited, Novo Nordisk, BlackRock, Kadel Labs.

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
- Plan: `Software Engineer`, `Software Developer`, `Engineer` in `Austin, Texas`, USD.
  This is the proof that the answers change the search rather than just being logged.
- One fetch attempt; 50 postings; no errors. Country inference sent the query to the US
  Adzuna endpoint, so salaries are in USD.
- Top employers: Oracle (11), Amazon (5), Google (3), Deloitte (3), IBM (2).

The brief in this folder was regenerated from the saved analysis after fixing the brief to
describe the **planned** role and location (`Software Engineer` in `Austin, Texas`) rather
than the raw request. No extra Adzuna call was made.

## Reproducing

```powershell
python -m scripts.generate_samples --help
```

Existing files are protected unless `--force` is passed, because each run spends Adzuna
quota. Expect the LLM to word questions and prose slightly differently on each run; the
schema, the deterministic analysis and the controls stay the same.
