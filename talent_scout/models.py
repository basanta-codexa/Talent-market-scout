"""Typed domain models carried inside the graph state.

The graph state itself (see ``state.py``) is a ``TypedDict``. The richer nested
values it carries are Pydantic models, which gives us three things:

* validation — malformed data fails loudly instead of silently spreading;
* checkpointer safety — they serialise cleanly for ``MemorySaver``;
* structured-output schemas — the LLM brief is produced through these models,
  never by parsing free text.
"""

from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class WorkMode(str, Enum):
    onsite = "onsite"
    remote = "remote"
    hybrid = "hybrid"
    unspecified = "unspecified"


class SalaryPeriod(str, Enum):
    year = "year"
    month = "month"
    day = "day"
    hour = "hour"
    unknown = "unknown"


class Confidence(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class HiringOutlook(str, Enum):
    favourable = "Favourable"
    competitive = "Competitive"
    hard_to_fill = "Hard to fill"


# --------------------------------------------------------------------------- #
# Intake (Step 1) and human-in-the-loop (Step 2)
# --------------------------------------------------------------------------- #


class HiringRequest(BaseModel):
    """What the user asked for, captured at intake."""

    role: str = Field(..., min_length=1)
    location: str = Field(..., min_length=1)
    seniority: str | None = None
    work_mode: WorkMode = WorkMode.unspecified
    currency: str | None = Field(None, description="ISO 4217 code, e.g. INR, USD")
    extra_details: str | None = None


class Clarification(BaseModel):
    """One question asked at the HITL pause, paired with the user's answer."""

    question: str
    answer: str | None = None


# --------------------------------------------------------------------------- #
# Planning and fetching (Step 3)
# --------------------------------------------------------------------------- #


class SearchPlan(BaseModel):
    """The concrete query the agent will run against the jobs API."""

    title_variants: list[str]
    location: str
    days_back: int = Field(30, ge=1, le=365)
    target_postings: int = Field(100, ge=1)
    currency: str | None = None


class Posting(BaseModel):
    """A single normalised job posting returned by the jobs API."""

    id: str
    title: str
    company: str | None = None
    location: str | None = None
    description: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriod = SalaryPeriod.unknown
    salary_is_predicted: bool | None = Field(
        None,
        description=(
            "True when the source estimated the salary instead of the employer "
            "advertising it. None means the source did not say."
        ),
    )
    created: date | None = None
    url: str | None = None
    source: str = "adzuna"


class FetchStats(BaseModel):
    """Provenance counts from fetching: what arrived and what survived cleaning."""

    raw_results: int = Field(0, ge=0, description="Rows returned before validation.")
    valid_postings: int = Field(0, ge=0, description="Rows that parsed as a Posting.")
    rejected_postings: int = Field(0, ge=0, description="Rows that failed validation.")
    duplicates_removed: int = Field(0, ge=0, description="Valid rows dropped as duplicates.")
    unique_postings: int = Field(0, ge=0, description="Deduplicated posting count.")
    irrelevant_postings: int = Field(
        0, ge=0, description="Unique postings dropped as off-target."
    )
    relevant_postings: int = Field(
        0, ge=0, description="Unique postings that passed relevance filtering."
    )
    off_target_titles: list[str] = Field(
        default_factory=list,
        description="A few removed titles, kept for the fetch audit.",
    )


class PostingEvidence(BaseModel):
    """Compact, linkable evidence for one posting; never the full advertisement."""

    posting_id: str
    title: str
    employer: str | None = None
    location: str | None = None
    published_date: date | None = None
    source: str = "adzuna"
    url: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriod = SalaryPeriod.unknown
    salary_is_predicted: bool | None = None


# --------------------------------------------------------------------------- #
# Analysis (Step 4)
# --------------------------------------------------------------------------- #


class EmployerCount(BaseModel):
    employer: str
    count: int = Field(..., ge=0)
    posting_ids: list[str] = Field(default_factory=list)


class DemandAnalysis(BaseModel):
    total_postings: int = Field(..., ge=0)
    recent_postings: int = Field(0, ge=0)
    distinct_employers: int = Field(
        0, ge=0, description="Postings with a named employer, counted once each."
    )
    top_employers: list[EmployerCount] = Field(default_factory=list)
    posting_ids: list[str] = Field(default_factory=list)
    recent_posting_ids: list[str] = Field(default_factory=list)


class SalaryObservation(BaseModel):
    """One advertised salary observation behind the pay statistics."""

    posting_id: str
    annual_salary: float
    currency: str
    period: SalaryPeriod


class CompensationAnalysis(BaseModel):
    currency: str | None = None
    period: SalaryPeriod = SalaryPeriod.unknown
    median: float | None = None
    p25: float | None = None
    p75: float | None = None
    disclosed_share: float = Field(0.0, ge=0.0, le=1.0)
    sample_size: int = Field(0, ge=0)
    predicted_share: float = Field(0.0, ge=0.0, le=1.0)
    predicted_sample_size: int = Field(0, ge=0)
    posting_ids: list[str] = Field(default_factory=list)
    salary_observations: list[SalaryObservation] = Field(default_factory=list)


class SkillCount(BaseModel):
    skill: str
    count: int = Field(..., ge=0)
    posting_ids: list[str] = Field(default_factory=list)


class MarketAnalysis(BaseModel):
    demand: DemandAnalysis
    compensation: CompensationAnalysis
    skills: list[SkillCount] = Field(default_factory=list)
    postings_analyzed: int = Field(0, ge=0)
    batch_count: int = Field(1, ge=1)


# --------------------------------------------------------------------------- #
# Brief (Step 5)
# --------------------------------------------------------------------------- #


class Insight(BaseModel):
    statement: str
    confidence: Confidence
    supporting_postings: int = Field(..., ge=0)
    evidence_ids: list[str] = Field(default_factory=list)


class Recommendation(BaseModel):
    suggested_title: str
    salary_band: str
    top_skills: list[str] = Field(default_factory=list)


class RunNotes(BaseModel):
    questions_asked: list[str] = Field(default_factory=list)
    answers_given: list[str] = Field(default_factory=list)
    postings_analyzed: int = Field(0, ge=0)
    assumptions: list[str] = Field(default_factory=list)


class MarketBrief(BaseModel):
    summary: str
    insights: list[Insight]
    recommendations: Recommendation
    hiring_outlook: HiringOutlook
    outlook_reason: str
    outlook_evidence_ids: list[str] = Field(default_factory=list)
    run_notes: RunNotes
