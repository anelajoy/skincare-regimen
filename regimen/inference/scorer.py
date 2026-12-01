"""Allergen suspicion scorer.

Input: a history, i.e. a list of (ingredient list, label) where label is "reacted" or "tolerated".
Output: ingredients ranked from most to least suspicious.

For every ingredient we compare how often it appears in reacted products with how often it
appears in tolerated products, using SMOOTHED LOG-ODDS:

    score = log( (a + 0.5) / (R - a + 0.5) )  -  log( (b + 0.5) / (T - b + 0.5) )

    a, b = reacted / tolerated products containing the ingredient     R, T = total reacted / tolerated
    The 0.5 is "smoothing": it keeps the score finite when a count is zero (log of 0 is undefined)
    and stops one lucky product from giving an extreme score.

Three adjustments, each one can be switched off (that is how the ablations are run):
    use_position   an ingredient near the START of the list counts more (it is a bigger share of
                   the product): a product counts 1/(1 + position/10) instead of 1.
    use_universal  an ingredient found in many products (water, glycerin) says little, so its
                   score is multiplied by (1 - its share of all products).
    use_prior      known allergens (fragrance, preservatives) get a bonus of prior_weight.

Only ingredients seen in at least one reacted product can be suspects. The scorer ABSTAINS
(says there is too little data) when there is no reacted product, or when more than
MAX_TIED suspects are tied for the top score.
"""
import math
import random

from regimen.safety.knowledge import load_members

ALPHA = 0.5          # smoothing
PRIOR_WEIGHT = 1.0   # bonus for a known allergen
MAX_TIED = 5         # abstain if more suspects than this are tied for first
TIE_MARGIN = 0.05    # "tied" means within this much of the top score
PATCH_TEST_COUNT = 3
KNOWN_CATEGORIES = ("fragrance", "preservatives")


def known_allergens() -> set:
    members = load_members("allergen_categories.csv", "category")
    return {i for c in KNOWN_CATEGORIES for i in members[c]}


def candidates(history) -> list:
    """Ingredients that appear in at least one reacted product."""
    return sorted({i for names, label in history if label == "reacted" for i in names})


def score_ingredients(history, pool_share=None, known=None, use_prior=True, use_position=True,
                      use_universal=True) -> dict:
    """{ingredient: suspicion score} for every candidate ingredient.
    pool_share = {ingredient: share of all products containing it} (needed for use_universal)."""
    reacted = [names for names, label in history if label == "reacted"]
    tolerated = [names for names, label in history if label == "tolerated"]
    R, T = len(reacted), len(tolerated)
    known = known if known is not None else known_allergens()

    def weighted_count(ingredient, products):
        total = 0.0
        for names in products:
            if ingredient in names:
                position = names.index(ingredient)
                total += 1 / (1 + position / 10) if use_position else 1.0
        return total

    scores = {}
    for ingredient in candidates(history):
        a = weighted_count(ingredient, reacted)
        b = weighted_count(ingredient, tolerated)
        score = (math.log((a + ALPHA) / (R - a + ALPHA))
                 - math.log((b + ALPHA) / (T - b + ALPHA)))
        if use_universal and pool_share:
            score *= 1 - pool_share.get(ingredient, 0.0)
        if use_prior and ingredient in known:
            score += PRIOR_WEIGHT
        scores[ingredient] = score
    return scores


def rank_suspects(history, rng=None, **options) -> dict:
    """Rank the suspects and decide whether there is enough data to say anything.
    rng breaks ties at random, so no ingredient is favored by its alphabetical order."""
    rng = rng or random.Random(0)
    scores = score_ingredients(history, **options)
    if not scores:
        return {"ranking": [], "abstain": True, "reason": "no reacted products", "patch_test": []}
    items = list(scores.items())
    rng.shuffle(items)
    ranking = sorted(items, key=lambda kv: -kv[1])  # stable sort keeps the random order for ties
    top = ranking[0][1]
    tied = sum(1 for _, s in ranking if s >= top - TIE_MARGIN)
    abstain = tied > MAX_TIED
    return {"ranking": ranking, "abstain": abstain,
            "reason": f"{tied} suspects tied for first" if abstain else "",
            "patch_test": [name for name, _ in ranking[:PATCH_TEST_COUNT]]}
