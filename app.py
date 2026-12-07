"""Streamlit app: fill in a profile, get a safe cleanser, moisturizer and sunscreen with a reason for every choice.

Run from the project folder:
    .venv/bin/streamlit run app.py

All safety decisions are made by plain code in regimen/safety (never by an LLM). This file only
collects the answers, calls generate_regimen, and shows the result.
"""
import random
from pathlib import Path

import pandas as pd
import streamlit as st

from regimen.data.ingredient_lists import curated_names, load_pool
from regimen.data.lookup import NEEDS_LIST_MESSAGE, ProductIndex, resolve
from regimen.data.unknown_prescriptions import (
    is_valid_email,
    not_in_rules,
    save_requests,
)
from regimen.data.user_products import (
    PRODUCT_TYPES,
    add_product,
    list_from_label_text,
    load_user_products,
)
from regimen.generate import SLOTS, check_product, generate_regimen, load_concerns
from regimen.inference.discovery import (
    SUSPECTS_SHOWN,
    SYMPTOMS,
    TIMINGS,
    add_confirmed,
    apply_decisions,
    pool_share,
    reaction_note,
)
from regimen.inference.scorer import known_allergens, rank_suspects
from regimen.llm.explain import rewrite_reasons
from regimen.llm.parser import parse_profile
from regimen.safety.gate import check_gate
from regimen.safety.knowledge import load_canonical_names, load_members, load_rules

ROOT = Path(__file__).resolve().parent
PRODUCT_FILES = [ROOT / "data/processed/products_all.parquet", ROOT / "data/processed/products_raw.parquet"]
FREQUENCY_FILE = ROOT / "regimen/data/ingredient_frequency.csv"
COMMON_NAMES = 1000  # the most common names in our data also count: labels often use informal spellings
MAX_HISTORY_PRODUCTS = 6     # per list, so the page stays short

PREGNANCY_CHOICES = {  # label shown -> code the gate understands
    "Not pregnant": "not_pregnant",
    "Pregnant": "pregnant",
    "Trying to conceive": "trying_to_conceive",
    "Breastfeeding": "breastfeeding",
    "Not sure": "unsure",
    "Prefer not to say": "prefer_not_to_say",
}
SLOT_LABELS = {"cleanser": "Cleanser", "moisturizer": "Moisturizer", "sunscreen": "Sunscreen"}
# Streamlit forgets a widget's answer when the widget is not on the page for a run (for example while the
# regimen page is shown), so the answers on the details page are copied aside and put back on Back.
KEPT_KEYS = ("d_", "f_", "h_", "suspect_", "symptom_", "timing_", "pick_", "paste_", "brand_", "pname_", "ptype_", "slot_")


@st.cache_data
def load_products() -> pd.DataFrame:
    path = next(p for p in PRODUCT_FILES if p.exists())
    return pd.read_parquet(path)


@st.cache_data
def demo_vocabulary() -> list:
    """Every name the unknown-ingredient screen treats as recognized: the EU glossary of official
    names, the most common names in our data, and every name in the curated products."""
    common = list(pd.read_csv(FREQUENCY_FILE)["ingredient"].head(COMMON_NAMES))
    return load_canonical_names() + common + curated_names(load_products())


@st.cache_resource
def load_index() -> ProductIndex:
    """Our products plus the ones people added. The added ones are only for product questions: the
    regimen picks use load_products() alone."""
    return ProductIndex(pd.concat([load_products(), load_user_products()], ignore_index=True))


def split_commas(text: str) -> list:
    return [part.strip() for part in text.split(",") if part.strip()]


def profile_fields():
    """The questions. Each answer lives in session_state under its key, so reading a description can
    fill them in. Returns (profile, us_only); the pregnancy answer is None until the person gives one."""
    st.markdown("#### Your details")
    pregnancy = st.selectbox("Are you pregnant or breastfeeding?", list(PREGNANCY_CHOICES), index=None,
                             placeholder="Choose one", key="f_pregnancy")
    prescriptions = st.multiselect("Prescriptions or treatments you use", sorted(load_rules()), key="f_prescriptions")
    other = st.text_input("Another prescription (not in the list), separated by commas", key="f_other")
    concerns = st.multiselect("Skin concerns", sorted(load_concerns()), key="f_concerns")
    categories = st.multiselect("Ingredient groups to avoid", sorted(load_members("allergen_categories.csv", "category")),
                                key="f_categories")
    ingredients = st.text_input("Specific ingredients to avoid, separated by commas", key="f_ingredients")
    us_only = st.checkbox("Only products sold in the US", key="f_us_only")
    profile = {"pregnancy_status": PREGNANCY_CHOICES.get(pregnancy),
               "prescriptions": prescriptions + split_commas(other),
               "concerns": concerns, "avoid_categories": categories,
               "avoid_ingredients": split_commas(ingredients)}
    return profile, us_only


@st.cache_data(show_spinner=False)
def explain(codes: tuple) -> list:
    """Plain-words versions of reason codes (display only; the decision was already made in code).
    Falls back to the code text when there is no API key or a rewrite fails its checks."""
    return rewrite_reasons(list(codes))


def reason_text(codes: list) -> str:
    """The rewritten reasons, each followed by its original code in brackets."""
    return "; ".join(r["text"] + (f" [{r['code']}]" if r["rewritten"] else "") for r in explain(tuple(codes)))


def show_referral(gate: dict):
    """The referral message, then WHY, in plain words with the original code under each reason."""
    st.error(gate["message"])
    for r in explain(tuple(gate["reasons"])):
        st.write(r["text"])
        if r["rewritten"]:
            st.caption(r["code"])


def product_answer(check: dict):
    """Shows what check_product found, in plain words."""
    gate = check["gate"]
    if check["status"] is None:
        show_referral(gate)
        return
    if gate["action"] == "FLAG":
        st.warning(gate["message"])
    if check["status"] == "KEEP":
        st.success("Passes your safety checks: no ingredient you should avoid was found.")
    elif check["status"] == "EXCLUDE":
        st.error("Not recommended for you: " + reason_text(check["reasons"]))
    else:
        st.warning("We could not fully check this list (" + reason_text(check["reasons"]) + "). Treat it as unchecked.")
    for concern, found in check["helpful"].items():
        st.markdown(f"For **{concern}** skin: " + (("contains " + ", ".join(found)) if found
                    else "none of the ingredients we know help with this were found"))
    if check["suspects_found"]:
        st.warning("Contains an ingredient you are watching: " + ", ".join(check["suspects_found"]))
    if check["irritants"]:
        st.caption("Possible irritants in the list: " + ", ".join(check["irritants"]))


def offer_to_save(i: int, name: str, text: str):
    """Let the person keep a product they pasted, so it is found next time."""
    st.markdown("**Save this product so we can find it next time?** It is kept on this computer, marked as "
                "added by a user and not verified, and only used to answer questions like this one. "
                "It is never used for the regimen picks.")
    brand = st.text_input("Brand", key=f"brand_{i}")
    st.session_state.setdefault(f"pname_{i}", name)  # the box starts with what they typed; not a default value,
    product_name = st.text_input("Product name", key=f"pname_{i}")  # because the kept answers also set it
    product_type = st.selectbox("Type", PRODUCT_TYPES, index=None, placeholder="Choose one", key=f"ptype_{i}")
    if st.button("Save this product", key=f"save_{i}"):
        saved = add_product(brand, product_name, product_type or "", text)
        if saved["ok"]:
            load_index.clear()
            st.session_state["flash"] = f"Saved {brand} {product_name}. It will be found from now on."
            st.rerun()
        st.error(saved["error"])


def resolve_with_ui(index: ProductIndex, name: str, key: str, confirm: bool = False):
    """Find the ingredient list of one product the person named: look it up, let them pick if we found
    several similar ones, ask them to paste the label if we do not have it. Returns None while we wait for
    them, else {"raw", "ingredients" (standard names), "pasted" (their text, or None)}.
    confirm=True: a pasted list is only read after the person presses "Check this list" (and again if they edit it)."""
    result = resolve(index, name)
    if result["status"] == "AMBIGUOUS":
        none = "None of these (I will paste the ingredient list)"
        labels = {c["label"]: c["code"] for c in result["candidates"]}
        pick = st.selectbox("We found similar products. Is yours one of these?", [*labels, none], index=None,
                            placeholder="Choose one", key=f"pick_{key}")
        if pick is None:
            return None  # wait for the person to choose
        if pick == none:
            result = {"status": "NEEDS_LIST", "message": NEEDS_LIST_MESSAGE}
        else:
            result = resolve(index, name, chosen_code=labels[pick])
    if result["status"] == "MATCHED":
        entry = index.by_code[result["code"]]
        st.caption(f"Found in our products: {result['matched_label']}"
                   + ("  (added by a user, not verified)" if entry["source"] == "user" else ""))
        return {"raw": entry["raw"], "ingredients": result["ingredients"], "pasted": None,
                "label": result["matched_label"], "type": entry.get("product_type")}
    st.info(result["message"] + " You can paste the whole ingredients section of the label.")
    pasted = st.text_area("Ingredient list for this product", key=f"paste_{key}")
    if not pasted.strip():
        return None
    if confirm:
        if st.button("Check this list", key=f"check_{key}"):
            st.session_state[f"checked_{key}"] = pasted
        if st.session_state.get(f"checked_{key}") != pasted:
            st.caption("Press \"Check this list\" to see whether it passes your safety checks.")
            return None
    raw = list_from_label_text(pasted)
    checked = resolve(index, name, pasted_list=raw)
    if checked["status"] != "PASTED":
        st.warning(checked["message"])
        return None
    st.caption("Ingredients we read: " + raw)
    return {"raw": raw, "ingredients": checked["ingredients"], "pasted": pasted, "label": name, "type": None}


def slot_for(found: dict, i: int):
    """Which of the three routine slots a product that passed belongs to (None until we know)."""
    if found["type"] in SLOT_LABELS:
        st.caption(f"It counts as your {found['type']} in the regimen.")
        return found["type"]
    pick = st.selectbox("Which part of your routine is it?", list(SLOT_LABELS), format_func=SLOT_LABELS.get,
                        index=None, placeholder="Choose one", key=f"slot_{i}")
    if pick is None:
        st.caption("Choose its type to include it in your regimen.")
    return pick


def product_questions(profile: dict, names: list, suspects=()) -> list:
    """For each product the person asked about: find its ingredients, then check it against their profile.
    Returns one outcome per checked product: {name, status, reasons, slot (only for a product that passed)}."""
    index = load_index()
    st.markdown("**Products you asked about**")
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))
    outcomes = []
    for i, name in enumerate(names):
        st.markdown(f"*{name}*")
        found = resolve_with_ui(index, name, str(i), confirm=True)
        if found is None:
            continue
        check = check_product(found["raw"], profile, extra_recognized=demo_vocabulary(), suspects=suspects)
        product_answer(check)
        outcomes.append({"name": found["label"], "status": check["status"], "reasons": check["reasons"],
                         "slot": slot_for(found, i) if check["status"] == "KEEP" else None})
        if found["pasted"] is not None:
            offer_to_save(i, name, found["pasted"])
    return outcomes


@st.cache_data
def pool_ingredient_share() -> dict:
    return pool_share(load_pool())


def history_lines(text: str) -> list:
    return [line.strip() for line in text.splitlines() if line.strip()][:MAX_HISTORY_PRODUCTS]


def discovery_section(prescriptions: list) -> tuple:
    """Optional: products that worked and products that gave a reaction. The scorer ranks the ingredients
    most likely responsible and the person decides about each one. Returns (watching, confirmed):
    watching = soft constraints (products with them are scored down and flagged),
    confirmed = hard constraints (they join the avoid list)."""
    st.markdown("#### Find what you may react to (optional)")
    st.caption("List products that worked for you and products that gave you a reaction, one per line. "
               "We rank the ingredients that may be responsible. This is a ranking of possibilities from "
               "your own list, not a diagnosis.")
    worked = st.text_area("Products that worked for you (one per line)", key="h_worked")
    reacted = st.text_area("Products that gave you a reaction (one per line)", key="h_reacted")
    index = load_index()
    history = []
    for kind, text in (("tolerated", worked), ("reacted", reacted)):
        for i, name in enumerate(history_lines(text)):
            st.markdown(f"*{name}* ({'worked' if kind == 'tolerated' else 'gave a reaction'})")
            found = resolve_with_ui(index, name, f"{kind}_{i}")
            if kind == "reacted":  # irritation (for example from a retinoid) can look like an allergy
                symptom = st.selectbox("What happened?", SYMPTOMS, index=None, placeholder="Choose one",
                                       key=f"symptom_{i}")
                timing = st.selectbox("When did it start?", TIMINGS, index=None, placeholder="Choose one",
                                      key=f"timing_{i}")
                if symptom and reaction_note(symptom, timing or "", prescriptions):
                    st.caption(reaction_note(symptom, timing or "", prescriptions))
            if found is not None:
                history.append((found["ingredients"], kind))
    if not any(label == "reacted" for _, label in history):
        return [], []

    result = rank_suspects(history, random.Random(0), pool_share=pool_ingredient_share(), known=known_allergens())
    if result["abstain"]:
        st.info(f"There is not enough history to narrow this down ({result['reason']}). "
                "Add more products that worked or gave you a reaction.")
        return [], []
    st.markdown("**Ingredients you may react to, most likely first**")
    st.markdown("Patch-test these first: " + ", ".join(f"**{n}**" for n in result["patch_test"]))
    st.caption("Test one at a time on a small patch of skin, and ask a clinician or pharmacist if you are unsure.")
    labels = {"Watch": "watch", "Avoid for good": "confirm", "Dismiss": "dismiss"}
    decisions = {}
    for name, score in result["ranking"][:SUSPECTS_SHOWN]:
        left, right = st.columns([2, 3])
        left.markdown(f"**{name}** (score {score:.2f})")
        choice = right.radio(f"What should we do about {name}?", list(labels), horizontal=True,
                             label_visibility="collapsed", key=f"suspect_{name}")
        decisions[name] = labels[choice]
    watching, confirmed = apply_decisions(decisions)
    st.caption("Watch: products with it are ranked lower and flagged. Avoid for good: products with it are left "
               "out completely. Dismiss: ignored.")
    return watching, confirmed


def fill_form(profile: dict):
    """Put what the description said into the form's answers (the person can still change them).
    A pregnancy status the text did not state is left blank, so the person has to answer it."""
    rules = set(load_rules())
    labels = {code: label for label, code in PREGNANCY_CHOICES.items()}
    st.session_state["f_pregnancy"] = labels.get(profile["pregnancy_status"])
    st.session_state["f_prescriptions"] = [d for d in profile["prescriptions"] if d in rules]
    st.session_state["f_other"] = ", ".join(d for d in profile["prescriptions"] if d not in rules)
    st.session_state["f_concerns"] = profile["concerns"]
    st.session_state["f_categories"] = profile["avoid_categories"]
    st.session_state["f_ingredients"] = ", ".join(profile["avoid_ingredients"])


def describe_box():
    """Describe yourself in words. A language model reads the text and code checks what it returned;
    the answers are then filled into the form below, where the person can correct them."""
    st.markdown("#### Describe yourself, or fill in the form below")
    text = st.text_area("Describe yourself (pregnancy or breastfeeding, prescriptions, skin concerns, allergies) "
                        "or ask about a product, for example: is Dr Althea 365 cream good for dry skin?", key="d_text")
    st.caption("Your text is sent to the Anthropic API to be read. Do not include your name or other identifying details.")
    if st.button("Read my description") and text.strip():
        with st.spinner("Reading..."):
            st.session_state["parsed"] = parse_profile(text)
        if st.session_state["parsed"]["profile"] is not None:
            fill_form(st.session_state["parsed"]["profile"])
    parsed = st.session_state.get("parsed")
    if parsed is None:
        return
    if parsed["profile"] is None:
        st.error(parsed["error"] + " You can fill in the form below instead.")
        return
    st.info("We filled in the form below from your description. Check it and change anything that is wrong.")
    for note in parsed["corrections"]:
        st.info(note)
    for key, names in parsed["ignored"].items():
        st.warning(f"Not recognized in {key}, so ignored: " + ", ".join(names))


def unknown_prescription_notice(names: list):
    """Shown when a prescription is not in our rules. The gate still sends the person to a clinician;
    this only explains it kindly and offers an email when we add it."""
    st.info(f"We do not have {', '.join(names)} in our rules yet, so we cannot check it. We have added it to a "
            "list to review. Please ask a clinician or pharmacist about it.")
    email = st.text_input("Want an email when we add it? (optional)", key="notify_email")
    st.caption("Your email is kept on this computer only to tell you about this prescription. "
               "It is not used for anything else.")
    if st.button("Email me when it is added", key="notify_button"):
        if not is_valid_email(email):
            st.error("Please enter a valid email address.")
        else:
            save_requests(names, email=email)
            st.success("Thanks. We will email you when it is added.")


def show_regimen(result: dict):
    gate = result["gate"]
    if gate["action"] == "REFER":
        show_referral(gate)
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
    st.markdown("You can also list products that worked for you or gave you a reaction, and we rank the "
                "ingredients you may be reacting to, so you can watch for them or avoid them.")
    st.markdown("It is not for treating acne, eczema or any other condition, and it does not recommend serums, "
                "masks or other extra steps.")
    if st.button("Get started"):
        st.session_state["started"] = True
        st.rerun()


def keep_answers():
    """Copy the details page answers aside (see KEPT_KEYS)."""
    st.session_state["_kept"] = {k: v for k, v in st.session_state.items() if k.startswith(KEPT_KEYS)}


def restore_answers():
    for key, value in st.session_state.get("_kept", {}).items():
        st.session_state.setdefault(key, value)


def make_plan(profile: dict, us_only: bool, watching: list, confirmed: list, outcomes: list) -> dict:
    """Build the regimen. A product the person asked about that passed fills its slot (the first one asked
    about, if two share a slot); the others that passed are listed as left over."""
    pinned, extra = {}, []
    for o in outcomes:
        if o["status"] == "KEEP" and o["slot"]:
            if o["slot"] in pinned:
                extra.append(o)
            else:
                pinned[o["slot"]] = o["name"]
    with st.spinner("Checking products..."):
        result = generate_regimen(load_products(), profile, extra_recognized=demo_vocabulary(), us_only=us_only,
                                  suspects=watching, pinned=pinned)
    return {"result": result, "asked": outcomes, "pinned": pinned, "extra": extra,
            "confirmed": confirmed, "watching": watching}


def details_page():
    """Page 2: two tabs. The first collects the person's details and answers about products they asked about;
    the second helps find what they may react to. The Next button moves on to the regimen."""
    restore_answers()
    tab_details, tab_react = st.tabs(["Describe yourself", "What you may react to"])
    with tab_details:
        describe_box()
        profile, us_only = profile_fields()
    with tab_react:
        watching, confirmed = discovery_section(profile["prescriptions"])
    profile = {**profile, "avoid_ingredients": add_confirmed(profile["avoid_ingredients"], confirmed)}

    with tab_details:
        outcomes = []
        gate = check_gate(profile) if profile["pregnancy_status"] else None
        unknown = not_in_rules(profile["prescriptions"], set(load_rules()))
        if unknown:
            save_requests(unknown)  # one row per prescription (not repeated), for the project owner to review
        parsed = st.session_state.get("parsed") or {}
        if gate and gate["action"] == "REFER":
            show_referral(gate)
            if unknown:
                unknown_prescription_notice(unknown)
        else:
            if parsed.get("products"):
                if gate is None:
                    st.info("Answer the pregnancy question above, then we will check the products you asked about.")
                else:
                    outcomes = product_questions(profile, parsed["products"], watching)
            keep_answers()
            if st.button("Next: my regimen"):
                if gate is None:
                    st.error("Please answer the pregnancy question first.")
                else:
                    st.session_state["plan"] = make_plan(profile, us_only, watching, confirmed, outcomes)
                    st.session_state["page"] = "regimen"
                    st.rerun()
        keep_answers()


def asked_summary(plan: dict):
    """What happened to each product the person asked about."""
    if not plan["asked"]:
        return
    st.markdown("**Products you asked about**")
    for o in plan["asked"]:
        if o["status"] == "KEEP" and o["slot"] and plan["pinned"].get(o["slot"]) == o["name"]:
            st.markdown(f"- {o['name']}: passed your checks and is your {o['slot']} below.")
        elif o["status"] == "KEEP" and o["slot"]:
            st.markdown(f"- {o['name']}: passed your checks, but your {o['slot']} below is "
                        f"{plan['pinned'][o['slot']]} (the first one you asked about).")
        elif o["status"] == "KEEP":
            st.markdown(f"- {o['name']}: passed your checks, but it is not in the regimen because you did not "
                        "say what kind of product it is.")
        else:
            st.warning(f"{o['name']} was left out: " + reason_text(o["reasons"]))


def regimen_page():
    """Page 3: the regimen built from the details, the products asked about and the allergens found."""
    plan = st.session_state["plan"]
    if st.button("Back"):
        st.session_state["page"] = "details"
        st.rerun()
    show_regimen(plan["result"])
    if plan["result"]["gate"]["action"] == "REFER":
        return
    asked_summary(plan)
    if plan["confirmed"]:
        st.info("Left out because you chose to avoid them under 'What you may react to': "
                + ", ".join(plan["confirmed"]))
    if plan["watching"]:
        st.info("Products with these are ranked lower and flagged, because you chose to watch them: "
                + ", ".join(plan["watching"]))


def main():
    st.set_page_config(page_title="Allergen-Aware Skincare Regimen Builder")
    st.title("Allergen-Aware Skincare Regimen Builder")
    st.caption("Course project prototype. Not medical advice: ask a clinician or pharmacist about your prescriptions.")

    if not st.session_state.get("started"):
        welcome_page()
        return
    if st.session_state.get("page") == "regimen" and "plan" in st.session_state:
        regimen_page()
    else:
        details_page()

    st.divider()
    st.caption("Demo note: the screen for unknown ingredients treats the EU glossary of ingredient names, the 1,000 "
               "most common names in our data and every name in the curated products as recognized.")


main()
