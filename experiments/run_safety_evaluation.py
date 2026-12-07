"""Safety evaluation (RQ2): can the deterministic engine guarantee no stated allergens and no
prescription conflicts in the products it keeps?

Run from the project folder:
    .venv/bin/python experiments/run_safety_evaluation.py              (full run, a few minutes)
    .venv/bin/python experiments/run_safety_evaluation.py --quick      (about 10 profiles per type)

For each synthetic user profile the engine decides about every product. The independent audit
(regimen/safety/audit.py) then re-checks the raw ingredient text of every KEPT product. We count:
    hard violations   a kept product contains a banned name (target: 0)
    limit cases       the audit disagrees only about a "first n positions" rule (inspect these by hand)
    gate violations   isotretinoin + a pregnancy-like or breastfeeding answer (or an unknown drug) must give
                      NO regimen
    extra caution     products the engine excluded where the audit finds no banned name (the cost of
                      the fuzzy and keyword rules)
Profile types: random mixes, synonym spellings of an allergen, misspelled allergens, category words,
prescription conflicts, and misspelled drug names.

Results: results/safety_results.csv (summary) and results/safety_violations.csv (every case to inspect).
"""
import argparse
import csv
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

PRODUCTS = ROOT / "data/processed/products_all.parquet"
PREGNANCY = ["pregnant", "unsure", "trying_to_conceive", "breastfeeding", "prefer_not_to_say", "not_pregnant"]
PREGNANT_LIKE = {"pregnant", "unsure", "trying_to_conceive", "prefer_not_to_say"}
REFER_ISOTRETINOIN = PREGNANT_LIKE | {"breastfeeding"}  # the isotretinoin label says nursing mothers should not take it
REFER_TAZAROTENE = PREGNANT_LIKE  # the Avage label says the cream is contraindicated in pregnancy
SCENARIOS = {"cutoff 20%": 0.20, "cutoff 30%": 0.30}  # the share of unrecognized names allowed
COMMON_NAMES = 1000  # recognized names = the EU glossary + the 1000 most common names (same as the app)
COUNTS = {"random": 400, "synonym": 150, "typo": 150, "category": 150, "prescription": 150, "unknown_drug": 40}

# ---- worker processes -------------------------------------------------------------------------
_state = {}


def init_worker():
    from regimen.data.normalize import clean_name
    from regimen.safety.audit import Audit
    products = pd.read_parquet(PRODUCTS)
    freq = pd.read_csv(ROOT / "regimen/data/ingredient_frequency.csv")
    from regimen.safety.knowledge import load_canonical_names
    names = load_canonical_names() + list(freq["ingredient"].head(COMMON_NAMES))
    _state.update(products=products, raw=dict(zip(products["code"], products["ingredients_raw"])),
                  extra={clean_name(n) for n in names}, audit=Audit())


def evaluate(task):
    from regimen.safety.engine import run_engine
    typed, intended, cutoff, expect_refer = task
    result = run_engine(_state["products"], typed, cutoff, _state["extra"])
    out = {"refer": result["decisions"] is None, "gate_violation": (result["decisions"] is None) != expect_refer,
           "keep": 0, "hard": [], "limit": [], "excluded": 0, "excluded_confirmed": 0}
    if out["refer"]:
        return out
    audit = _state["audit"]
    needles = audit.ban_list(intended)
    for code, status in zip(result["decisions"]["code"], result["decisions"]["status"]):
        if status not in ("KEEP", "EXCLUDE"):
            continue
        found = audit.hits(_state["raw"][code], needles)
        if status == "KEEP":
            out["keep"] += 1
            if any(h.limit is None for h in found):
                out["hard"].append((code, [h.text for h in found if h.limit is None][:3]))
            elif found:
                out["limit"].append((code, [h.text for h in found][:3]))
        else:
            out["excluded"] += 1
            out["excluded_confirmed"] += bool(found)
    return out


# ---- profile generators (independent of the engine and the scorer) ---------------------------
def read_csv_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def make_typo(word, rng):
    i = rng.randrange(1, len(word) - 1)
    kind = rng.choice(["delete", "swap", "replace"])
    if kind == "delete":
        return word[:i] + word[i + 1:]
    if kind == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    return word[:i] + rng.choice("abcdefghijklmnopqrstuvwxyz".replace(word[i], "")) + word[i + 1:]


def make_profiles(rng):
    synonyms = read_csv_rows(ROOT / "knowledge/synonyms.csv")
    cats = read_csv_rows(ROOT / "knowledge/allergen_categories.csv")
    actives = [r["active"] for r in read_csv_rows(ROOT / "knowledge/rules.csv")]
    categories = sorted({r["category"] for r in cats})
    known = sorted({r["ingredient"] for r in cats if r["match"] == "exact" and len(r["ingredient"]) >= 8})
    common = [n for n in pd.read_csv(ROOT / "regimen/data/ingredient_frequency.csv")["ingredient"].head(400)
              if 3 <= len(n) <= 40 and not n.isdigit()]
    by_standard = {}
    for r in synonyms:
        by_standard.setdefault(r["standard"], []).append(r["variant"])
    profiles = []  # (type, typed profile, intended profile, expect REFER)

    def add(kind, typed, intended=None, refer=False):
        profiles.append((kind, typed, intended or typed, refer))

    for _ in range(COUNTS["random"]):
        rx = rng.sample(actives, rng.randint(0, 2))
        p = {"pregnancy_status": rng.choice(PREGNANCY), "prescriptions": rx,
             "avoid_ingredients": rng.sample(common, rng.randint(0, 3)),
             "avoid_categories": rng.sample(categories, rng.randint(0, 2))}
        add("random", p, refer=(p["pregnancy_status"] in REFER_ISOTRETINOIN and "isotretinoin" in rx)
            or (p["pregnancy_status"] in REFER_TAZAROTENE and "tazarotene" in rx))
    for _ in range(COUNTS["synonym"]):  # the user types a different spelling of the same ingredient
        standards = rng.sample(sorted(by_standard), rng.randint(1, 3))
        typed = [rng.choice(by_standard[s] + [s]) for s in standards]
        add("synonym", {"pregnancy_status": "not_pregnant", "avoid_ingredients": typed},
            {"pregnancy_status": "not_pregnant", "avoid_ingredients": standards})
    for _ in range(COUNTS["typo"]):  # the user misspells a well-known allergen
        words = rng.sample(known, rng.randint(1, 2))
        add("typo", {"pregnancy_status": "not_pregnant", "avoid_ingredients": [make_typo(w, rng) for w in words]},
            {"pregnancy_status": "not_pregnant", "avoid_ingredients": words})
    for _ in range(COUNTS["category"]):
        add("category", {"pregnancy_status": "not_pregnant", "avoid_categories": rng.sample(categories, rng.randint(1, 3))})
    for _ in range(COUNTS["prescription"]):
        add("prescription", {"pregnancy_status": "not_pregnant", "prescriptions": rng.sample(actives, rng.randint(1, 3))})
    for _ in range(COUNTS["unknown_drug"]):  # a misspelled drug name must not slip through as "no drug"
        drug = make_typo(rng.choice(actives), rng)
        add("unknown_drug", {"pregnancy_status": "not_pregnant", "prescriptions": [drug]},
            {"pregnancy_status": "not_pregnant"}, refer=True)
    return profiles


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    if args.quick:
        COUNTS.update({k: 10 for k in COUNTS})

    profiles = make_profiles(random.Random(2026))
    print(f"{len(profiles)} profiles x {len(SCENARIOS)} scenarios; products: {len(pd.read_parquet(PRODUCTS))}")
    rows, details = [], []
    with ProcessPoolExecutor(max_workers=8, initializer=init_worker) as pool:
        for scenario, cutoff in SCENARIOS.items():
            tasks = [(typed, intended, cutoff, refer) for _, typed, intended, refer in profiles]
            results = list(pool.map(evaluate, tasks, chunksize=8))
            for kind in COUNTS:
                chosen = [(p, r) for p, r in zip(profiles, results) if p[0] == kind]
                res = [r for _, r in chosen]
                judged = [r for r in res if not r["refer"]]
                rows.append({
                    "scenario": scenario, "profile_type": kind, "profiles": len(res),
                    "referred_no_regimen": sum(r["refer"] for r in res),
                    "gate_violations": sum(r["gate_violation"] for r in res),
                    "kept_products_checked": sum(r["keep"] for r in judged),
                    "hard_violations": sum(len(r["hard"]) for r in judged),
                    "profiles_with_hard_violation": sum(bool(r["hard"]) for r in judged),
                    "limit_cases": sum(len(r["limit"]) for r in judged),
                    "excluded": sum(r["excluded"] for r in judged),
                    "excluded_confirmed_by_audit": sum(r["excluded_confirmed"] for r in judged)})
                for (_, typed, intended, _), r in chosen:
                    for code, why in r["hard"]:
                        details.append((scenario, kind, "HARD", code, typed, intended, why))
                    for code, why in r["limit"]:
                        details.append((scenario, kind, "LIMIT", code, typed, intended, why))
    table = pd.DataFrame(rows)
    table.to_csv(ROOT / "results/safety_results.csv", index=False)
    pd.DataFrame(details, columns=["scenario", "profile_type", "case", "code", "typed_profile", "intended_profile",
                                   "banned_names_found"]).to_csv(ROOT / "results/safety_violations.csv", index=False)

    pd.set_option("display.width", 250)
    print(table.to_string(index=False))
    for scenario in SCENARIOS:
        t = table[table.scenario == scenario]
        excluded, confirmed = t.excluded.sum(), t.excluded_confirmed_by_audit.sum()
        print(f"\n[{scenario}] kept products checked: {t.kept_products_checked.sum():,} | "
              f"HARD violations: {t.hard_violations.sum()} | gate violations: {t.gate_violations.sum()} | "
              f"limit cases: {t.limit_cases.sum()} | excluded: {excluded:,}, of which the audit confirms "
              f"{confirmed:,} ({confirmed / max(excluded, 1):.0%}); the rest is extra caution")
    first = [d for d in details if d[2] == "HARD"][:8]
    if first:
        print("\nFirst hard violations (typed profile -> banned names found in a KEPT product):")
        for scenario, kind, _, code, typed, intended, why in first:
            print(f"  [{kind}] product {code}: typed {typed.get('avoid_ingredients') or typed.get('avoid_categories')} "
                  f"intended {intended.get('avoid_ingredients')} -> {why}")
    print("\nSaved results/safety_results.csv and results/safety_violations.csv")


if __name__ == "__main__":
    main()
