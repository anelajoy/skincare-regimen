"""Tests for the profile parser, using fake model answers (no API key needed).
Run: .venv/bin/python -m pytest test/test_parser.py
"""
import json

from regimen.llm.parser import LLMUnavailable, extract_json, parse_profile


def fake(**fields):
    return lambda text: json.dumps(fields)


def test_extract_json_handles_code_fences_and_junk():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json("no json") is None
    assert extract_json("{broken") is None
    assert extract_json("[1, 2]") is None


def test_valid_answer_becomes_profile():
    r = parse_profile("x", ask=fake(pregnancy_status="Pregnant", prescriptions=["Retin-A 0.025%"],
                                    concerns=["dry"], avoid_categories=["fragrance"], avoid_ingredients=["limonene"]))
    assert r["profile"] == {"pregnancy_status": "pregnant", "prescriptions": ["tretinoin"], "concerns": ["dry"],
                            "avoid_categories": ["fragrance"], "avoid_ingredients": ["limonene"]}
    assert r["missing"] == [] and r["corrections"]


def test_missing_or_invalid_pregnancy_status_is_reported_missing():
    assert parse_profile("x", ask=fake(prescriptions=[]))["missing"] == ["pregnancy_status"]
    assert parse_profile("x", ask=fake(pregnancy_status="maybe"))["missing"] == ["pregnancy_status"]


def test_unknown_prescription_is_kept_so_the_gate_refers_it():
    r = parse_profile("x", ask=fake(pregnancy_status="not_pregnant", prescriptions=["metformin"]))
    assert r["profile"]["prescriptions"] == ["metformin"]


def test_values_outside_our_lists_are_ignored_and_reported():
    r = parse_profile("x", ask=fake(pregnancy_status="unsure", concerns=["wrinkles", "dry"], avoid_categories=["scents"]))
    assert r["profile"]["concerns"] == ["dry"] and r["profile"]["avoid_categories"] == []
    assert r["ignored"] == {"concerns": ["wrinkles"], "avoid_categories": ["scents"]}


def test_wrong_types_do_not_crash():
    r = parse_profile("x", ask=fake(pregnancy_status=5, prescriptions="tretinoin", concerns=[1, None], avoid_ingredients=[" a ", "a"]))
    assert r["profile"]["prescriptions"] == [] and r["profile"]["avoid_ingredients"] == ["a"]


def test_unreadable_answer_gives_error_not_a_guess():
    r = parse_profile("x", ask=lambda t: "I cannot help")
    assert r["profile"] is None and "JSON" in r["error"]


def test_model_unavailable_gives_error():
    def broken(text):
        raise LLMUnavailable("down")
    assert parse_profile("x", ask=broken) == {"profile": None, "error": "down"}


def test_products_asked_about_are_kept_as_typed_and_limited():
    r = parse_profile("x", ask=fake(pregnancy_status=None, products=[" Dr Althea 365 cream ", "Dr Althea 365 cream", 5, "b", "c", "d", "e", "f"]))
    assert r["products"] == ["Dr Althea 365 cream", "b", "c", "d", "e"]
    assert parse_profile("x", ask=fake(pregnancy_status=None))["products"] == []
