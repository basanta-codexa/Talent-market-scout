# Talent Market Scout â€” Write-up

## Architecture

The agent is an explicit LangGraph `StateGraph` with seven nodes:

```
START â†’ intake â”€â”¬â”€ clarify â”€â”
                â””â”€ plan â”€â”€â”€â”€â”´â†’ approve_plan â†’ fetch â”€â”¬â”€ fetch (broaden, max 2)
                                                      â””â”€ analyze â†’ brief â†’ END
```

`AgentState` is a `TypedDict` of Pydantic models: `request`, `clarifications`,
`search_plan`, `plan_approved`, `postings`, `sightings`, `fetch_attempts`, `fetch_stats`,
`analysis`, `evidence`, `brief`, `run_notes`, `errors`, `status`. One object is threaded
through every node, and each node returns only the keys it changes. Pydantic validates values
before they enter the checkpoint, so a malformed posting or brief fails at the boundary
instead of spreading.

Routing is computed from the data, not stored flags. `route_after_intake` asks whether
there are unanswered questions; `route_after_fetch` compares the posting count with the
target and the retry count with the hard cap of two. This keeps decisions reviewable in
`graph.py`/`nodes.py` and impossible to desynchronise from state.

The split between model and code is deliberate. The LLM handles judgement: clarity,
search planning, skill extraction and brief narrative. Deterministic code handles
correctness: salary annualisation, quartiles, pay-disclosure share, recency, employer
counts, deduplication, "count a skill once per posting", and the run notes. Every aggregate
keeps the posting IDs behind it, and a compact evidence register (ID, title, employer,
location, date, source, link) is built from the deduplicated postings. The brief may cite only
IDs from that register; invented IDs are dropped and replaced with real postings.

Confidence is not a model output. Each insight's citations are validated, topped up with
statement-relevant postings from the register, and scored in code: fewer than 3 postings, or
a market-wide claim supported by a single employer, is **low**; 3â€“9 across at least two
employers is **medium**; and 10 or more across at least two employers is **high**. A claim
that is explicitly about one employer is scored on that employer's postings instead. The
hiring outlook is derived the same way: fewer than 5 postings or under 30% recent is
**Favourable**, one employer holding at least half the postings is **Hard to fill**, and an
active market with several employers is **Competitive**. The model cannot set either label.
The jobs API is also a real `@tool` bound with `bind_tools`; the model chooses the first
attempt's tool calls (capped at two). Retries and fallbacks are deterministic so a bad plan
cannot exhaust the limited Adzuna quota.

## Human-in-the-loop

`intake` asks the model whether the request is specific enough and, if not, for 1â€“3
targeted questions. `clarify` calls `interrupt({...})`, which suspends the graph. A
`MemorySaver` checkpointer pins the paused run to its `thread_id`; the demo resumes it with
`Command(resume=answers)`, and the same node continues from where it stopped. Answers are
written back in order; blanks become `(no answer provided)` instead of `None`, so vague
answers cannot break later steps. `plan` consumes the answered questions: "Engineer,
Texas" plus "Software engineer / Austin" becomes a *Software Engineer* search in *Austin,
TX*. If the request is clear, the conditional edge skips the pause entirely.

A second `interrupt()` then presents the plan for approval before any quota is spent. The
resume value is either `{"approved": true}` or `{"search_plan": {...}}`; the latter is
validated as a `SearchPlan` and replaces the proposal. A rejection without a replacement, or
an edit that fails validation, re-prompts with the reason in the payload and keeps the run
paused. Fetching therefore cannot start until an explicit approval or a valid replacement
arrives; the reason is also recorded in `errors`. The approval is recorded in the run notes.

The same two interrupts drive both the CLI and the Streamlit UI (`app.py`); the UI is a thin
presentation layer that renders the questions and the plan as forms and resumes the same
checkpoint thread.

## Failure modes

- **Skills are undercounted.** Adzuna's search endpoint returns truncated descriptions, so
  many postings expose no usable skill text. Counts show emphasis, not true prevalence. The
  brief lowers confidence when evidence is thin.
- **Compensation is directional.** Only 2 of 19 relevant postings in the clear sample
  disclosed a usable advertised salary, so the median rests on a very small sample.
  Annualisation assumes full-time conventions (2,080 hours, 260 days), ignores
  bonuses/equity and does not convert currencies. Predicted salaries and unknown- or
  mismatched-currency figures are excluded from the medians and reported separately rather
  than mixed.
- **Relevance filtering is deterministic, not perfect.** A title-based rule removes obvious
  off-target postings (the Texas run dropped 37 of 62 unique rows), but ambiguous titles can
  still slip through or be dropped. The fetch audit records the removed count and sample
  titles.
- **Country selection is heuristic.** `search_jobs` infers the Adzuna endpoint from
  location text. Common cities, states and countries work; unknown or ambiguous places
  fall back to `ADZUNA_COUNTRY` and can hit the wrong market.
- **Deduplication is by Adzuna ID only.** The same role cross-posted by several agencies
  keeps separate IDs, which can inflate volume and employer counts.
- **Model variance and resilience limits.** Question and prose wording change between
  runs; confidence and outlook are deterministic heuristics, so their thresholds are
  judgement calls even though the labels themselves are reproducible. LLM failures fall
  back to a second provider or a factual brief, but there is no exponential backoff/queue
  for sustained 429s, and tool-calling has no fallback provider. `MemorySaver` is
  in-process, so paused runs are lost on restart.

## What's next

First, deploy the existing Streamlit UI with authentication and a durable checkpointer;
then `Send`-based parallel skill batches and a LangGraph `Store` for preferences such as
currency. For evidence quality I would fetch fuller job descriptions, detect salary periods
from ad text, add FX conversion, fuzzy cross-publisher deduplication, and relevance filtering
so broad titles such as "Engineer" do not pull in unrelated adverts. Finally, a golden-set
evaluation harness with schema and coverage assertions would make prompt changes safe.

The repository has 159 offline tests and two live sample runs in `samples/`.
