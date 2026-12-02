"""The rule engine: pregnancy gate, then the hard filter over the product table.

    result = run_engine(products, profile)
    result["gate"]       -> REFER / FLAG / PROCEED, with reasons and a message
    result["decisions"]  -> one row per product with a status and reason codes (None on REFER)

Statuses:
    KEEP         passed every check; the product may be recommended
    EXCLUDE      a banned ingredient, or something that looks like one (see reasons)
    UNPARSEABLE  too many ingredient names we do not know, so we cannot check it

All of this is plain code, with no LLM involved. A product is only ever recommended if
its status is KEEP.
"""
import pandas as pd

from regimen.safety.gate import check_gate
from regimen.safety.knowledge import build_rules, known_names, load_synonyms
from regimen.safety.screen import DEFAULT_CUTOFF, Screen

KEEP_COLUMNS = ["code", "product_name", "brand", "product_type", "us_sold"]


def run_engine(products: pd.DataFrame, profile: dict, cutoff: float = DEFAULT_CUTOFF,
               extra_recognized=()) -> dict:
    gate = check_gate(profile)
    if gate["action"] == "REFER":  # no regimen at all: do not even look at products
        return {"gate": gate, "decisions": None}

    synonyms = load_synonyms()
    rules = build_rules(profile, synonyms, vocabulary=known_names(extra_recognized))
    screen = Screen(rules["banned"], synonyms, extra_recognized,
                    keywords=rules["keywords"], limits=rules["limits"])

    rows = []
    for product in products.to_dict("records"):
        decision = screen.decide(screen.analyze(product["ingredients_raw"]), cutoff)
        row = {c: product.get(c) for c in KEEP_COLUMNS}
        row.update(status=decision["status"], reasons=" | ".join(decision["reasons"]))
        rows.append(row)
    return {"gate": gate, "decisions": pd.DataFrame(rows)}
