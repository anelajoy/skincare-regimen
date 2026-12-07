"""Helpers for the allergen-discovery part of the app (plain code, no LLM).

The person lists products that worked and products that gave a reaction. The scorer
(regimen/inference/scorer.py) ranks the ingredients most likely responsible. Each suspect then gets
one of three decisions from the person:
    watch     a soft constraint: products that contain it are scored down and flagged
    confirm   a hard constraint: it joins the avoid list, so products with it are removed
    dismiss   ignored
This file holds the small pieces the app needs around the scorer.
"""
from collections import Counter

from regimen.safety.knowledge import load_members, load_rules

SYMPTOMS = ["itching or hives", "rash or redness", "swelling", "burning or stinging", "dryness or peeling"]
TIMINGS = ["within minutes to hours", "within 1 to 3 days", "after several days or weeks"]
IRRITATION_SYMPTOMS = {"burning or stinging", "dryness or peeling"}
DECISIONS = ("watch", "confirm", "dismiss")
SUSPECTS_SHOWN = 5   # how many ranked suspects the person can decide on


def pool_share(pool: dict) -> dict:
    """{ingredient: share of all products containing it}, from {code: [ingredient names]}.
    The scorer uses it to turn down universal ingredients such as water."""
    counts = Counter(i for names in pool.values() for i in names)
    return {i: c / len(pool) for i, c in counts.items()}


def uses_retinoid(prescriptions) -> bool:
    """True if one of the person's prescriptions is a retinoid (these dry and irritate the skin)."""
    retinoids = set(load_members("ingredient_classes.csv", "class")["retinoids"])
    rules = load_rules()
    return any(p in rules and p in retinoids for p in prescriptions)


def reaction_note(symptom: str, timing: str, prescriptions=()) -> str:
    """A short plain-language note about what the symptom and timing suggest. It never changes the
    ranking: it only reminds the person that irritation can look like allergy. DRAFT wording.
    Burning, stinging, dryness and peeling are typical of irritation. Itching, hives, swelling and a
    rash that appears a day or more later are more typical of an allergic reaction."""
    if symptom in IRRITATION_SYMPTOMS:
        note = "Burning, stinging, dryness and peeling are more typical of irritation than of an allergy."
        if uses_retinoid(prescriptions):
            note += " You use a retinoid, which can cause exactly this, so this product may not be the cause."
        return note
    if symptom and timing == TIMINGS[1]:
        return "A reaction that shows up a day or two later is typical of an allergic reaction."
    return ""


def apply_decisions(decisions: dict) -> tuple:
    """{suspect: "watch" | "confirm" | "dismiss"} -> (watching, confirmed), each a list in the same order."""
    watching = [s for s, d in decisions.items() if d == "watch"]
    confirmed = [s for s, d in decisions.items() if d == "confirm"]
    return watching, confirmed


def add_confirmed(avoid_ingredients: list, confirmed: list) -> list:
    """The avoid list with the confirmed suspects added (hard constraints), without repeats."""
    return list(dict.fromkeys([*avoid_ingredients, *confirmed]))
