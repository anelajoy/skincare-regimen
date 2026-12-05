"""95% confidence intervals for the inference experiment (RQ1), by bootstrap over users.

Run from the project folder, after run_inference_experiment.py:
    .venv/bin/python experiments/inference_intervals.py

How it works. results/inference_user_ranks.csv has the rank each method gave each synthetic user
(blank = the culprit was not in the ranking). Within every setting (history size, noise, confounders)
we draw the users again with replacement, 2,000 times, and recompute the number we report. The
SAME drawn users are used for every method, so a difference between two methods is tested on
identical users (a paired bootstrap). The reported main number is the average over the 24 main
settings, as in the results tables. The interval is the 2.5th to 97.5th percentile of the 2,000
recomputed values.

A difference is "clear" when its interval does not contain 0. These intervals only reflect the
random choice of the 200 users per setting, not whether the synthetic generator is realistic.
Writes results/inference_intervals.csv.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BOOTSTRAPS = 2000
SEED = 7
P_KNOWN_MAIN = 0.5
SETTING = ["n_history", "noise", "confounder", "p_known"]
FULL, NO_POSITION, NO_PRIOR = "scorer (full)", "scorer, no position", "scorer, no prior"
BASELINES = ["baseline: random", "baseline: frequency", "baseline: odds ratio"]


def user_metrics(ranks: pd.Series) -> dict:
    """Per-user numbers: 1 or 0 for top-k, and the reciprocal rank."""
    r = ranks.to_numpy(dtype=float)
    found = ~np.isnan(r)
    safe = np.where(found, r, np.inf)
    return {"top1": (safe <= 1).astype(float), "top3": (safe <= 3).astype(float),
            "top5": (safe <= 5).astype(float), "mrr": np.where(found, 1 / np.where(found, r, 1), 0.0)}


def build_cells(ranks: pd.DataFrame, methods: list) -> dict:
    """{setting: {metric: array [users, methods]}} with users in the same order for every method."""
    cells = {}
    for setting, group in ranks.groupby(SETTING):
        per_method = {m: user_metrics(group[group.method == m].sort_values("user")["rank"]) for m in methods}
        cells[setting] = {k: np.column_stack([per_method[m][k] for m in methods]) for k in ("top1", "top3", "top5", "mrr")}
    return cells


def bootstrap(cells: dict, keep, rng) -> dict:
    """{metric: array [BOOTSTRAPS, methods]}: the average over the chosen settings, for each redraw."""
    chosen = [s for s in cells if keep(s)]
    out = {}
    for metric in ("top1", "top3", "top5", "mrr"):
        total = 0
        for s in chosen:
            data = cells[s][metric]
            idx = rng.integers(0, len(data), size=(BOOTSTRAPS, len(data)))
            total = total + data[idx].mean(axis=1)  # [BOOTSTRAPS, methods]
        out[metric] = total / len(chosen)
        out[metric + "_point"] = np.mean([cells[s][metric].mean(axis=0) for s in chosen], axis=0)
    return out


def interval(draws: np.ndarray) -> tuple:
    return tuple(np.percentile(draws, [2.5, 97.5]))


def main():
    ranks = pd.read_csv(ROOT / "results/inference_user_ranks.csv")
    methods = list(dict.fromkeys(ranks.method))
    col = {m: i for i, m in enumerate(methods)}
    cells = build_cells(ranks, methods)
    rows = []

    def add(group, label, metric, point, draws):
        low, high = interval(draws)
        rows.append({"group": group, "label": label, "metric": metric, "estimate": point, "ci_low": low, "ci_high": high})

    # 1. Main table: every method, averaged over the 24 main settings
    rng = np.random.default_rng(SEED)
    main = bootstrap(cells, lambda s: s[3] == P_KNOWN_MAIN, rng)
    for m in methods:
        for metric in ("top1", "top3", "top5", "mrr"):
            add("main", m, metric, main[metric + "_point"][col[m]], main[metric][:, col[m]])

    # 2. Paired differences (same users in both methods)
    best_baseline = max(BASELINES, key=lambda m: main["top3_point"][col[m]])
    pairs = [(FULL, NO_PRIOR), (FULL, NO_POSITION), (FULL, best_baseline)] + [(FULL, b) for b in BASELINES if b != best_baseline]
    for a, b in pairs:
        for metric in ("top1", "top3", "mrr"):
            add("difference", f"{a} minus {b}", metric, main[metric + "_point"][col[a]] - main[metric + "_point"][col[b]],
                main[metric][:, col[a]] - main[metric][:, col[b]])

    # 3. Top-3 by history size, scorer and the best baseline
    for n in sorted({s[0] for s in cells}):
        rng = np.random.default_rng(SEED + n)
        by_n = bootstrap(cells, lambda s, n=n: s[3] == P_KNOWN_MAIN and s[0] == n, rng)
        for m in (FULL, NO_PRIOR, best_baseline):
            add(f"history {n}", m, "top3", by_n["top3_point"][col[m]], by_n["top3"][:, col[m]])

    # 4. Top-3 by the known-allergen share (one setting, 200 users each)
    for p in sorted({s[3] for s in cells}):
        rng = np.random.default_rng(SEED + 100)
        one = bootstrap(cells, lambda s, p=p: s[3] == p and s[:3] == (10, 0.1, 0.2), rng)
        for m in (FULL, NO_PRIOR, best_baseline):
            add(f"known share {p}", m, "top3", one["top3_point"][col[m]], one["top3"][:, col[m]])
        add(f"known share {p}", f"{FULL} minus {best_baseline}", "top3",
            one["top3_point"][col[FULL]] - one["top3_point"][col[best_baseline]],
            one["top3"][:, col[FULL]] - one["top3"][:, col[best_baseline]])

    table = pd.DataFrame(rows)
    table.to_csv(ROOT / "results/inference_intervals.csv", index=False)
    show = table.assign(text=lambda t: t.estimate.map("{:.3f}".format) + "  ["
                        + t.ci_low.map("{:.3f}".format) + ", " + t.ci_high.map("{:.3f}".format) + "]")
    for group, part in show.groupby("group", sort=False):
        print(f"\n== {group} ==")
        print(part[["label", "metric", "text"]].to_string(index=False))
    print("\nSaved results/inference_intervals.csv")


if __name__ == "__main__":
    main()
