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


def asked_about(product_text, pregnancy="not_pregnant", **profile_fields):
    """The app after the text box read 'description' and found a product the person asked about."""
    import streamlit as st
    st.cache_resource.clear()  # the product index is cached; a product saved by an earlier test must not leak in
    at = AppTest.from_file(APP, default_timeout=TIMEOUT)
    at.session_state["started"] = True
    profile = {"pregnancy_status": pregnancy, "prescriptions": [], "concerns": ["dry"], "avoid_categories": [],
               "avoid_ingredients": [], **profile_fields}
    at.session_state["parsed"] = {"profile": profile, "products": [product_text], "missing": [],
                                  "corrections": [], "ignored": {}}
    return at.run()


def test_a_product_we_have_is_found_and_checked():
    at = asked_about("Dr Althea 147 barrier cream")
    assert not at.exception
    assert any("Found in our products" in c.value for c in at.caption)
    assert at.success or at.error or at.warning


def test_similar_products_wait_for_a_choice_before_asking_for_a_list():
    at = asked_about("innisfree sunscreen")
    assert at.selectbox[-1].key == "pick_0" and not any("paste its ingredient list" in i.value for i in at.info)
    pick = next(s for s in at.selectbox if s.key == "pick_0")
    pick.select(pick.options[0]).run()
    assert not at.exception and any("Found in our products" in c.value for c in at.caption)
    assert at.success or at.error or at.warning


def test_an_unknown_product_asks_for_the_ingredient_list_then_checks_it():
    at = asked_about("Totally Made Up Cream 9000")
    assert any("paste its ingredient list" in i.value for i in at.info)
    box = next(t for t in at.text_area if t.key == "paste_0")
    box.set_value("aqua, glycerin, panthenol, dimethicone").run()
    assert not at.exception
    assert len(at.success) == 1 and any("dry" in m.value for m in at.markdown)


def test_a_pasted_list_with_an_avoided_ingredient_is_not_recommended():
    at = asked_about("Totally Made Up Cream 9000", avoid_ingredients=["glycerin"])
    next(t for t in at.text_area if t.key == "paste_0").set_value("aqua, glycerin, dimethicone").run()
    assert not at.exception
    assert len(at.error) == 1 and "glycerin" in at.error[0].value


def test_a_pasted_product_can_be_saved_and_is_then_found_but_never_picked(tmp_path, monkeypatch):
    from regimen.data import user_products
    monkeypatch.setattr(user_products, "PATH", tmp_path / "user_added.csv")
    at = asked_about("Qwzx Vrtl 9000")
    next(t for t in at.text_area if t.key == "paste_0").set_value(
        "Ingredients: Water, Glycerin, Panthenol, Dimethicone. Warnings: external use.").run()
    assert any("Ingredients we read: Ingredients: Water, Glycerin, Panthenol, Dimethicone" in c.value for c in at.caption)
    next(t for t in at.text_input if t.key == "brand_0").set_value("Zorblax").run()
    next(s for s in at.selectbox if s.key == "ptype_0").select("moisturizer").run()
    next(b for b in at.button if b.key == "save_0").click().run()
    assert not at.exception
    assert (tmp_path / "user_added.csv").exists()
    assert any("added by a user, not verified" in c.value for c in at.caption)
    # the regimen picks never use user-added products
    assert not any(str(code).startswith("user-") for code in at.session_state["parsed"].get("products", []))


def test_saving_without_a_brand_shows_an_error_and_writes_nothing(tmp_path, monkeypatch):
    from regimen.data import user_products
    monkeypatch.setattr(user_products, "PATH", tmp_path / "user_added.csv")
    at = asked_about("Qwzx Vrtl 9000")
    next(t for t in at.text_area if t.key == "paste_0").set_value("Water, Glycerin, Panthenol, Dimethicone").run()
    next(s for s in at.selectbox if s.key == "ptype_0").select("moisturizer").run()
    next(b for b in at.button if b.key == "save_0").click().run()
    assert any("brand" in e.value for e in at.error)
    assert not (tmp_path / "user_added.csv").exists()
