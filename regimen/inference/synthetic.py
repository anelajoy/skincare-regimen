"""Synthetic user generator.

It invents a user who is allergic to ONE ingredient (the "culprit") and gives them a
product history of tolerated and reacted products, built from real ingredient lists.
The scorer later sees only the history, never the culprit, and we check whether it finds it.

IMPORTANT: this file must not import the scoring code (scorer.py or baselines.py), so the
scorer is never tested on data shaped by its own assumptions. test_inference.py checks this.

How a user is made:
  1. Pick the culprit: an ingredient found in 1%-40% of products (so it is neither too rare
     nor in everything). With probability p_known it is a well-known allergen (fragrance or
     preservative); otherwise any other ingredient. "aqua" and "glycerin" are never culprits.
  2. Pick n_history products at random. If none contains the culprit, swap one that does in.
  3. Label each product:
        contains the culprit     -> reacted with probability reaction_prob (default 0.9)
        does not contain it      -> reacted with probability confounder (irritation from a
                                    prescription or layered actives that looks like allergy)
        then every label is flipped with probability noise (the user mislabels it).
"""
import random
from collections import Counter

from regimen.safety.knowledge import load_members

NEVER_CULPRITS = {"aqua", "glycerin"}
MIN_SHARE, MAX_SHARE = 0.01, 0.40  # the culprit must be in this share of products
KNOWN_CATEGORIES = ("fragrance", "preservatives")


class UserGenerator:
    def __init__(self, pool: dict, seed: int = 0):
        """pool = {product code: [ingredient names]}"""
        self.pool = pool
        self.codes = sorted(pool)
        self.rng = random.Random(seed)

        counts = Counter(name for names in pool.values() for name in names)
        share = {name: n / len(pool) for name, n in counts.items()}
        members = load_members("allergen_categories.csv", "category")
        known = {i for c in KNOWN_CATEGORIES for i in members[c]}
        eligible = sorted(n for n, s in share.items()
                          if MIN_SHARE <= s <= MAX_SHARE and n not in NEVER_CULPRITS)
        self.known_culprits = [n for n in eligible if n in known]
        self.other_culprits = [n for n in eligible if n not in known]
        self.with_ingredient = {}  # culprit -> codes of products that contain it
        for code, names in pool.items():
            for name in names:
                self.with_ingredient.setdefault(name, []).append(code)

    def make_user(self, n_history: int, noise: float = 0.0, confounder: float = 0.0,
                  reaction_prob: float = 0.9, p_known: float = 0.5) -> dict:
        rng = self.rng
        use_known = rng.random() < p_known and self.known_culprits
        culprit = rng.choice(self.known_culprits if use_known else self.other_culprits)

        codes = rng.sample(self.codes, n_history)
        if not any(culprit in self.pool[c] for c in codes):
            codes[0] = rng.choice(self.with_ingredient[culprit])  # make sure the culprit appears

        history = []
        for code in codes:
            ingredients = self.pool[code]
            chance = reaction_prob if culprit in ingredients else confounder
            reacted = rng.random() < chance
            if rng.random() < noise:  # the user mislabels this product
                reacted = not reacted
            history.append((ingredients, "reacted" if reacted else "tolerated"))
        return {"culprit": culprit, "culprit_is_known": bool(use_known), "history": history}
