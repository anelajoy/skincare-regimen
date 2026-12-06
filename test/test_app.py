"""Smoke tests for the Streamlit app (runs it headless). Run from the project folder:
    .venv/bin/python -m pytest test/test_app.py
"""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")
TIMEOUT = 120  # the first run checks every product, which takes a few seconds


def fresh_app():
    """Opens the app and moves past the welcome page."""
    at = AppTest.from_file(APP, default_timeout=TIMEOUT).run()
    at.button[0].click().run()
    return at


def test_the_welcome_page_says_what_the_app_is_for_and_has_a_start_button():
    at = AppTest.from_file(APP, default_timeout=TIMEOUT).run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "daily" in text and "cleanser" in text and "moisturizer" in text and "sunscreen" in text
    assert [b.label for b in at.button] == ["Get started"]


def test_the_page_loads_with_the_form_and_no_errors():
    at = fresh_app()
    assert not at.exception
    assert at.title[0].value == "Allergen-Aware Skincare Regimen Builder"
    assert at.button[0].label == "Build my regimen"


def test_pregnant_isotretinoin_shows_the_referral_and_no_products():
    at = fresh_app()
    at.selectbox[0].set_value("Pregnant")
    at.multiselect[0].set_value(["isotretinoin"])
    at.button[0].click().run()
    assert not at.exception
    assert len(at.error) == 1 and "clinician" in at.error[0].value
    assert not any("Cleanser" in m.value for m in at.markdown)


def test_a_normal_profile_lists_each_product_once_with_reasons():
    at = fresh_app()
    at.multiselect[1].set_value(["dry"])
    at.button[0].click().run()
    assert not at.exception
    assert [s.value for s in at.subheader] == ["Recommended products"]
    for label in ("Cleanser", "Moisturizer", "Sunscreen"):
        assert sum(f"**{label}:**" in m.value for m in at.markdown) == 1
    assert any(c.value.startswith("INCLUDED") for c in at.caption)


def test_an_unknown_prescription_is_sent_to_a_clinician():
    at = fresh_app()
    at.text_input[0].set_value("metformin")
    at.button[0].click().run()
    assert len(at.error) == 1


def test_describe_box_without_an_api_key_shows_an_error_and_the_form_still_works(monkeypatch):
    from regimen.llm import parser
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(parser, "load_env_file", lambda *a, **k: None)
    at = fresh_app()
    at.text_area[0].set_value("I am pregnant and use Retin-A").run()
    next(b for b in at.button if b.label == "Read my description").click().run()
    assert not at.exception
    assert any("ANTHROPIC_API_KEY" in e.value for e in at.error)
    at.selectbox[0].set_value("Pregnant")
    at.multiselect[0].set_value(["isotretinoin"])
    next(b for b in at.button if b.label == "Build my regimen").click().run()
    assert not at.exception
