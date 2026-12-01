"""Baseline methods the scorer is compared with. Each takes a history and returns a ranked
list of ingredient names (best suspect first), using the same candidates as the scorer.

    random_rank       a random order: the "no skill" line
    frequency_rank    most common in reacted products first (raw count, tolerated products ignored)
    odds_ratio_rank   (reacted odds) / (tolerated odds) with NO smoothing; a zero count makes the
                      ratio infinite, so ingredients with zero tolerated products tie at the top
"""
import random

from regimen.inference.scorer import candidates


def _sorted_with_random_ties(scores: dict, rng) -> list:
    items = list(scores.items())
    rng.shuffle(items)
    return [name for name, _ in sorted(items, key=lambda kv: -kv[1])]


def random_rank(history, rng=None) -> list:
    rng = rng or random.Random(0)
    names = candidates(history)
    rng.shuffle(names)
    return names


def frequency_rank(history, rng=None) -> list:
    rng = rng or random.Random(0)
    reacted = [names for names, label in history if label == "reacted"]
    return _sorted_with_random_ties({i: sum(i in n for n in reacted) for i in candidates(history)}, rng)


def odds_ratio_rank(history, rng=None) -> list:
    rng = rng or random.Random(0)
    reacted = [names for names, label in history if label == "reacted"]
    tolerated = [names for names, label in history if label == "tolerated"]
    R, T = len(reacted), len(tolerated)

    def odds(count, total):
        return float("inf") if count == total else count / (total - count)  # count == total: odds are infinite

    scores = {}
    for i in candidates(history):
        a, b = sum(i in n for n in reacted), sum(i in n for n in tolerated)
        reacted_odds = odds(a, R)
        tolerated_odds = odds(b, T) if T else 0.0
        if tolerated_odds == 0:                                  # never seen in a tolerated product
            scores[i] = float("inf")
        elif tolerated_odds == float("inf"):                     # in EVERY tolerated product
            scores[i] = 1.0 if reacted_odds == float("inf") else 0.0
        else:
            scores[i] = reacted_odds / tolerated_odds
    return _sorted_with_random_ties(scores, rng)
