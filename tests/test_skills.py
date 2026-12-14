"""Tests for batched skills extraction (fake LLM, no network)."""

from __future__ import annotations

from talent_scout.models import Posting
from talent_scout.skills import (
    SkillExtractionBatch,
    SkillExtractionItem,
    extract_skills,
    normalize_skill,
)


class _FakeStructured:
    def __init__(self, batches):
        self._batches = list(batches)
        self.calls = 0

    def invoke(self, _input):
        result = self._batches[self.calls]
        self.calls += 1
        return result


class _FakeLLM:
    def __init__(self, batches):
        self._structured = _FakeStructured(batches)

    def with_structured_output(self, _schema):
        return self._structured


def _posting(i: int, **overrides) -> Posting:
    base = {"id": str(i), "title": "Data Analyst"}
    base.update(overrides)
    return Posting(**base)


def test_normalize_skill_merges_variants():
    assert normalize_skill("Postgres") == "PostgreSQL"
    assert normalize_skill("postgresql") == "PostgreSQL"
    assert normalize_skill("  Python ") == "Python"
    assert normalize_skill("Something New") == "Something New"


def test_extract_skills_counts_once_per_posting_and_merges_variants():
    postings = [_posting(1), _posting(2)]
    batch = SkillExtractionBatch(
        items=[
            SkillExtractionItem(posting_index=0, skills=["Postgres", "SQL", "SQL"]),
            SkillExtractionItem(posting_index=1, skills=["PostgreSQL", "Python"]),
        ]
    )

    skills, batch_count = extract_skills(
        postings, llm=_FakeLLM([batch]), batch_size=10
    )
    counts = {skill.skill: skill.count for skill in skills}
    ids = {skill.skill: skill.posting_ids for skill in skills}

    assert counts["PostgreSQL"] == 2  # Postgres + PostgreSQL, once per posting
    assert counts["SQL"] == 1  # duplicate within a posting counted once
    assert counts["Python"] == 1
    assert ids["PostgreSQL"] == ["1", "2"]
    assert ids["SQL"] == ["1"]
    assert batch_count == 1


def test_extract_skills_batches_and_ignores_duplicate_indices():
    postings = [_posting(i) for i in range(5)]
    batches = [
        SkillExtractionBatch(
            items=[
                SkillExtractionItem(posting_index=0, skills=["SQL"]),
                SkillExtractionItem(posting_index=0, skills=["Python"]),
            ]
        ),
        SkillExtractionBatch(
            items=[SkillExtractionItem(posting_index=0, skills=["AWS"])]
        ),
        SkillExtractionBatch(
            items=[SkillExtractionItem(posting_index=0, skills=["Go"])]
        ),
    ]

    skills, batch_count = extract_skills(
        postings, llm=_FakeLLM(batches), batch_size=2
    )
    counts = {skill.skill: skill.count for skill in skills}
    ids = {skill.skill: skill.posting_ids for skill in skills}

    assert batch_count == 3
    assert counts["SQL"] == 1
    assert ids["SQL"] == ["0"]
    assert "Python" not in counts  # duplicate index within the same batch ignored
    assert counts["AWS"] == 1
    assert ids["AWS"] == ["2"]
    assert counts["Go"] == 1
    assert ids["Go"] == ["4"]


def test_extract_skills_empty_returns_no_calls():
    skills, batch_count = extract_skills([], llm=_FakeLLM([]))
    assert skills == []
    assert batch_count == 0
