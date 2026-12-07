"""Tests for the regimen generator. Run from the project folder:
    .venv/bin/python -m pytest test/test_generate.py
"""
import pandas as pd

from regimen.generate import check_product, generate_regimen, score_product

NAMES = ["aqua", "glycerin", "panthenol", "niacinamide", "parfum", "linalool", "dimethicone", "carbomer",
         "phenoxyethanol", "squalane", "sodium hyaluronate"]


def product(code, ptype, ingredients, us=True, brand="B", name=None):
    return {"code": code, "brand": brand, "product_name": name or f"{ptype} {code}", "product_type": ptype,
            "us_sold": us, "ingredients_raw": ", ".join(ingredients)}


def run(products, profile=None, **kw):
    profile = {"pregnancy_status": "not_pregnant", "prescriptions": [], **(profile or {})}
    return generate_regimen(pd.DataFrame(products), profile, extra_recognized=NAMES, **kw)


def full_set(**overrides):
    return [product(1, "cleanser", ["aqua", "glycerin", "carbomer", "dimethicone", "squalane"]),
            product(2, "moisturizer", ["aqua", "glycerin", "carbomer", "dimethicone", "squalane"]),
            product(3, "sunscreen", ["aqua", "glycerin", "carbomer", "dimethicone", "squalane"])]


def test_score_is_the_sum_described_in_the_module():
    parts = score_product(["glycerin", "panthenol", "parfum", "linalool"], liked={"glycerin", "panthenol"},
                          irritants={"parfum", "linalool"}, suspects=["linalool"], us_sold=True)
    assert parts["score"] == 2 * 2 - 2 - 3 + 1
    assert parts["suspect_flags"] == ["linalool"]


def test_liked_ingredients_are_capped():
    parts = score_product(["a", "b", "c", "d", "e"], liked={"a", "b", "c", "d", "e"}, irritants=set(),
                          suspects=[], us_sold=False)
    assert parts["score"] == 2 * 3


def test_refer_builds_no_regimen():
    r = run(full_set(), {"pregnancy_status": "pregnant", "prescriptions": ["isotretinoin"]})
    assert r["gate"]["action"] == "REFER" and r["picks"] is None and r["routine"] is None


def test_routine_has_sunscreen_in_the_morning_only():
    r = run(full_set())
    assert r["routine"]["AM"] == ["cleanser", "moisturizer", "sunscreen"]
    assert r["routine"]["PM"] == ["cleanser", "moisturizer"]


def test_picks_the_product_that_suits_the_concern():
    products = full_set() + [product(4, "moisturizer", ["aqua", "glycerin", "panthenol", "niacinamide", "carbomer"])]
    r = run(products, {"concerns": ["sensitive"]})
    assert r["picks"]["moisturizer"]["code"] == 4 and "panthenol" in r["picks"]["moisturizer"]["reason"]


def test_a_banned_ingredient_is_never_picked_even_if_it_scores_best():
    products = full_set() + [product(4, "moisturizer", ["aqua", "glycerin", "panthenol", "niacinamide", "parfum"])]
    r = run(products, {"concerns": ["sensitive"], "avoid_categories": ["fragrance"]})
    assert r["picks"]["moisturizer"]["code"] == 2


def test_suspect_flag_demotes_a_product():
    products = full_set() + [product(4, "moisturizer", ["aqua", "glycerin", "panthenol", "phenoxyethanol", "carbomer"])]
    assert run(products, {"concerns": ["sensitive"]})["picks"]["moisturizer"]["code"] == 4
    flagged = run(products, {"concerns": ["sensitive"]}, suspects=["phenoxyethanol"])
    assert flagged["picks"]["moisturizer"]["code"] == 2


def test_ties_go_to_the_lower_code_so_results_are_stable():
    products = [product(9, "cleanser", ["aqua", "glycerin", "carbomer", "dimethicone", "squalane"])] + full_set()
    assert run(products)["picks"]["cleanser"]["code"] == 1


def test_us_only_skips_products_not_sold_in_the_us():
    products = full_set() + [product(4, "sunscreen", ["aqua", "glycerin", "panthenol", "carbomer", "squalane"], us=False)]
    assert run(products, {"concerns": ["sensitive"]})["picks"]["sunscreen"]["code"] == 4
    assert run(products, {"concerns": ["sensitive"]}, us_only=True)["picks"]["sunscreen"]["code"] == 3


def test_a_slot_with_no_safe_product_says_why():
    products = [p for p in full_set() if p["product_type"] != "sunscreen"] + \
               [product(5, "sunscreen", ["aqua", "glycerin", "parfum", "carbomer", "dimethicone"])]
    r = run(products, {"avoid_categories": ["fragrance"]})
    assert r["picks"]["sunscreen"]["product"] is None
    assert r["picks"]["sunscreen"]["reason"].startswith("NO_SAFE_PRODUCT")
    assert r["picks"]["cleanser"]["product"] is not None  # the other slots still work


def test_unknown_concerns_are_reported_not_guessed():
    assert run(full_set(), {"concerns": ["dry", "wrinkles"]})["ignored_concerns"] == ["wrinkles"]


def test_prescription_guidance_is_attached():
    r = run(full_set(), {"prescriptions": ["tretinoin"]})
    assert [n["active"] for n in r["prescriptions"]] == ["tretinoin"] and r["prescriptions"][0]["guidance"]


def test_flag_still_builds_a_regimen_with_the_notice():
    r = run(full_set(), {"pregnancy_status": "unsure", "prescriptions": ["tacrolimus"]})
    assert r["gate"]["action"] == "FLAG" and r["picks"]["cleanser"]["product"] is not None


def test_a_tie_goes_to_a_curated_product_before_the_lower_code():
    products = full_set() + [product(9, "cleanser", ["aqua", "glycerin"])]
    for p in products:
        p["source"] = "obf"
    products[3]["source"] = "curated"
    pick = run(products)["picks"]["cleanser"]
    assert pick["code"] == 9 and pick["curated"]


def test_each_slot_lists_runners_up_after_the_best_product():
    products = full_set() + [product(5, "cleanser", ["aqua"]), product(6, "cleanser", ["aqua"]),
                             product(7, "cleanser", ["aqua"])]
    pick = run(products)["picks"]["cleanser"]
    assert pick["code"] == 1 and [a["code"] for a in pick["alternatives"]] == [5, 6]
    assert run(full_set())["picks"]["moisturizer"]["alternatives"] == []


PROFILE = {"pregnancy_status": "not_pregnant", "prescriptions": [], "concerns": ["dry"]}


def test_check_product_keeps_a_clean_list_and_shows_helpful_ingredients():
    r = check_product("aqua, glycerin, panthenol, dimethicone", PROFILE, extra_recognized=NAMES)
    assert r["status"] == "KEEP" and r["helpful"]["dry"]


def test_check_product_excludes_a_list_with_an_avoided_ingredient():
    r = check_product("aqua, glycerin, parfum", {**PROFILE, "avoid_categories": ["fragrance"]}, extra_recognized=NAMES)
    assert r["status"] == "EXCLUDE" and any("parfum" in x for x in r["reasons"])


def test_check_product_gives_no_verdict_when_the_gate_refers():
    r = check_product("aqua", {"pregnancy_status": "pregnant", "prescriptions": ["isotretinoin"]}, extra_recognized=NAMES)
    assert r["status"] is None and r["gate"]["action"] == "REFER"


def test_check_product_lists_the_suspects_the_person_is_watching():
    r = check_product("aqua, glycerin, parfum, dimethicone", PROFILE, extra_recognized=NAMES, suspects=["parfum", "zinc"])
    assert r["suspects_found"] == ["parfum"] and r["status"] == "KEEP"  # a watched ingredient flags, it does not exclude
    assert check_product("aqua, glycerin", PROFILE, extra_recognized=NAMES)["suspects_found"] == []


def test_a_pinned_product_fills_its_slot_and_the_safe_products_become_alternatives():
    r = run(full_set(), pinned={"moisturizer": "Mine Cream"})
    pick = r["picks"]["moisturizer"]
    assert pick["product"] == "Mine Cream" and pick["reason"].startswith("YOUR_PRODUCT")
    assert [a["code"] for a in pick["alternatives"]] == [2]
    assert r["picks"]["cleanser"]["code"] == 1 and r["picks"]["sunscreen"]["code"] == 3  # the other slots are unchanged


def test_a_pinned_product_still_fills_a_slot_that_has_no_safe_product():
    r = run([p for p in full_set() if p["product_type"] != "sunscreen"], pinned={"sunscreen": "Mine SPF"})
    assert r["picks"]["sunscreen"]["product"] == "Mine SPF" and r["picks"]["sunscreen"]["alternatives"] == []


def test_a_referral_ignores_pinned_products():
    r = run(full_set(), profile={"pregnancy_status": "pregnant", "prescriptions": ["isotretinoin"]},
            pinned={"moisturizer": "Mine Cream"})
    assert r["picks"] is None
