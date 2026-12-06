"""Tests for drug-name matching. Run: .venv/bin/python -m pytest test/test_drugs.py"""

from regimen.llm.drugs import match_all, match_drug, max_edits


def test_exact_name():
    r = match_drug("Tretinoin")
    assert r["status"] == "MATCHED" and r["actives"] == ["tretinoin"] and r["how"] == "exact"


def test_brand_name_with_strength():
    r = match_drug("Retin-A 0.025%")
    assert r["actives"] == ["tretinoin"] and r["how"] == "alias"


def test_one_typo_is_fixed():
    r = match_drug("tretinion")
    assert r["actives"] == ["tretinoin"] and r["how"] == "fuzzy"


def test_isotretinoin_is_not_confused_with_tretinoin():
    assert match_drug("isotretinoin")["actives"] == ["isotretinoin"]
    assert match_drug("accutane")["actives"] == ["isotretinoin"]


def test_unknown_stays_unknown():
    r = match_drug("metformin")
    assert r["status"] == "UNKNOWN" and r["actives"] == []


def test_short_names_get_no_typo_tolerance():
    assert max_edits("bp") == 0 and max_edits("acne") == 0
    assert match_drug("adapalne")["actives"] == ["adapalene"]


def test_combination_product_gives_two_actives():
    assert len(match_drug("epiduo")["actives"]) == 2


def test_match_all_keeps_unknown_as_typed_and_reports_corrections():
    r = match_all(["Retin-A", "metformin"])
    assert r["prescriptions"] == ["tretinoin", "metformin"]
    assert len(r["corrections"]) == 1


def test_form_words_and_parentheses():
    assert match_drug("BPO wash")["actives"] == ["benzoyl peroxide"]
    assert match_drug("Accutane (isotretinoin)")["actives"] == ["isotretinoin"]
    assert match_drug("Accutane (tretinoin)")["status"] == "UNKNOWN"  # parts disagree: do not guess


def test_spironolactone_and_its_brand_name_are_known():
    assert match_drug("spironolactone")["actives"] == ["spironolactone"]
    assert match_drug("Aldactone 100 mg")["actives"] == ["spironolactone"]


def test_brand_and_generic_name_together():
    r = match_drug("Differin adapalene")
    assert r["actives"] == ["adapalene"] and r["how"] == "words"
    assert match_drug("Retin-A tretinoin")["actives"] == ["tretinoin"]
    assert match_drug("accutane isotretinoin")["actives"] == ["isotretinoin"]


def test_words_that_disagree_or_are_unknown_are_not_guessed():
    assert match_drug("tretinoin isotretinoin")["status"] == "UNKNOWN"  # two different drugs
    assert match_drug("differin metformin")["status"] == "UNKNOWN"  # one word unknown
    assert match_drug("metformin foam")["status"] == "UNKNOWN"


def test_tazarotene_and_its_brand_names_are_known():
    assert match_drug("tazarotene")["actives"] == ["tazarotene"]
    assert match_drug("Avage 0.1% cream")["actives"] == ["tazarotene"]
    assert match_drug("Tazorac")["actives"] == ["tazarotene"]
