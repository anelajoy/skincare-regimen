"""Tests for the rule engine. Run from the project folder:
    .venv/bin/python -m pytest test/test_engine.py
"""
import pandas as pd

from regimen.safety.engine import run_engine
from regimen.safety.knowledge import build_rules, load_synonyms

# Pretend every name in these test products is known, so only the banned-ingredient rules matter.
KNOWN = {"water", "glycerin", "linalool", "lactic acid", "alcohol denat", "cetyl alcohol",
         "benzoyl peroxide", "xanthan gum", "aloe barbadensis leaf extract", "dimethicone",
         "phenoxyethanol", "tocopherol", "carbomer", "sodium hyaluronate", "niacinamide"}


def products(*lists):
    return pd.DataFrame({"code": range(len(lists)), "product_name": [f"p{i}" for i in range(len(lists))],
                         "brand": "b", "product_type": "cleanser", "us_sold": True,
                         "ingredients_raw": list(lists)})


def status(profile, *lists, cutoff=0.2):
    result = run_engine(products(*lists), profile, cutoff, extra_recognized=KNOWN)
    return list(result["decisions"]["status"]), result


PROFILE = {"pregnancy_status": "not_pregnant"}


def test_fragrance_allergy_excludes_linalool_product():
    s, r = status({**PROFILE, "avoid_categories": ["fragrance"]}, "water, glycerin", "water, linalool")
    assert s == ["KEEP", "EXCLUDE"]
    assert "stated allergen category: fragrance" in r["decisions"]["reasons"][1]


def test_prescription_class_excludes_exfoliating_acid():
    s, _ = status({**PROFILE, "prescriptions": ["tretinoin"]}, "water, lactic acid", "water, glycerin")
    assert s == ["EXCLUDE", "KEEP"]


def test_alcohol_only_counts_near_the_top_of_the_list():
    near_top = "alcohol denat, water, glycerin"
    far_down = "water, glycerin, xanthan gum, dimethicone, phenoxyethanol, carbomer, alcohol denat"
    s, _ = status({**PROFILE, "prescriptions": ["adapalene"]}, near_top, far_down)
    assert s == ["EXCLUDE", "KEEP"]


def test_fatty_alcohol_is_not_flagged_as_alcohol():
    s, _ = status({**PROFILE, "prescriptions": ["adapalene"]}, "water, cetyl alcohol")
    assert s == ["KEEP"]


def test_stated_allergen_ignores_position_limit():
    s, _ = status({**PROFILE, "avoid_ingredients": ["alcohol denat"]},
                  "water, glycerin, xanthan gum, dimethicone, phenoxyethanol, carbomer, alcohol denat")
    assert s == ["EXCLUDE"]


def test_keyword_rules_benzoyl_peroxide_and_botanical_extract():
    s, _ = status({**PROFILE, "prescriptions": ["tretinoin"]}, "water, benzoyl peroxide")
    assert s == ["EXCLUDE"]
    s, _ = status({**PROFILE, "avoid_categories": ["botanical extracts"]}, "water, aloe barbadensis leaf extract")
    assert s == ["EXCLUDE"]


def test_misspelled_stated_allergen_is_read_as_the_known_ingredient():
    s, r = status({**PROFILE, "avoid_ingredients": ["linalol"]}, "water, glycerin", "water, linalool")
    assert s == ["KEEP", "EXCLUDE"] and "read as 'linalool'" in r["decisions"]["reasons"][1]


def test_stated_allergen_with_swapped_letters_is_read_as_the_known_ingredient():
    s, _ = status({**PROFILE, "avoid_ingredients": ["limnoene"]}, "water, glycerin", "water, limonene")
    assert s == ["KEEP", "EXCLUDE"]


def test_other_spellings_of_a_banned_name_are_caught_inside_longer_names():
    # the user bans "parfum"; "fragrance" is another spelling of it, so "masking fragrance" is caught too
    result = run_engine(products("water, masking fragrance", "water, glycerin"),
                        {**PROFILE, "avoid_ingredients": ["parfum"]}, 1.0,
                        extra_recognized=KNOWN | {"masking fragrance"})
    assert list(result["decisions"]["status"]) == ["EXCLUDE", "KEEP"]


def test_unknown_names_make_a_product_unparseable():
    s, _ = status(PROFILE, "water, mystery one, mystery two")
    assert s == ["UNPARSEABLE"]


def test_isotretinoin_with_pregnancy_returns_no_decisions():
    result = run_engine(products("water"), {"pregnancy_status": "unsure", "prescriptions": ["isotretinoin"]})
    assert result["gate"]["action"] == "REFER" and result["decisions"] is None


def test_direct_ban_removes_a_position_limit():
    rules = build_rules({"avoid_ingredients": ["alcohol denat"], "prescriptions": ["adapalene"]}, load_synonyms())
    assert "alcohol denat" not in rules["limits"]
    rules = build_rules({"prescriptions": ["adapalene"]}, load_synonyms())
    assert rules["limits"]["alcohol denat"] == 5
