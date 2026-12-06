"""Tests for the allergen-discovery helpers. Run from the project folder:
    .venv/bin/python -m pytest test/test_discovery.py
"""
from regimen.inference.discovery import (
    add_confirmed,
    apply_decisions,
    pool_share,
    reaction_note,
    uses_retinoid,
)


def test_pool_share_is_the_share_of_products_with_each_ingredient():
    share = pool_share({1: ["water", "glycerin"], 2: ["water"], 3: ["water", "parfum"], 4: ["water"]})
    assert share["water"] == 1.0 and share["parfum"] == 0.25


def test_decisions_split_into_watching_and_confirmed_and_dismissed_are_dropped():
    watching, confirmed = apply_decisions({"parfum": "watch", "linalool": "confirm", "glycerin": "dismiss"})
    assert watching == ["parfum"] and confirmed == ["linalool"]


def test_confirmed_suspects_join_the_avoid_list_once():
    assert add_confirmed(["limonene"], ["linalool", "limonene"]) == ["limonene", "linalool"]


def test_irritation_symptoms_get_a_note_and_a_retinoid_makes_it_stronger():
    assert "irritation" in reaction_note("burning or stinging", "within minutes to hours")
    assert "retinoid" in reaction_note("dryness or peeling", "within 1 to 3 days", ["tretinoin"])
    assert "retinoid" not in reaction_note("dryness or peeling", "within 1 to 3 days", ["spironolactone"])


def test_a_delayed_itchy_reaction_is_noted_as_typical_of_allergy_and_nothing_is_said_otherwise():
    assert "allergic" in reaction_note("itching or hives", "within 1 to 3 days")
    assert reaction_note("itching or hives", "after several days or weeks") == ""


def test_only_prescription_retinoids_in_the_rules_count_as_retinoids():
    assert uses_retinoid(["tretinoin"]) and uses_retinoid(["tazarotene"])
    assert not uses_retinoid(["spironolactone", "metformin"])
