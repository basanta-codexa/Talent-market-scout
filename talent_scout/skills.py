"""LLM-based skills extraction, batched and variant-merged.

We ask the model for skills *per posting*, then aggregate ourselves so the rule
"counted once per posting" is enforced in code rather than trusted from the
model. Postings are processed in batches to stay well within the context window,
which also gives the brief its ``batch_count``.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from pydantic import BaseModel, Field

from talent_scout.llm import structured_call
from talent_scout.models import Posting, SkillCount

DEFAULT_BATCH_SIZE = 40
MAX_DESCRIPTION_CHARS = 1200
MAX_SKILLS = 25

# Spelling/naming variants merged onto one canonical skill name (keys lower-case).
SKILL_ALIASES: dict[str, str] = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "psql": "PostgreSQL",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "py": "Python",
    "python": "Python",
    "sql": "SQL",
    "mysql": "MySQL",
    "aws": "AWS",
    "gcp": "GCP",
    "azure": "Azure",
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "golang": "Go",
    "go": "Go",
}

_SYSTEM_PROMPT = (
    "You extract the concrete technical and professional skills that job "
    "postings ask for: languages, frameworks, databases, tools, platforms, "
    "methodologies and certifications. Use concise canonical names "
    "(e.g. PostgreSQL, Python, SQL). Skip generic soft skills such as "
    "'communication' or 'teamwork'. Return exactly one item per posting index, "
    "using the index shown in square brackets."
)


class SkillExtractionItem(BaseModel):
    posting_index: int = Field(..., ge=0)
    skills: list[str] = Field(default_factory=list)


class SkillExtractionBatch(BaseModel):
    items: list[SkillExtractionItem] = Field(default_factory=list)


def normalize_skill(skill: str) -> str:
    """Collapse whitespace and map known variants onto a canonical name."""
    cleaned = " ".join(skill.strip().split())
    return SKILL_ALIASES.get(cleaned.lower(), cleaned)


def _chunks(items: list[Posting], size: int) -> Iterator[list[Posting]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _posting_text(posting: Posting) -> str:
    text = posting.title or ""
    if posting.description:
        text += "\n" + posting.description[:MAX_DESCRIPTION_CHARS]
    return text.strip() or "(no description)"


def extract_skills(
    postings: list[Posting],
    *,
    llm=None,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> tuple[list[SkillCount], int]:
    """Extract skills across all postings.

    Returns ``(skills, batch_count)`` where each skill's count is the number of
    postings that mentioned it (counted at most once per posting).
    """
    if not postings:
        return [], 0

    skill_ids: dict[str, list[str]] = {}
    batches = list(_chunks(postings, max(1, batch_size)))

    for batch in batches:
        payload = "\n\n".join(
            f"[{index}] {_posting_text(posting)}"
            for index, posting in enumerate(batch)
        )
        result = structured_call(
            SkillExtractionBatch,
            [
                ("system", _SYSTEM_PROMPT),
                (
                    "human",
                    f"Postings:\n\n{payload}\n\n"
                    "Return one item per posting index with its skills.",
                ),
            ],
            llm=llm,
        )

        counted_indices: set[int] = set()
        for item in result.items:
            if item.posting_index in counted_indices:
                continue  # never count the same posting twice
            if not 0 <= item.posting_index < len(batch):
                continue
            counted_indices.add(item.posting_index)

            posting = batch[item.posting_index]
            canonical = {
                normalize_skill(skill)
                for skill in item.skills
                if skill and skill.strip()
            }
            for skill in canonical:
                ids = skill_ids.setdefault(skill, [])
                if posting.id not in ids:
                    ids.append(posting.id)

    ranked = sorted(skill_ids.items(), key=lambda item: -len(item[1]))
    skills = [
        SkillCount(skill=skill, count=len(ids), posting_ids=ids)
        for skill, ids in ranked[:MAX_SKILLS]
    ]
    return skills, len(batches)
