"""Deterministic title relevance filtering.

Adzuna search is lexical: a broad query such as ``Engineer`` can return
building-automation, tax-credit or lab-technician roles. We keep a posting when
its title contains every meaningful token of a specific title variant from the
approved plan. Description text is used only to rescue a generic title such as
``Engineer II``; it never overrides a specific, off-target title.

The filter is code, not a model call, so the same posting always gets the same
decision. If the plan contains only generic variants (for example, ``Engineer``),
nothing specific exists to match against, so the filter stays permissive rather
than inventing a narrower role.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from talent_scout.models import Posting

# Function words and punctuation noise that never identify a role.
STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "at",
        "by",
        "for",
        "from",
        "in",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
    }
)

# Seniority and contract words; matched separately so "Senior Data Analyst"
# still matches a "Data Analyst" variant.
LEVEL_TOKENS = frozenset(
    {
        "apprentice",
        "associate",
        "contract",
        "entry",
        "graduate",
        "i",
        "ii",
        "iii",
        "iv",
        "v",
        "1",
        "2",
        "3",
        "4",
        "5",
        "intern",
        "junior",
        "jr",
        "lead",
        "mid",
        "midlevel",
        "part",
        "permanent",
        "principal",
        "senior",
        "sr",
        "staff",
        "temporary",
        "trainee",
    }
)

# A role word on its own is too broad to filter on; "Data Analyst" is specific
# because "data" is not in this set.
GENERIC_ROLE_TOKENS = frozenset(
    {
        "accountant",
        "administrator",
        "advisor",
        "agent",
        "analyst",
        "architect",
        "assistant",
        "auditor",
        "clerk",
        "consultant",
        "controller",
        "coordinator",
        "designer",
        "developer",
        "director",
        "editor",
        "engineer",
        "executive",
        "head",
        "manager",
        "nurse",
        "officer",
        "planner",
        "producer",
        "recruiter",
        "representative",
        "scientist",
        "specialist",
        "supervisor",
        "teacher",
        "technician",
        "writer",
    }
)

# Common role-word variants merged before matching.
TOKEN_ALIASES = {
    "admin": "administrator",
    "analysis": "analyst",
    "analytics": "analyst",
    "dev": "developer",
    "development": "developer",
    "eng": "engineer",
    "engineering": "engineer",
    "mgr": "manager",
    "programmer": "developer",
    "sde": "developer",
    "sdet": "developer",
    "swe": "engineer",
}

# Work-mode noise that does not make a title specific.
WORK_MODE_TOKENS = frozenset(
    {"hybrid", "onsite", "remote", "site", "full", "time", "part"}
)

# Titles that clearly indicate software roles even when they omit "software".
SOFTWARE_ROLE_TOKENS = frozenset(
    {
        "android",
        "backend",
        "cloud",
        "devops",
        "embedded",
        "firmware",
        "frontend",
        "fullstack",
        "ios",
        "mobile",
        "platform",
        "sre",
        "stack",
        "web",
    }
)

# Common programming languages/frameworks: when paired with a dev/engineer noun,
# they strongly indicate a software role.
SOFTWARE_TECH_TOKENS = frozenset(
    {
        "angular",
        "c#",
        "c++",
        "django",
        "dotnet",
        ".net",
        "golang",
        "java",
        "javascript",
        "kotlin",
        "node",
        "php",
        "python",
        "react",
        "ruby",
        "rust",
        "scala",
        "spring",
        "typescript",
    }
)


def _canonical(token: str) -> str:
    token = TOKEN_ALIASES.get(token, token)
    if (
        token.endswith("s")
        and len(token) > 3
        and token not in {"aws", "devops", "gcp", "sales"}
    ):
        token = token[:-1]
    return token


def normalize_tokens(text: str | None) -> list[str]:
    """Lowercase, split on punctuation, and canonicalise common role variants."""
    lowered = (text or "").lower().replace("&", " and ")
    return [
        _canonical(token)
        for token in re.split(r"[^a-z0-9]+", lowered)
        if token
    ]


def _token_set(text: str | None) -> frozenset[str]:
    return frozenset(normalize_tokens(text)) - STOPWORDS


def _location_tokens(location: str | None) -> frozenset[str]:
    return _token_set(location) - WORK_MODE_TOKENS


@dataclass(frozen=True)
class RelevanceTarget:
    """The tokens a posting title must contain to count as on-target."""

    variants: tuple[frozenset[str], ...]
    location_tokens: frozenset[str]
    allow_description_rescue: bool

    @property
    def is_empty(self) -> bool:
        return not self.variants


def build_relevance_target(
    *,
    role: str,
    title_variants: list[str],
    location: str | None,
) -> RelevanceTarget:
    """Build the match set from the approved plan.

    Variants that contain at least one non-generic token are preferred. A
    generic fallback such as ``Engineer`` must not widen a specific plan like
    ``Software Engineer`` back to every engineering advert.
    """
    location_tokens = _location_tokens(location)
    candidates: list[frozenset[str]] = []
    for variant in [role, *title_variants]:
        tokens = _token_set(variant) - location_tokens - LEVEL_TOKENS
        if tokens:
            candidates.append(tokens)

    unique = tuple(dict.fromkeys(candidates))
    specific = tuple(
        tokens for tokens in unique if tokens - GENERIC_ROLE_TOKENS
    )
    chosen = specific or unique
    return RelevanceTarget(
        variants=chosen,
        location_tokens=location_tokens,
        allow_description_rescue=bool(specific),
    )


def _variant_role_nouns(target: RelevanceTarget) -> frozenset[str]:
    nouns: set[str] = set()
    for variant in target.variants:
        nouns |= {token for token in variant if token in GENERIC_ROLE_TOKENS}
    return frozenset(nouns)


def _is_generic_title(title: str, target: RelevanceTarget) -> bool:
    """True when the title is only a bare role noun compatible with the plan.

    "Engineer II" is generic and may be rescued from the description. "Sr.
    Designer" or "Director, Analytics" are specific titles for different roles
    and must not be rescued just because the description mentions the target.
    """
    tokens = (
        _token_set(title)
        - target.location_tokens
        - LEVEL_TOKENS
        - WORK_MODE_TOKENS
        - STOPWORDS
    )
    if not tokens:
        return True
    # Generic only when every remaining token is a generic role noun and all of
    # those nouns are compatible with the requested role family.
    if not tokens <= GENERIC_ROLE_TOKENS:
        return False
    compatible = _variant_role_nouns(target)
    return bool(tokens) and tokens <= compatible


def _software_specific(target: RelevanceTarget) -> bool:
    return any("software" in variant for variant in target.variants)


def _matches_software_role(title_tokens: frozenset[str]) -> bool:
    """Common software titles that may omit the literal word "software"."""
    role_nouns = title_tokens & {"developer", "engineer", "programmer", "architect"}
    if not role_nouns:
        return False
    if title_tokens & SOFTWARE_ROLE_TOKENS:
        return True
    # "Java Developer", "Python Engineer" etc. are software roles.
    return bool(title_tokens & SOFTWARE_TECH_TOKENS)


def is_relevant(posting: Posting, target: RelevanceTarget) -> bool:
    """Return whether a posting belongs to the requested role.

    A title match is preferred. When the title is generic (``Engineer II``),
    the description may supply the missing specific tokens; a specific but
    off-target title (``Building Automation Engineer``) is never rescued.
    """
    if target.is_empty:
        return True

    title_tokens = _token_set(posting.title)
    if any(variant <= title_tokens for variant in target.variants):
        return True

    # Software plans often use "Full Stack Developer" / "Backend Engineer"
    # without repeating "software"; accept those common software role titles.
    if _software_specific(target) and _matches_software_role(title_tokens):
        return True

    if target.allow_description_rescue and _is_generic_title(
        posting.title or "", target
    ):
        combined = title_tokens | _token_set(posting.description)
        if any(variant <= combined for variant in target.variants):
            return True
        # A generic title plus a clear software-role description is still relevant.
        if _software_specific(target) and _matches_software_role(combined):
            return True

    return False
