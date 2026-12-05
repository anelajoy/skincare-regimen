"""Inference experiment (RQ1): can the scorer find a planted culprit ingredient?

Run from the project folder:
    .venv/bin/python experiments/run_inference_experiment.py
    .venv/bin/python experiments/run_inference_experiment.py --users 50     (quick test run)

For every setting (history size, label noise, irritation confounders, share of known-allergen
culprits) it makes the same synthetic users for every method, so methods are compared fairly.
Metrics: top-k recall (is the true culprit in the first k suspects?) and MRR (mean reciprocal
rank: the average of 1/rank of the culprit; 1.0 = always first). Results go to
results/inference_results.csv. The rank each method gave each user goes to
results/inference_user_ranks.csv, which experiments/inference_intervals.py uses for confidence intervals.
"""
import argparse
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd

from regimen.data.ingredient_lists import load_pool
from regimen.inference.baselines import frequency_rank, odds_ratio_rank, random_rank
from regimen.inference.scorer import known_allergens, rank_suspects
from regimen.inference.synthetic import UserGenerator

HISTORY_SIZES = [3, 5, 10, 20]
NOISES = [0.0, 0.1, 0.2]
CONFOUNDERS = [0.0, 0.2]
P_KNOWN_MAIN = 0.5
P_KNOWN_SENSITIVITY = [0.0, 0.5, 1.0]  # tried at one setting, to see how much the known-allergen prior matters


def build_methods(pool):
    n = len(pool)
    counts = Counter(i for names in pool.values() for i in names)
    share = {i: c / n for i, c in counts.items()}  # share of all products containing each ingredient
    known = known_allergens()

    def scorer(**options):
        def run(history, rng):
            result = rank_suspects(history, rng, pool_share=share, known=known, **options)
            return [name for name, _ in result["ranking"]], result["abstain"]
        return run

    def baseline(method):
        return lambda history, rng: (method(history, rng), False)

    return {"scorer (full)": scorer(),
            "scorer, no prior": scorer(use_prior=False),
            "scorer, no position": scorer(use_position=False),
            "scorer, no universal downweight": scorer(use_universal=False),
            "baseline: random": baseline(random_rank),
            "baseline: frequency": baseline(frequency_rank),
            "baseline: odds ratio": baseline(odds_ratio_rank)}


def evaluate(generator, methods, n_history, noise, confounder, p_known, n_users):
    users = [generator.make_user(n_history, noise, confounder, p_known=p_known) for _ in range(n_users)]
    rows, user_rows = [], []
    for method_name, method in methods.items():
        ranks, abstained = [], 0
        for i, user in enumerate(users):
            ranking, abstain = method(user["history"], random.Random(i))
            abstained += abstain
            ranks.append(ranking.index(user["culprit"]) + 1 if user["culprit"] in ranking else None)
        rows.append({"method": method_name, "n_history": n_history, "noise": noise, "confounder": confounder,
                     "p_known": p_known, "users": n_users,
                     "top1": sum(r == 1 for r in ranks) / n_users,
                     "top3": sum(r is not None and r <= 3 for r in ranks) / n_users,
                     "top5": sum(r is not None and r <= 5 for r in ranks) / n_users,
                     "mrr": sum(1 / r for r in ranks if r) / n_users,
                     "abstain_rate": abstained / n_users})
        user_rows += [{"method": method_name, "n_history": n_history, "noise": noise, "confounder": confounder,
                       "p_known": p_known, "user": i, "rank": r} for i, r in enumerate(ranks)]
    return rows, user_rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=200)
    args = parser.parse_args()

    pool = load_pool()
    print(f"Product pool: {len(pool)} products with clean ingredient lists")
    generator = UserGenerator(pool, seed=2026)
    print(f"Possible culprits: {len(generator.known_culprits)} known allergens, "
          f"{len(generator.other_culprits)} other ingredients\n")
    methods = build_methods(pool)

    rows, user_rows = [], []
    for n in HISTORY_SIZES:
        for noise in NOISES:
            for confounder in CONFOUNDERS:
                new_rows, new_user_rows = evaluate(generator, methods, n, noise, confounder, P_KNOWN_MAIN, args.users)
                rows += new_rows
                user_rows += new_user_rows
    for p in P_KNOWN_SENSITIVITY:
        if p != P_KNOWN_MAIN:
            new_rows, new_user_rows = evaluate(generator, methods, 10, 0.1, 0.2, p, args.users)
            rows += new_rows
            user_rows += new_user_rows
    results = pd.DataFrame(rows)
    results.to_csv(ROOT / "results" / "inference_results.csv", index=False)
    pd.DataFrame(user_rows).to_csv(ROOT / "results" / "inference_user_ranks.csv", index=False)

    main_runs = results[results.p_known == P_KNOWN_MAIN]
    order = list(methods)
    show = lambda table: print(table.reindex(order).round(3).to_string())

    print("== By history size (average over noise 0/10/20% and confounders 0/20%) ==")
    for metric in ("top1", "top3", "mrr"):
        print(f"\n{metric}")
        show(main_runs.pivot_table(index="method", columns="n_history", values=metric))

    print("\n== At 10 products, by noise and confounder: top-3 recall ==")
    at10 = main_runs[main_runs.n_history == 10]
    show(at10.pivot_table(index="method", columns=["confounder", "noise"], values="top3"))

    print("\n== Scorer abstention rate by history size ==")
    print(main_runs[main_runs.method == "scorer (full)"].groupby("n_history").abstain_rate.mean().round(3).to_string())

    print("\n== Effect of the known-allergen share of culprits (10 products, 10% noise, 20% confounders): top-3 ==")
    sens = results[(results.n_history == 10) & (results.noise == 0.1) & (results.confounder == 0.2)]
    show(sens.pivot_table(index="method", columns="p_known", values="top3"))
    print(f"\nSaved results/inference_results.csv ({len(results)} rows)")


if __name__ == "__main__":
    main()
