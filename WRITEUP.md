# Talent Market Scout - Write-up

## Architecture

The agent is a LangGraph `StateGraph` with seven nodes:

```text
START -> intake -> clarify? -> plan -> approve_plan -> fetch -> analyze -> brief -> END
                         \-> plan
```

`AgentState` is a typed state object (a `TypedDict`) that carries Pydantic models such as
`request`, `clarifications`, `search_plan`, `postings`, `fetch_stats`, `analysis`,
`evidence`, and `brief`. Each node returns only the fields it changes.

Routing is based on state, not stored booleans:
- `route_after_intake` checks whether there are unanswered clarification questions.
- `route_after_fetch` checks whether enough relevant postings were collected and whether the
  fetch can be broadened.

The model/code split is intentional. The LLM handles judgment: request clarity, search plan
drafting, skill extraction, and brief wording. Deterministic code handles the parts that need
to be stable: relevance filtering, salary annualization, quartiles, disclosure share,
recency, employer counts, deduplication, skill counting, evidence IDs, confidence, and hiring
outlook.

The Adzuna search is exposed as a real tool (`bind_tools`), and the model chooses the first
attempt's tool calls. Retries/fallbacks are constrained so a bad plan does not burn quota.

## Evidence and confidence

After fetch, postings are normalized and deduplicated. A compact evidence register is built
from the kept postings (ID, title, employer, location, date, source, link, salary fields).
Analysis and brief outputs carry posting IDs. Before rendering, brief evidence IDs are
validated against the register; unknown IDs are dropped and replaced with real IDs.

Confidence is calculated in code from verified support:
- **Low**: fewer than 3 supporting postings, or a broad claim supported by only one employer.
- **Medium**: 3-9 supporting postings across at least two employers.
- **High**: 10+ supporting postings across at least two employers.

Employer-specific claims are scored on that employer's postings.

Hiring outlook is also calculated in code:
- **Favourable** when the market is thin (<5 postings) or stale (<30% recent).
- **Hard to fill** when one employer holds at least half of the postings.
- **Competitive** otherwise.

The model does not assign confidence or outlook labels.

## Human-in-the-loop

There are two interrupts:

1. **Clarification** (`clarify`): when intake finds missing detail, the graph pauses with
   questions. The run resumes with `Command(resume=answers)` on the same thread. Answers are
   written back into the request/plan inputs.
2. **Plan approval** (`approve_plan`): before fetching, the graph pauses with the proposed
   search plan. The user can approve, edit+approve, or reject. Rejection or invalid edits
   re-prompt; no fetch happens until a valid approved plan is provided.

The CLI and the web UI both use the same graph and the same interrupt/resume mechanism.

## Failure modes

- **Truncated descriptions**: Adzuna search results often contain snippets, so skill extraction can miss terms that appear only in the full ad.
- **Sparse salary data**: many postings do not disclose pay. The brief reports disclosed salary coverage and excludes predicted/unknown-currency values from stats.
- **Heuristic relevance filtering**: off-target title filtering improves noisy queries, but borderline roles can still be misclassified.
- **Location/country heuristics**: common locations are mapped to Adzuna country endpoints; unusual locations may fall back to the default country.
- **Duplicate postings across sources/agencies**: dedupe is by Adzuna posting ID, so cross-posted roles can remain.
- **Model variability**: wording can change between runs. LLM failures fall back where supported, but there is no full retry queue/backoff system.
- **In-memory state**: checkpointer/run history is process-local and lost on restart.

## What's next

- Durable checkpoint/run storage and authenticated deployment.
- Better description enrichment (full text where available) for skill extraction.
- Stronger relevance classification and cross-source deduplication.
- Salary normalization by currency/period with clearer source labels.
- A small golden-set evaluation for schema, evidence IDs, and regression checks.
