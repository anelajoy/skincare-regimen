"""Tests for the product lookup. Run from the project folder:
    .venv/bin/python -m pytest test/test_lookup.py
"""
import pandas as pd

from regimen.data.lookup import ProductIndex, build_history, resolve
from regimen.safety.screen import Screen

SYN = {"water": "aqua", "aqua": "aqua", "parfum (fragrance)": "parfum"}
TABLE = pd.DataFrame([
    {"code": 1, "brand": "CeraVe", "product_name": "Moisturizing Cream", "ingredients_raw": "Aqua, Glycerin, Ceramide NP", "us_sold": True},
    {"code": 2, "brand": "CeraVe", "product_name": "Foaming Cleanser", "ingredients_raw": "Aqua, Glycerin, Niacinamide", "us_sold": True},
    {"code": 3, "brand": "Neutrogena", "product_name": "Hydro Boost Water Gel", "ingredients_raw": "Water, Dimethicone", "us_sold": True},
    {"code": 4, "brand": "Neutrogena", "product_name": "Hydro Boost Cleanser", "ingredients_raw": "Water, Glycerin", "us_sold": True},
    {"code": 5, "brand": "Odd", "product_name": "Broken List Serum", "ingredients_raw": "x" * 80, "us_sold": False},
])
INDEX = ProductIndex(TABLE)


def run(query="", **kwargs):
    return resolve(INDEX, query, synonyms=SYN, **kwargs)


def test_clear_match_uses_the_stored_ingredients():
    r = run("CeraVe Moisturizing Cream")
    assert r["status"] == "MATCHED" and r["code"] == 1
    assert r["ingredients"] == ["aqua", "glycerin", "ceramide np"]  # "Aqua" kept, standard names, label order


def test_a_small_typo_still_matches():
    assert run("cerave moisturising cream")["code"] == 1


def test_two_close_products_are_ambiguous_and_the_user_can_choose():
    r = run("neutrogena hydro boost")
    assert r["status"] == "AMBIGUOUS" and {c["code"] for c in r["candidates"]} >= {3, 4}
    assert run(chosen_code=4)["ingredients"] == ["aqua", "glycerin"]


def test_unknown_product_asks_for_the_ingredient_list():
    r = run("Totally Unknown Brand Glow Serum")
    assert r["status"] == "NEEDS_LIST" and "ingredient list" in r["message"] and "ingredients" not in r


def test_known_product_with_an_unreadable_stored_list_asks_for_a_list():
    assert run("Odd Broken List Serum")["status"] == "NEEDS_LIST"


def test_pasted_list_is_cleaned_and_standardized():
    r = run("anything", pasted_list="Water, Glycerin 5%, Parfum (Fragrance)")
    assert r["status"] == "PASTED" and r["ingredients"] == ["aqua", "glycerin", "parfum"]


def test_pasted_list_is_checked_against_the_users_banned_ingredients():
    screen = Screen({"parfum": "stated allergen category: fragrance"}, SYN)
    r = run(pasted_list="Water, Parfum (Fragrance)", screen=screen)
    assert r["allergen_check"]["status"] == "EXCLUDE"
    assert "parfum" in r["allergen_check"]["reasons"][0]


def test_unreadable_pasted_list_is_rejected():
    assert run(pasted_list="y" * 100)["status"] == "NEEDS_LIST"
    assert run(pasted_list="")["status"] == "NEEDS_LIST"


def test_build_history_leaves_out_products_without_ingredients():
    items = [(run("CeraVe Moisturizing Cream"), "reacted"), (run("Unknown Glow Serum"), "tolerated"),
             (run(pasted_list="water, linalool"), "reacted")]
    history, left_out = build_history(items)
    assert [label for _, label in history] == ["reacted", "reacted"]
    assert len(left_out) == 1 and left_out[0]["status"] == "NEEDS_LIST"
