# Sample runs

Two saved end-to-end runs, generated on **2026-12-14** against the live Adzuna API and
Gemini (`gemini-3.5-flash-lite`), with Groq configured as fallback.

Each run has two files:

- `<name>.json` - structured record (request, clarifications, plan, approval, analysis,
  brief, evidence register, fetch audit, run notes, errors, fetch attempts).
- `<name>.md` - the same result rendered as a recruiter-facing brief.

## Evidence and traceability

The JSON includes a compact evidence register (`evidence`) with one record per analyzed
posting: posting ID, title, employer, location, publication date, source, public link, and
salary fields. Full ad text is not copied.

Posting IDs are carried through analysis and brief outputs:
- demand, employers, skills, and salary observations include posting IDs
- each insight includes `evidence_ids`
- the outlook includes `outlook_evidence_ids`

IDs returned by the model are validated against the evidence register. Unknown IDs are
dropped and replaced with real IDs.

Confidence and hiring outlook are computed in code (not chosen by the model). Confidence is
based on verified supporting postings and employer breadth. Outlook is based on market size,
recency, and employer concentration.

The `fetch_stats` block keeps the audit trail: `raw_results`, `valid_postings`,
`rejected_postings`, `duplicates_removed`, `unique_postings`, and relevance counts.

Both runs paused for plan approval before fetching. The generation script approved the
proposed plan automatically and recorded that approval in the run notes.

## 1. Clear request - `Data Analyst, Bangalore`

Command:

```powershell
python -m scripts.generate_samples `
    --name clear_data_analyst_bangalore `
    --request "Data Analyst, Bangalore"
```

What happened:

- Intake judged the request specific enough, so there was no clarification pause.
- Plan: `Data Analyst` / `Junior Data Analyst` / `Data Analytics Professional` in
  `Bangalore`, 30-day window, target 50, INR. Approved before fetching.
- Fetch returned 70 valid rows (1 duplicate, 69 unique). Relevance filtering removed 50
  off-target rows, leaving **19 relevant postings** for analysis.
- 2 of 19 postings disclosed usable advertised pay (11%), so the INR 1,412,500 median is
  directional.
- Top employers: Cisco (2), BlackRock (2), The Cigna Group (2).
- Top skills: SQL (3), Python (2), PySpark (2).
- Confidence was mixed (medium for supported claims, low for thin skill claims); outlook was
  **Competitive**.

## 2. Ambiguous request - `Engineer, Texas`

Command:

```powershell
python -m scripts.generate_samples `
    --name ambiguous_engineer_texas `
    --request "Engineer, Texas" `
    --answers "Software engineer;Austin"
```

What happened:

- Intake paused and asked two questions (engineering discipline and Texas city/area).
  Answers (`Software engineer`, `Austin`) changed the search plan.
- Plan used `Software Engineer` / `Backend Software Engineer` / `Full Stack Software Engineer`
  in `Austin, Texas` (USD, 30 days, target 50) and was approved before fetching.
- Fetch returned 106 valid rows (44 duplicates, 62 unique). Relevance filtering removed 37
  off-target rows, leaving **25 relevant software-engineer postings**.
- 6 postings disclosed usable advertised pay (24%); 16 predicted salaries were excluded from
  salary stats.
- Top employers: Oracle (5), Deloitte (2), Charles Schwab (2).
- Top skills: Java (5), Oracle Cloud Infrastructure (3), SQL (2).
- Outlook was **Competitive**.

## Reproducing

```powershell
python -m scripts.generate_samples --help
```

Existing files are protected unless `--force` is passed. LLM wording can vary between runs;
the schema, deterministic analysis, evidence validation, and control flow should remain the
same.
