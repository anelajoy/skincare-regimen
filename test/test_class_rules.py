"""Spot checks for the physical-scrub, exfoliant and drying-alcohol rows, and the "pg" synonym."""
from regimen.safety.knowledge import build_rules, load_canonical_names, load_synonyms
from regimen.safety.screen import Screen

SYNONYMS = load_synonyms()
NAMES = load_canonical_names()


def status(prescription, raw, avoid=()):
    profile = {"pregnancy_status": "not_pregnant", "prescriptions": [prescription] if prescription else [],
               "avoid_categories": [], "avoid_ingredients": list(avoid), "concerns": []}
    rules = build_rules(profile, SYNONYMS)
    screen = Screen(rules["banned"], SYNONYMS, NAMES, keywords=rules["keywords"], limits=rules["limits"])
    return screen.decide(screen.analyze(raw), 0.2)["status"]


def test_numbered_sd_alcohol_counts_near_the_top():
    assert status("tretinoin", "aqua, sd alcohol 40-b, glycerin") == "EXCLUDE"


def test_filler_scrub_only_counts_in_first_ten_positions():
    early = "aqua, glycerin, silica, tocopherol"
    late = ", ".join(["aqua"] + ["glycerin"] * 11 + ["silica"])
    assert status("tretinoin", early) == "EXCLUDE"
    assert status("tretinoin", late) == "KEEP"


def test_hard_shell_powder_counts_anywhere():
    late = ", ".join(["aqua"] + ["glycerin"] * 15 + ["elaeis oleifera shell powder"])
    assert status("tretinoin", late) == "EXCLUDE"


def test_pg_means_propylene_glycol():
    assert status(None, "aqua, propylene glycol, glycerin", avoid=["pg"]) == "EXCLUDE"


def test_lookalike_of_a_limited_scrub_only_counts_near_the_top():
    early = "aqua, glycerin, silica dimethyl silylate, tocopherol"
    late = ", ".join(["aqua"] + ["glycerin"] * 11 + ["silica dimethyl silylate"])
    assert status("tretinoin", early) == "EXCLUDE"
    assert status("tretinoin", late) == "KEEP"
