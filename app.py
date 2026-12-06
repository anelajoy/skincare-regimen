"""Streamlit app: fill in a profile, get a safe cleanser, moisturizer and sunscreen with a reason for every choice.

Run from the project folder:
    .venv/bin/streamlit run app.py

All safety decisions are made by plain code in regimen/safety (never by an LLM). This file only
collects the answers, calls generate_regimen, and shows the result.
"""
from pathlib import Path

import pandas as pd
import streamlit as st

from regimen.data.ingredient_lists import curated_names
from regimen.data.lookup import NEEDS_LIST_MESSAGE, ProductIndex, resolve
from regimen.data.user_products import (
    PRODUCT_TYPES,
    add_product,
    list_from_label_text,
    load_user_products,
)
from regimen.generate import check_product, generate_regimen, load_concerns
from regimen.llm.parser import parse_profile
from regimen.safety.knowledge import load_members, load_rules

ROOT = Path(__file__).resolve().parent
PRODUCT_FILES = [ROOT / "data/processed/products_all.parquet", ROOT / "data/processed/products_raw.parquet"]
FREQUENCY_FILE = ROOT / "regimen/data/ingredient_frequency.csv"
DEMO_VOCABULARY_SIZE = 1000  # stand-in until the canonical ingredient list exists

PREGNANCY_CHOICES = {  # label shown -> code the gate understands
    "Not pregnant": "not_pregnant",
    "Pregnant": "pregnant",
    "Trying to conceive": "trying_to_conceive",
    "Breastfeeding": "breastfeeding",
    "Not sure": "unsure",
    "Prefer not to say": "prefer_not_to_say",
}
SLOT_LABELS = {"cleanser": "Cleanser", "moisturizer": "Moisturizer", "sunscreen": "Sunscreen"}


@st.cache_data
def load_products() -> pd.DataFrame:
    path = next(p for p in PRODUCT_FILES if p.exists())
    return pd.read_parquet(path)


@st.cache_data
def demo_vocabulary() -> list:
    """The most common ingredient names plus every name in the curated products, treated as
    'recognized' by the unknown-ingredient screen."""
    common = list(pd.read_csv(FREQUENCY_FILE)["ingredient"].head(DEMO_VOCABULARY_SIZE))
    return common + curated_names(load_products())


@st.cache_resource
def load_index() -> ProductIndex:
    """Our products plus the ones people added. The added ones are only for product questions: the
    regimen picks use load_products() alone."""
    return ProductIndex(pd.concat([load_products(), load_user_products()], ignore_index=True))


def split_commas(text: str) -> list:
    return [part.strip() for part in text.split(",") if part.strip()]


def profile_form():
    """Shows the questions; returns (profile, us_only) when the button is pressed, else None."""
    with st.form("profile"):
        pregnancy = st.selectbox("Are you pregnant or breastfeeding?", list(PREGNANCY_CHOICES))
        prescriptions = st.multiselect("Prescriptions or treatments you use", sorted(load_rules()))
        other = st.text_input("Another prescription (not in the list), separated by commas")
        concerns = st.multiselect("Skin concerns", sorted(load_concerns()))
        categories = st.multiselect("Ingredient groups to avoid", sorted(load_members("allergen_categories.csv", "category")))
        ingredients = st.text_input("Specific ingredients to avoid, separated by commas")
        us_only = st.checkbox("Only products sold in the US")
        submitted = st.form_submit_button("Build my regimen")
    if not submitted:
        return None
    profile = {"pregnancy_status": PREGNANCY_CHOICES[pregnancy],
               "prescriptions": prescriptions + split_commas(other),
               "concerns": concerns, "avoid_categories": categories,
               "avoid_ingredients": split_commas(ingredients)}
    return profile, us_only


def product_answer(check: dict):
    """Shows what check_product found, in plain words."""
    gate = check["gate"]
    if check["status"] is None:
        st.error(gate["message"])
        return
    if gate["action"] == "FLAG":
        st.warning(gate["message"])
    if check["status"] == "KEEP":
        st.success("Passes your safety checks: no ingredient you should avoid was found.")
    elif check["status"] == "EXCLUDE":
        st.error("Not recommended for you: " + "; ".join(check["reasons"]))
    else:
        st.warning("We could not fully check this list (" + "; ".join(check["reasons"]) + "). Treat it as unchecked.")
    for concern, found in check["helpful"].items():
        st.markdown(f"For **{concern}** skin: " + (("contains " + ", ".join(found)) if found
                    else "none of the ingredients we know help with this were found"))
    if check["irritants"]:
        st.caption("Possible irritants in the list: " + ", ".join(check["irritants"]))


def offer_to_save(i: int, name: str, text: str):
    """Let the person keep a product they pasted, so it is found next time."""
    st.markdown("**Save this product so we can find it next time?** It is kept on this computer, marked as "
                "added by a user and not verified, and only used to answer questions like this one. "
                "It is never used for the regimen picks.")
    brand = st.text_input("Brand", key=f"brand_{i}")
    product_name = st.text_input("Product name", value=name, key=f"pname_{i}")
    product_type = st.selectbox("Type", PRODUCT_TYPES, index=None, placeholder="Choose one", key=f"ptype_{i}")
    if st.button("Save this product", key=f"save_{i}"):
        saved = add_product(brand, product_name, product_type or "", text)
        if saved["ok"]:
            load_index.clear()
            st.session_state["flash"] = f"Saved {brand} {product_name}. It will be found from now on."
            st.rerun()
        st.error(saved["error"])


def product_questions(profile: dict, names: list):
    """For each product the person asked about: look it up, let them pick if unsure, ask them to
    paste the ingredient list if we do not have it, then check it against their profile."""
    index = load_index()
    st.markdown("**Products you asked about**")
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))
    for i, name in enumerate(names):
        st.markdown(f"*{name}*")
        result = resolve(index, name)
        if result["status"] == "AMBIGUOUS":
            none = "None of these (I will paste the ingredient list)"
            labels = {c["label"]: c["code"] for c in result["candidates"]}
            pick = st.selectbox("We found similar products. Is yours one of these?", [*labels, none], index=None,
                                placeholder="Choose one", key=f"pick_{i}")
            if pick is None:
                continue  # wait for the person to choose
            if pick == none:
                result = {"status": "NEEDS_LIST", "message": NEEDS_LIST_MESSAGE}
            else:
                result = resolve(index, name, chosen_code=labels[pick])
        pasted = None
        if result["status"] == "MATCHED":
            entry = index.by_code[result["code"]]
            raw = entry["raw"]
            st.caption(f"Found in our products: {result['matched_label']}"
                       + ("  (added by a user, not verified)" if entry["source"] == "user" else ""))
        else:  # NEEDS_LIST
            st.info(result["message"] + " You can paste the whole ingredients section of the label.")
            pasted = st.text_area("Ingredient list for this product", key=f"paste_{i}")
            if not pasted.strip():
                continue
            raw = list_from_label_text(pasted)
            checked = resolve(index, name, pasted_list=raw)
            if checked["status"] != "PASTED":
                st.warning(checked["message"])
                continue
            st.caption("Ingredients we read: " + raw)
        product_answer(check_product(raw, profile, extra_recognized=demo_vocabulary()))
        if pasted is not None:
            offer_to_save(i, name, pasted)


def text_mode():
    """Describe yourself in words. A language model reads the text; code checks what it returned.
    Returns (profile, us_only) when the button is pressed, else None."""
    text = st.text_area("Describe yourself (pregnancy or breastfeeding, prescriptions, skin concerns, allergies) "
                         "or ask about a product, for example: is Dr Althea 365 cream good for dry skin?")
    st.caption("Your text is sent to the Anthropic API to be read. Do not include your name or other identifying details.")
    if st.button("Read my description") and text.strip():
        with st.spinner("Reading..."):
            st.session_state["parsed"] = parse_profile(text)
    parsed = st.session_state.get("parsed")
    if parsed is None:
        return None
    if parsed["profile"] is None:
        st.error(parsed["error"] + " You can use the form instead.")
        return None

    profile = parsed["profile"]
    st.markdown("**What we understood** (check this before continuing)")
    st.json({**{k: v for k, v in profile.items() if k != "pregnancy_status"}, "products asked about": parsed.get("products", [])})
    for note in parsed["corrections"]:
        st.info(note)
    for key, names in parsed["ignored"].items():
        st.warning(f"Not recognized in {key}, so ignored: " + ", ".join(names))

    labels = list(PREGNANCY_CHOICES)
    codes = list(PREGNANCY_CHOICES.values())
    start = codes.index(profile["pregnancy_status"]) if profile["pregnancy_status"] else None
    choice = st.selectbox("Are you pregnant or breastfeeding? (please confirm)", labels, index=start, key="text_pregnancy")
    us_only = st.checkbox("Only products sold in the US", key="text_us_only")
    if parsed.get("products"):
        if choice is None:
            st.info("Answer the pregnancy question above, then we will check the products you asked about.")
        else:
            product_questions({**profile, "pregnancy_status": PREGNANCY_CHOICES[choice]}, parsed["products"])
    if st.button("Build my regimen from this"):
        if choice is None:
            st.error("Please answer the pregnancy question first.")
            return None
        return {**profile, "pregnancy_status": PREGNANCY_CHOICES[choice]}, us_only
    return None


def show_regimen(result: dict):
    gate = result["gate"]
    if gate["action"] == "REFER":
        st.error(gate["message"])
        with st.expander("Why"):
            st.write(gate["reasons"])
        return
    if gate["action"] == "FLAG":
        st.warning(gate["message"])
    if result["ignored_concerns"]:
        st.info("We did not recognize these concerns and ignored them: " + ", ".join(result["ignored_concerns"]))

    st.subheader("Recommended products")
    for slot, label in SLOT_LABELS.items():
        pick = result["picks"][slot]
        st.markdown(f"**{label}:** {pick['product'] or 'no safe product found'}")
        st.caption(pick["reason"] + ("; hand-curated product" if pick.get("curated") else ""))
        if pick.get("alternatives"):
            others = [a["product"] + (" (curated)" if a["curated"] else "") for a in pick["alternatives"]]
            st.caption("Other safe options: " + "; ".join(others))

    if result["prescriptions"]:
        with st.expander("Notes for your prescriptions"):
            for note in result["prescriptions"]:
                st.markdown(f"**{note['active']}**: {note['guidance']}")
                st.caption("Risk flags: " + note["risk_flags"])

    decisions = result["decisions"]
    with st.expander("Why were other products left out?"):
        st.write(decisions["status"].value_counts().rename("products"))
        left_out = decisions[decisions["status"] != "KEEP"]
        slot = st.selectbox("Show left-out products for", list(SLOT_LABELS), format_func=SLOT_LABELS.get)
        shown = left_out[left_out["product_type"] == slot][["brand", "product_name", "status", "reasons"]]
        st.dataframe(shown.head(200), hide_index=True)


def welcome_page():
    """The first page: says what the app is for. The button moves on to the questions."""
    st.markdown("This tool recommends the three products of a **daily** routine:")
    st.markdown("- a **cleanser**\n- a **moisturizer**\n- a **sunscreen**")
    st.markdown("Tell us about your skin, your allergies and any prescriptions you use. We leave out every product "
                "with an ingredient you should avoid, and if a prescription needs a clinician's advice we say so "
                "instead of recommending products. These safety decisions are made by plain code, never by an AI model.")
    st.markdown("It is not for treating acne, eczema or any other condition, and it does not recommend serums, "
                "masks or other extra steps.")
    if st.button("Get started"):
        st.session_state["started"] = True
        st.rerun()


def main():
    st.set_page_config(page_title="Allergen-Aware Skincare Regimen Builder")
    st.title("Allergen-Aware Skincare Regimen Builder")
    st.caption("Course project prototype. Not medical advice: ask a clinician or pharmacist about your prescriptions.")

    if not st.session_state.get("started"):
        welcome_page()
        return

    st.markdown("#### Fill in a form")
    answered = profile_form()
    st.markdown("#### Or describe in your own words")
    described = text_mode()  # always drawn, so the section stays on the page after the form is used
    answered = answered or described
    if answered is not None:
        profile, us_only = answered
        with st.spinner("Checking products..."):
            st.session_state["result"] = generate_regimen(load_products(), profile, extra_recognized=demo_vocabulary(),
                                                          us_only=us_only)
    if "result" in st.session_state:
        show_regimen(st.session_state["result"])

    st.divider()
    st.caption("Demo note: the screen for unknown ingredients treats the 1,000 most common ingredient names, "
               "plus every name in the curated products, as recognized, until the canonical ingredient list is added.")


main()
