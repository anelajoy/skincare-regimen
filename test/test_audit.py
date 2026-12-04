"""Tests for the independent safety audit. Run from the project folder:
    .venv/bin/python -m pytest test/test_audit.py
"""
from pathlib import Path

import pytest

from regimen.safety.audit import Audit


@pytest.fixture(scope="module")
def audit():
    return Audit()


def texts(audit, raw, profile):
    return {h.text for h in audit.hits(raw, audit.ban_list(profile))}


def test_audit_imports_no_engine_code():
    source = Path("regimen/safety/audit.py").read_text()
    imports = [line for line in source.splitlines() if line.startswith(("import ", "from "))]
    forbidden = ("engine", "screen", "knowledge", "normalize", "ingredient_frequency", "gate", "lookup")
    assert not any(word in line for line in imports for word in forbidden)


def test_category_includes_every_spelling_of_the_standard_name(audit):
    found = texts(audit, "Aqua, Glycerin, Parfum (Fragrance)", {"avoid_categories": ["fragrance"]})
    assert {"parfum (fragrance)", "parfum", "fragrance"} <= found  # every spelling is searched


def test_clean_product_has_no_hits(audit):
    assert audit.hits("Aqua, Glycerin, Niacinamide", audit.ban_list({"avoid_categories": ["fragrance"]})) == []


def test_stated_allergen_typed_as_a_variant_is_expanded(audit):
    assert texts(audit, "Aqua (Water), Glycerin", {"avoid_ingredients": ["water"]})  # "water" bans every water spelling


def test_whole_word_only(audit):
    assert texts(audit, "water, linalool oxide", {"avoid_ingredients": ["linalool"]})  # whole word at the boundary
    assert not texts(audit, "water, linaloolish", {"avoid_ingredients": ["linalool"]})


def test_alcohol_limit_counts_separators_before_the_match(audit):
    profile = {"prescriptions": ["adapalene"]}
    assert texts(audit, "alcohol denat, water, glycerin", profile)
    assert not texts(audit, "water, glycerin, xanthan gum, dimethicone, carbomer, phenoxyethanol, alcohol denat", profile)
    hit = audit.hits("alcohol denat, water", audit.ban_list(profile))[0]
    assert hit.limit == 5  # reported as a "limit" case


def test_bare_alcohol_position_is_counted_correctly(audit):
    profile = {"prescriptions": ["adapalene"]}
    fifth = "water, glycerin, dimethicone, carbomer, alcohol, xanthan gum"   # 5th ingredient: inside the limit
    sixth = "water, glycerin, dimethicone, carbomer, xanthan gum, alcohol"   # 6th ingredient: outside it
    assert texts(audit, fifth, profile) == {"alcohol"}
    assert not texts(audit, sixth, profile)


def test_fatty_alcohol_is_not_bare_alcohol(audit):
    assert not texts(audit, "water, cetyl alcohol", {"prescriptions": ["adapalene"]})
    assert "alcohol" in texts(audit, "alcohol, water", {"prescriptions": ["adapalene"]})


def test_keyword_rows_match_as_substrings(audit):
    assert texts(audit, "water, benzoyl peroxide 5%", {"prescriptions": ["tretinoin"]})
    assert texts(audit, "water, rosa canina fruit extract", {"avoid_categories": ["botanical extracts"]})


def test_unknown_category_raises(audit):
    with pytest.raises(ValueError):
        audit.ban_list({"avoid_categories": ["fragrence"]})
