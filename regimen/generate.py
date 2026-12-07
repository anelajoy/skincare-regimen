"""Build an AM/PM regimen from the products that survived the safety checks.

    result = generate_regimen(products, profile, suspects=["linalool"])

Safety comes first and is plain code (regimen.safety.engine.run_engine):
    - a REFER from the pregnancy gate means no regimen is built at all
    - only products with status KEEP can be chosen; this file never relaxes that

Among the KEEP products of a slot (cleanser, moisturizer, sunscreen) we pick the one with the
highest score. The score is a short sum you can read off the result:

    score = 2 * (liked ingredients, at most 3)     ingredients that suit the user's concerns
            - (irritant ingredients)               fragrance, exfoliating acids, high-alcohol astringents
            - 3 * (suspect flags)                  the product contains an ingredient we suspect (soft constraint)
            + 1 if sold in the US                  a ranking preference, not a rule

The weights are drafts to tune. Ties go to a hand-curated product first (the column "source"
equals "curated", when the table has it), then to the lower product code, so results never change
between runs. Besides the best product, each slot lists the next best safe ones as "alternatives"
(up to ALTERNATIVES of them). Every pick and every slot with no pick carries a reason string.
"""
import csv

import pandas as pd

from regimen.data.ingredient_lists import standard_names
from regimen.safety.engine import run_engine
from regimen.safety.knowledge import KNOWLEDGE, load_members, load_synonyms
from regimen.safety.screen import DEFAULT_CUTOFF

SLOTS = ("cleanser", "moisturizer", "sunscreen")
ROUTINE = {"AM": ("cleanser", "moisturizer", "sunscreen"), "PM": ("cleanser", "moisturizer")}

LIKED_POINTS = 2
LIKED_CAP = 3
SUSPECT_PENALTY = 3
US_BONUS = 1
ALTERNATIVES = 2  # how many runners-up to list after the best product of a slot


def load_concerns() -> dict:
    """{concern: set of liked ingredients} from knowledge/concerns.csv"""
    liked = {}
    with open(KNOWLEDGE / "concerns.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            liked.setdefault(row["concern"], set()).add(row["ingredient"])
    return liked


def irritant_names() -> set:
    fragrance = set(load_members("allergen_categories.csv", "category")["fragrance"])
    classes = load_members("ingredient_classes.csv", "class")
    return fragrance | set(classes["exfoliating acids"]) | set(classes["high-alcohol astringents"])


def prescription_notes(profile: dict) -> list:
    """The rule-table guidance for each prescription the user listed (read straight from the file)."""
    wanted = {d.lower() for d in profile.get("prescriptions", [])}
    with open(KNOWLEDGE / "rules.csv", newline="", encoding="utf-8") as f:
        return [{"active": r["active"], "guidance": r["guidance"], "risk_flags": r["risk_flags"]}
                for r in csv.DictReader(f) if r["active"] in wanted]


def score_product(names, liked, irritants, suspects, us_sold) -> dict:
    """The score and the parts it is made of, for one product's standard ingredient names."""
    liked_found = sorted(set(names) & liked)
    irritants_found = sorted(set(names) & irritants)
    suspects_found = sorted(set(names) & set(suspects))
    score = (LIKED_POINTS * min(len(liked_found), LIKED_CAP) - len(irritants_found)
             - SUSPECT_PENALTY * len(suspects_found) + (US_BONUS if us_sold else 0))
    return {"score": score, "liked": liked_found, "irritants": irritants_found,
            "suspect_flags": suspects_found, "us_sold": bool(us_sold)}


def check_product(ingredients_raw: str, profile: dict, extra_recognized=(), suspects=()) -> dict:
    """Is ONE product (an ingredient list the person gave or we looked up) fine for this profile?
    Same safety code as the regimen. Returns {gate, status, reasons, helpful, irritants, suspects_found}:
    status is KEEP, EXCLUDE or UNPARSEABLE (None when the gate refers the person to a clinician),
    helpful maps each concern the person has to the ingredients in the list that suit it."""
    table = pd.DataFrame([{"code": "asked", "product_name": "", "brand": "", "product_type": "",
                           "us_sold": False, "ingredients_raw": ingredients_raw}])
    engine = run_engine(table, profile, extra_recognized=extra_recognized)
    if engine["gate"]["action"] == "REFER":
        return {"gate": engine["gate"], "status": None, "reasons": [], "helpful": {}, "irritants": [],
                "suspects_found": []}
    decision = engine["decisions"].iloc[0]
    names = set(standard_names(ingredients_raw, load_synonyms()))
    concerns = load_concerns()
    helpful = {c: sorted(names & concerns[c]) for c in dict.fromkeys(x.lower() for x in profile.get("concerns", []))
               if c in concerns}
    return {"gate": engine["gate"], "status": decision["status"],
            "reasons": [r for r in decision["reasons"].split(" | ") if r],
            "helpful": helpful, "irritants": sorted(names & irritant_names()),
            "suspects_found": sorted(names & set(suspects))}


def _label(row) -> str:
    return f"{row['brand']} {row['product_name']}".strip()


def _reason(slot, parts, n_candidates) -> str:
    bits = [f"best of {n_candidates} safe {slot}s, score {parts['score']}"]
    if parts["liked"]:
        bits.append("suits concerns: " + ", ".join(parts["liked"]))
    if parts["irritants"]:
        bits.append("irritants: " + ", ".join(parts["irritants"]))
    if parts["suspect_flags"]:
        bits.append("FLAG contains suspect: " + ", ".join(parts["suspect_flags"]))
    if parts["us_sold"]:
        bits.append("sold in the US")
    return "INCLUDED: " + "; ".join(bits)


def generate_regimen(products: pd.DataFrame, profile: dict, suspects=(), cutoff: float = DEFAULT_CUTOFF,
                     extra_recognized=(), us_only: bool = False, pinned=None) -> dict:
    """Returns {gate, picks, routine, prescriptions, ignored_concerns, decisions}.
    pinned: {slot: product label} for products the person asked about that already passed check_product.
    A pinned product fills its slot (the safe products of that slot are still listed as alternatives).
    picks: {slot: {product info, parts, reason}} or {slot: {"product": None, "reason": "NO_SAFE_PRODUCT ..."}}
    routine: {"AM": [slots], "PM": [slots]}, or None when the gate says REFER."""
    engine = run_engine(products, profile, cutoff, extra_recognized)
    gate = engine["gate"]
    if gate["action"] == "REFER":
        return {"gate": gate, "picks": None, "routine": None, "prescriptions": [],
                "ignored_concerns": [], "decisions": None}

    concerns = load_concerns()
    asked = [c.lower() for c in profile.get("concerns", [])]
    ignored = [c for c in asked if c not in concerns]
    liked = set().union(*(concerns[c] for c in asked if c in concerns)) if asked else set()
    irritants, synonyms = irritant_names(), load_synonyms()

    decisions = engine["decisions"]
    raw = products.set_index("code")["ingredients_raw"]
    curated = set(products.loc[products["source"] == "curated", "code"]) if "source" in products else set()
    picks = {}
    for slot in SLOTS:
        safe = decisions[(decisions["product_type"] == slot) & (decisions["status"] == "KEEP")]
        if us_only:
            safe = safe[safe["us_sold"].astype(bool)]
        mine = (pinned or {}).get(slot)
        if safe.empty and not mine:
            n_out = int(((decisions["product_type"] == slot) & (decisions["status"] != "KEEP")).sum())
            picks[slot] = {"product": None, "reason": f"NO_SAFE_PRODUCT: none of the {slot}s passed the "
                                                      f"safety checks ({n_out} excluded or unreadable)"}
            continue
        scored = []
        for row in safe.to_dict("records"):
            parts = score_product(standard_names(raw[row["code"]], synonyms), liked, irritants,
                                  suspects, row["us_sold"])
            scored.append((-parts["score"], row["code"] not in curated, row["code"], row, parts))
        scored.sort(key=lambda s: s[:3])  # best score, then curated first, then the lower code
        if mine:
            picks[slot] = {"product": mine, "code": None, "curated": False, "parts": None,
                           "reason": "YOUR_PRODUCT: you asked about it and it passed your safety checks",
                           "alternatives": [{"product": _label(row), "code": row["code"], "score": p["score"],
                                             "curated": row["code"] in curated}
                                            for _, _, _, row, p in scored[:ALTERNATIVES]]}
            continue
        _, _, _, best, parts = scored[0]
        picks[slot] = {"product": _label(best), "code": best["code"], "curated": best["code"] in curated,
                       "parts": parts, "reason": _reason(slot, parts, len(scored)),
                       "alternatives": [{"product": _label(row), "code": row["code"], "score": p["score"],
                                         "curated": row["code"] in curated}
                                        for _, _, _, row, p in scored[1:1 + ALTERNATIVES]]}
    return {"gate": gate, "picks": picks, "routine": {k: list(v) for k, v in ROUTINE.items()},
            "prescriptions": prescription_notes(profile), "ignored_concerns": ignored,
            "decisions": decisions}
