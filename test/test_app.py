"""Smoke tests for the Streamlit app (runs it headless). Run from the project folder:
    .venv/bin/python -m pytest test/test_app.py
"""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")
TIMEOUT = 120  # the first run checks every product, which takes a few seconds


@pytest.fixture(autouse=True)
def private_data_files(tmp_path, monkeypatch):
    """The app writes to data/unknown_prescriptions.csv and data/user_added.csv; tests must never touch the real ones."""
    from regimen.data import unknown_prescriptions, user_products
    monkeypatch.setattr(unknown_prescriptions, "PATH", tmp_path / "unknown_prescriptions.csv")
    monkeypatch.setattr(user_products, "PATH", tmp_path / "user_added.csv")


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


def press(at, label):
    """Click the button with this label and run the app."""
    return next(b for b in at.button if b.label == label).click().run()


def test_the_page_loads_with_the_description_box_and_the_form_together():
    at = fresh_app()
    assert not at.exception
    assert at.title[0].value == "Allergen-Aware Skincare Regimen Builder"
    assert [b.label for b in at.button] == ["Read my description", "Next: my regimen"]
    assert at.selectbox[0].value is None  # no pregnancy answer is assumed


def test_building_without_a_pregnancy_answer_asks_for_it():
    at = press(fresh_app(), "Next: my regimen")
    assert any("pregnancy question" in e.value for e in at.error)
    assert not any("**Cleanser:**" in m.value for m in at.markdown)


def test_pregnant_isotretinoin_shows_the_referral_and_no_products():
    at = fresh_app()
    at.selectbox[0].set_value("Pregnant")
    at.multiselect[0].set_value(["isotretinoin"]).run()
    assert not at.exception
    assert len(at.error) == 1 and "clinician" in at.error[0].value
    assert any("isotretinoin" in m.value for m in at.markdown)  # the reason is shown with it
    assert "Next: my regimen" not in [b.label for b in at.button]  # no regimen for a referral
    assert not any("Cleanser" in m.value for m in at.markdown)


def test_a_normal_profile_lists_each_product_once_with_reasons():
    at = fresh_app()
    at.selectbox[0].set_value("Not pregnant")
    at.multiselect[1].set_value(["dry"])
    at = press(at, "Next: my regimen")
    assert not at.exception
    assert [s.value for s in at.subheader] == ["Recommended products"]
    for label in ("Cleanser", "Moisturizer", "Sunscreen"):
        assert sum(f"**{label}:**" in m.value for m in at.markdown) == 1
    assert any(c.value.startswith("INCLUDED") for c in at.caption)


def test_an_unknown_prescription_is_sent_to_a_clinician():
    at = fresh_app()
    at.selectbox[0].set_value("Not pregnant")
    at.text_input[0].set_value("metformin").run()
    assert len(at.error) == 1


def test_describe_box_without_an_api_key_shows_an_error_and_the_form_still_works(monkeypatch):
    from regimen.llm import parser
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(parser, "load_env_file", lambda *a, **k: None)
    at = fresh_app()
    at.text_area[0].set_value("I am pregnant and use Retin-A").run()
    at = press(at, "Read my description")
    assert not at.exception
    assert any("ANTHROPIC_API_KEY" in e.value for e in at.error)
    at.selectbox[0].set_value("Pregnant")
    at.multiselect[0].set_value(["isotretinoin"])
    at = press(at, "Next: my regimen")
    assert not at.exception


def test_reading_a_description_fills_in_the_form_and_leaves_an_unstated_pregnancy_blank(monkeypatch):
    from regimen.llm import parser
    reply = {"profile": {"pregnancy_status": None, "prescriptions": ["tretinoin", "metformin"], "concerns": ["dry"],
                         "avoid_categories": ["fragrance"], "avoid_ingredients": ["limonene"]},
             "products": [], "missing": ["pregnancy_status"], "corrections": [], "ignored": {}}
    monkeypatch.setattr(parser, "parse_profile", lambda text: reply)
    at = fresh_app()
    at.text_area[0].set_value("anything").run()
    at = press(at, "Read my description")
    assert not at.exception
    assert at.selectbox[0].value is None
    assert at.multiselect[0].value == ["tretinoin"] and at.text_input[0].value == "metformin"
    assert at.multiselect[1].value == ["dry"] and at.multiselect[2].value == ["fragrance"]
    assert at.text_input[1].value == "limonene"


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
    at.session_state["f_pregnancy"] = {"not_pregnant": "Not pregnant", "pregnant": "Pregnant"}[pregnancy]
    at.session_state["f_concerns"] = profile["concerns"]
    at.session_state["f_ingredients"] = ", ".join(profile["avoid_ingredients"])
    at.session_state["f_prescriptions"] = profile["prescriptions"]
    return at.run()


def paste_and_check(at, text, key="0"):
    """Paste an ingredient list for the product asked about, then press 'Check this list' (nothing is checked before)."""
    next(t for t in at.text_area if t.key == f"paste_{key}").set_value(text).run()
    return next(b for b in at.button if b.key == f"check_{key}").click().run()


def test_a_pasted_list_is_not_checked_until_check_this_list_is_pressed():
    at = asked_about("Totally Made Up Cream 9000")
    box = lambda: next(t for t in at.text_area if t.key == "paste_0")
    at = box().set_value("aqua, glycerin, dimethicone").run()
    assert len(at.success) == 0 and len(at.error) == 0
    assert any("Check this list" in c.value for c in at.caption)
    at = next(b for b in at.button if b.key == "check_0").click().run()
    assert len(at.success) == 1
    assert "Next: my regimen" in [b.label for b in at.button]  # still on the same page, ready for the regimen
    at = box().set_value("aqua, glycerin, panthenol").run()
    assert len(at.success) == 0  # an edited list has to be checked again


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
    paste_and_check(at, "aqua, glycerin, panthenol, dimethicone")
    assert not at.exception
    assert len(at.success) == 1 and any("dry" in m.value for m in at.markdown)


def test_a_pasted_list_with_an_avoided_ingredient_is_not_recommended():
    at = asked_about("Totally Made Up Cream 9000", avoid_ingredients=["glycerin"])
    paste_and_check(at, "aqua, glycerin, dimethicone")
    assert not at.exception
    assert len(at.error) == 1 and "glycerin" in at.error[0].value


def test_a_pasted_product_can_be_saved_and_is_then_found_but_never_picked(tmp_path, monkeypatch):
    from regimen.data import user_products
    monkeypatch.setattr(user_products, "PATH", tmp_path / "user_added.csv")
    at = asked_about("Qwzx Vrtl 9000")
    paste_and_check(at, "Ingredients: Water, Glycerin, Panthenol, Dimethicone. Warnings: external use.")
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
    paste_and_check(at, "Water, Glycerin, Panthenol, Dimethicone")
    next(s for s in at.selectbox if s.key == "ptype_0").select("moisturizer").run()
    next(b for b in at.button if b.key == "save_0").click().run()
    assert any("brand" in e.value for e in at.error)
    assert not (tmp_path / "user_added.csv").exists()


def test_an_unknown_prescription_is_logged_explained_and_can_ask_for_an_email(tmp_path):
    from regimen.data.unknown_prescriptions import load_requests
    at = fresh_app()
    at.selectbox[0].set_value("Not pregnant")
    at.text_input[0].set_value("metformin").run()
    assert not at.exception
    assert len(at.error) == 1  # the clinician referral stays
    assert any("do not have metformin in our rules yet" in i.value for i in at.info)
    assert [(r["prescription"], r["email"]) for r in load_requests()] == [("metformin", "")]
    next(t for t in at.text_input if t.key == "notify_email").set_value("not an email").run()
    at = press(at, "Email me when it is added")
    assert any("valid email" in e.value for e in at.error)
    next(t for t in at.text_input if t.key == "notify_email").set_value("Pat@Example.com").run()
    at = press(at, "Email me when it is added")
    assert any("We will email you" in x.value for x in at.success)
    assert [(r["prescription"], r["email"]) for r in load_requests()] == [("metformin", ""), ("metformin", "pat@example.com")]


def test_known_prescriptions_are_not_logged():
    from regimen.data.unknown_prescriptions import load_requests
    at = fresh_app()
    at.selectbox[0].set_value("Not pregnant")
    at.multiselect[0].set_value(["tretinoin"])
    press(at, "Next: my regimen")
    assert load_requests() == []


def with_history(worked=None, reacted=None):
    """The app after the form is answered ('Not pregnant'), with the two history boxes filled in."""
    import streamlit as st
    st.cache_resource.clear()
    at = fresh_app()
    at.selectbox[0].set_value("Not pregnant")
    if worked:
        next(t for t in at.text_area if t.key == "h_worked").set_value(worked)
    if reacted:
        next(t for t in at.text_area if t.key == "h_reacted").set_value(reacted)
    return at.run()


def paste(at, key, text):
    return next(t for t in at.text_area if t.key == key).set_value(text).run()


def two_products_with_a_fragrance_culprit():
    at = with_history("Qwzx Calm Gel", "Qwzx Scented Gel")
    at = paste(at, "paste_tolerated_0", "aqua, glycerin, dimethicone, panthenol")
    return paste(at, "paste_reacted_0", "aqua, parfum, glycerin, dimethicone")


def test_a_reacted_product_ranks_its_ingredients_and_lists_a_patch_test_order():
    at = two_products_with_a_fragrance_culprit()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Patch-test these first" in text and "parfum" in text
    assert next(r for r in at.radio if r.key == "suspect_parfum").value == "Watch"  # soft constraint by default


def test_only_tolerated_products_give_no_suspects():
    at = paste(with_history("Qwzx Calm Gel"), "paste_tolerated_0", "aqua, glycerin, dimethicone, panthenol")
    assert not any("Patch-test" in m.value for m in at.markdown)
    assert not at.radio


def test_a_confirmed_suspect_becomes_a_hard_constraint_in_the_regimen():
    import pandas as pd
    at = two_products_with_a_fragrance_culprit()
    next(r for r in at.radio if r.key == "suspect_parfum").set_value("Avoid for good").run()
    at = press(at, "Next: my regimen")
    assert not at.exception
    products = pd.read_parquet("data/processed/products_all.parquet").set_index("code")
    picks = at.session_state["plan"]["result"]["picks"]
    for slot in ("cleanser", "moisturizer", "sunscreen"):
        assert "parfum" not in products.loc[picks[slot]["code"], "ingredients_raw"].lower()
    decisions = at.session_state["plan"]["result"]["decisions"]
    fragrance_kept = decisions[decisions.status == "KEEP"].code.map(products.ingredients_raw).str.lower().str.contains("parfum")
    assert not fragrance_kept.any()  # nothing with parfum survives, not only the picks


def test_a_dismissed_suspect_is_not_avoided():
    at = two_products_with_a_fragrance_culprit()
    next(r for r in at.radio if r.key == "suspect_parfum").set_value("Dismiss").run()
    at = press(at, "Next: my regimen")
    decisions = at.session_state["plan"]["result"]["decisions"]
    assert (decisions.status == "KEEP").sum() > 0 and not at.exception


def test_a_retinoid_user_is_reminded_that_burning_can_be_irritation_not_allergy():
    at = with_history(reacted="Qwzx Scented Gel")
    at.multiselect[0].set_value(["tretinoin"]).run()
    at = paste(at, "paste_reacted_0", "aqua, parfum, glycerin, dimethicone")
    next(s for s in at.selectbox if s.key == "symptom_0").select("burning or stinging").run()
    assert any("retinoid" in c.value and "irritation" in c.value for c in at.caption)


def test_a_referral_says_why_on_the_details_page_and_asks_no_product_questions():
    at = asked_about("Totally Made Up Cream 9000", pregnancy="pregnant", prescriptions=["isotretinoin"])
    assert not at.exception
    assert len(at.error) == 1 and "clinician" in at.error[0].value
    assert any("isotretinoin" in m.value for m in at.markdown)
    assert not any(t.key == "paste_0" for t in at.text_area)


def test_the_details_page_has_two_tabs_and_the_regimen_opens_on_its_own_page_with_back():
    at = asked_about("Totally Made Up Cream 9000", concerns=["dry"])
    assert [t.label for t in at.tabs] == ["Describe yourself", "What you may react to"]
    paste_and_check(at, "aqua, glycerin, dimethicone")
    assert len(at.success) == 1
    next(s for s in at.selectbox if s.key == "slot_0").select("moisturizer").run()
    at = press(at, "Next: my regimen")
    assert not at.exception
    assert not at.tabs  # the details page is gone
    assert any(m.value.startswith("**Moisturizer:** Totally Made Up Cream 9000") for m in at.markdown)
    assert any(c.value.startswith("YOUR_PRODUCT") for c in at.caption)
    assert sum("**Cleanser:**" in m.value for m in at.markdown) == 1
    at = press(at, "Back")
    assert [t.label for t in at.tabs] == ["Describe yourself", "What you may react to"]
    assert next(t for t in at.text_area if t.key == "paste_0").value == "aqua, glycerin, dimethicone"  # kept


def test_a_flagged_product_is_left_out_with_its_reason_but_the_regimen_is_still_built():
    at = asked_about("Totally Made Up Cream 9000", avoid_ingredients=["glycerin"])
    paste_and_check(at, "aqua, glycerin, dimethicone")
    at = press(at, "Next: my regimen")
    assert not at.exception
    assert any("Totally Made Up Cream 9000 was left out" in w.value and "glycerin" in w.value for w in at.warning)
    assert not any("Totally Made Up Cream 9000" in m.value and m.value.startswith("**") for m in at.markdown)
    assert sum("**Cleanser:**" in m.value for m in at.markdown) == 1
