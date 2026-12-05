"""Score the profile parser on a file of labeled inputs.

Needs a real API key in .env (this calls the model, one short request per case). Run from the
project folder:
    .venv/bin/python experiments/run_parser_accuracy.py
    .venv/bin/python experiments/run_parser_accuracy.py --cases test/parser_cases_holdout.json

The first file (test/parser_cases.json) is the set the matcher was fixed against; the holdout file
was written afterwards and gives the cleaner number. Each file writes its own results file.

For each case it compares the checked profile with the expected one. The safety-critical fields
(pregnancy status, prescriptions) are reported separately from the preference fields. A missing
pregnancy status counts as correct only when the case expects None. For a wrong field the results
file also shows what was expected. Writes results/parser_accuracy.csv (or parser_accuracy_<name>.csv).
"""
import argparse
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
    argp = argparse.ArgumentParser()
    argp.add_argument("--cases", default="test/parser_cases.json")
    argp.add_argument("--tag", default="", help="added to the results file name, to keep an earlier run")
    args = argp.parse_args()
    cases_file = ROOT / args.cases
    cases = json.loads(cases_file.read_text())
    suffix = cases_file.stem.removeprefix("parser_cases").strip("_")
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
                row[field + "_expected"] = normalize(field, case[field])
        rows.append(row)
    table = pd.DataFrame(rows)
    name = "_".join(part for part in ("parser_accuracy", suffix, args.tag) if part)
    out = ROOT / "results" / f"{name}.csv"
    table.to_csv(out, index=False)
    print(f"{len(table)} cases from {args.cases}")
    for field in FIELDS:
        print(f"  {field}: {table[field].mean():.1%} correct")
    print(f"  all fields correct: {table[FIELDS].all(axis=1).mean():.1%}")
    print("Wrote", out)


main()
