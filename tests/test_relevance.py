"""Tests for deterministic title relevance filtering."""

from __future__ import annotations

from talent_scout.models import Posting
from talent_scout.relevance import build_relevance_target, is_relevant


def _posting(title: str, description: str | None = None) -> Posting:
    return Posting(id="1", title=title, description=description)


def test_specific_software_role_keeps_relevant_titles() -> None:
    target = build_relevance_target(
        role="Software Engineer",
        title_variants=["Software Engineer", "Software Developer"],
        location="Austin, Texas",
    )

    assert is_relevant(_posting("Senior Software Engineer"), target)
    assert is_relevant(_posting("Software Developer II"), target)
    assert is_relevant(_posting("Backend Engineer (Software)"), target)


def test_specific_software_role_rejects_unrelated_engineering_titles() -> None:
    target = build_relevance_target(
        role="Software Engineer",
        title_variants=["Software Engineer", "Software Developer", "Engineer"],
        location="Austin, Texas",
    )

    assert not is_relevant(_posting("Building Automation Systems Engineer"), target)
    assert not is_relevant(_posting("Engineering Coordinator"), target)
    assert not is_relevant(_posting("Tax Credit Property Manager"), target)
    assert not is_relevant(_posting("Laboratory Technician/Technologist"), target)


def test_generic_title_can_be_rescued_by_description() -> None:
    target = build_relevance_target(
        role="Software Engineer",
        title_variants=["Software Engineer", "Software Developer"],
        location="Austin, Texas",
    )

    assert is_relevant(
        _posting(
            "Engineer II",
            "Build backend software services in Python and AWS.",
        ),
        target,
    )


def test_specific_off_target_title_is_not_rescued_by_description() -> None:
    target = build_relevance_target(
        role="Software Engineer",
        title_variants=["Software Engineer", "Software Developer"],
        location="Austin, Texas",
    )

    assert not is_relevant(
        _posting(
            "Building Automation Engineer",
            "Work with software tools and Python scripts.",
        ),
        target,
    )


def test_generic_plan_stays_permissive() -> None:
    target = build_relevance_target(
        role="Engineer",
        title_variants=["Engineer"],
        location="Texas",
    )

    assert target.is_empty is False
    assert is_relevant(_posting("Building Automation Systems Engineer"), target)
    assert is_relevant(_posting("Software Engineer"), target)


def test_location_tokens_do_not_make_a_variant_impossible() -> None:
    target = build_relevance_target(
        role="Data Analyst",
        title_variants=["Data Analyst", "Business Analyst"],
        location="Bangalore",
    )

    assert is_relevant(_posting("Data Analyst - Bangalore"), target)
    assert is_relevant(_posting("Business Analyst"), target)
    assert not is_relevant(_posting("Data Engineer"), target)


def test_software_plan_accepts_common_software_titles_without_literal_software() -> None:
    target = build_relevance_target(
        role="Software Engineer",
        title_variants=["Software Engineer", "Software Developer"],
        location="Austin, Texas",
    )

    assert is_relevant(_posting("Full Stack Developer"), target)
    assert is_relevant(_posting("Backend Engineer"), target)
    assert is_relevant(_posting("DevOps Engineer"), target)
    assert not is_relevant(_posting("Mechanical Engineer"), target)


def test_generic_title_rescue_requires_compatible_role_noun() -> None:
    target = build_relevance_target(
        role="Data Analyst",
        title_variants=["Data Analyst"],
        location="Bangalore",
    )

    # Bare compatible role noun can be rescued by description.
    assert is_relevant(
        _posting("Analyst II", "Work on data analyst SQL dashboards."),
        target,
    )
    # Different role nouns must not be rescued by description keywords.
    assert not is_relevant(
        _posting("Director, Analytics", "Lead data analyst team."),
        target,
    )
    assert not is_relevant(
        _posting("Sr. Designer", "Design data analyst dashboards."),
        target,
    )
