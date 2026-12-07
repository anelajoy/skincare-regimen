"""Tests for the reason-code rewriter, using fake model answers (no API key needed).
Run: .venv/bin/python -m pytest test/test_explain.py
"""
import json

from regimen.llm.explain import acceptable, required_facts, rewrite_reasons
from regimen.llm.parser import LLMUnavailable

CODE = "EXCLUDED: contains limonene (stated allergen category: fragrance)"


def fake(rewrites):
    return lambda codes: json.dumps({"rewrites": rewrites})


def test_good_rewrite_is_used_and_original_kept():
    r = rewrite_reasons([CODE], ask=fake(["This product lists limonene, a fragrance ingredient you avoid."]))
    assert r == [{"code": CODE, "text": "This product lists limonene, a fragrance ingredient you avoid.", "rewritten": True}]


def test_rewrite_that_drops_the_ingredient_is_rejected():
    r = rewrite_reasons([CODE], ask=fake(["This product has an ingredient you avoid."]))
    assert r[0]["text"] == CODE and not r[0]["rewritten"]


def test_reassuring_rewrite_is_rejected():
    assert not acceptable(CODE, "Limonene is listed but this is safe to use.")


def test_wrong_count_uses_no_rewrites():
    r = rewrite_reasons([CODE, "EMPTY_LIST"], ask=fake(["limonene fragrance"]))
    assert [x["rewritten"] for x in r] == [False, False]


def test_unreadable_or_unavailable_model_falls_back():
    assert not rewrite_reasons([CODE], ask=lambda c: "not json")[0]["rewritten"]

    def down(codes):
        raise LLMUnavailable("no key")
    assert rewrite_reasons([CODE], ask=down)[0]["text"] == CODE


def test_required_facts_cover_names_numbers_and_drugs():
    assert "limonene" in required_facts(CODE)
    assert required_facts("POSSIBLE_MATCH: 'limonen' resembles 'limonene' (x)")[:2] == ["limonen", "limonene"]
    assert "20%" in required_facts("UNRECOGNIZED_SHARE: 20% of names unrecognized (cutoff 20%)")
    assert "tretinoin" in required_facts("CLINICIAN_REVIEW: tretinoin with pregnancy answer 'pregnant'")
    assert "triamcinolone acetonide" in required_facts("UNKNOWN_PRESCRIPTION: triamcinolone acetonide is not in the rule table")


def test_non_string_rewrite_and_too_long_rewrite_rejected():
    assert not acceptable(CODE, None) and not acceptable(CODE, "limonene " * 100)


def test_empty_input():
    assert rewrite_reasons([], ask=lambda c: 1 / 0) == []
