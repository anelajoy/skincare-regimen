"""Score the profile parser on the labeled inputs in test/parser_cases.json.

Needs a real API key in .env (this calls the model; ~50 short requests). Run from the project folder:
    .venv/bin/python experiments/run_parser_accuracy.py

For each case it compares the checked profile with the expected one. The safety-critical fields
(pregnancy status, prescriptions) are reported separately from the preference fields. A missing
pregnancy status counts as correct only when the case expects None. Writes results/parser_accuracy.csv.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from regimen.llm.drugs import normalize as drug_name
from regimen.llm.parser import parse_profile

FIELDS = ["pregnancy_status", "prescriptions", "concerns", "avoid_categories", "avoid_ingredients"]


def normalize(field, value):
    if field == "pregnancy_status":
        return value
    if field == "prescriptions":  # "minoxidil foam" and "minoxidil" are the same unknown drug
        return sorted(drug_name(v) for v in value)
    return sorted(v.lower() for v in value)


def main():
    cases = json.loads((ROOT / "test/parser_cases.json").read_text())
    rows = []
    for case in cases:
        result = parse_profile(case["text"])
        if result["profile"] is None:
            print("Stopped:", result["error"])
            return
        row = {"text": case["text"]}
        for field in FIELDS:
            got = normalize(field, result["profile"][field])
            row[field] = got == normalize(field, case[field])
            if not row[field]:
                row[field + "_got"] = got
        rows.append(row)
    table = pd.DataFrame(rows)
    out = ROOT / "results/parser_accuracy.csv"
    table.to_csv(out, index=False)
    print(f"{len(table)} cases")
    for field in FIELDS:
        print(f"  {field}: {table[field].mean():.1%} correct")
    print(f"  all fields correct: {table[FIELDS].all(axis=1).mean():.1%}")
    print("Wrote", out)


main()
