"""Turn a product the user names into an ingredient list, without ever guessing.

    index = ProductIndex(products_table)
    result = resolve(index, "CeraVe moisturising cream")

The result has a status:
    MATCHED     one clear match in our product table; show result["matched_label"] so the user can confirm
    AMBIGUOUS   several close matches; show result["candidates"] and call resolve again with chosen_code=...
    PASTED      the user pasted an ingredient list and we could read it
    NEEDS_LIST  we do not have it (or could not read the list): ask the user to paste the ingredient list

Only MATCHED and PASTED come with an "ingredients" list (standard names, label order).
A product with no ingredient list is simply left out of the allergen history. An LLM must never
fill in ingredients from memory: a wrong list would corrupt the allergen ranking.
"""
import re
import unicodedata
from difflib import SequenceMatcher

import pandas as pd

from regimen.data.ingredient_frequency import is_long_name
from regimen.data.ingredient_lists import standard_names
from regimen.data.normalize import ingredient_names
from regimen.safety.knowledge import load_synonyms
from regimen.safety.screen import edit_distance

MATCH_SCORE = 0.85       # best match must score at least this to be used without asking
MATCH_GAP = 0.10         # ...and beat the second-best by at least this much
CANDIDATE_SCORE = 0.55   # below this a product is not even offered as a possible match
MAX_CANDIDATES = 5

NEEDS_LIST_MESSAGE = ("We don't have this product. Please paste its ingredient list "
                      "(separated by commas) so we can use it.")
UNREADABLE_MESSAGE = ("We couldn't read that ingredient list. Please paste it with the ingredients "
                      "separated by commas.")


def tokens(text: str) -> list:
    """Lowercase words with accents removed: "Crème Hydratante" -> ["creme", "hydratante"]."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", text.lower())


def _token_found(token: str, label_tokens: list) -> bool:
    """Exact word, or one typo away for words of 5+ letters (moisturising ~ moisturizing)."""
    return any(t == token or (len(token) >= 5 and edit_distance(t, token) <= 1) for t in label_tokens)


def match_score(query: str, label: str) -> float:
    """0 to 1. Half is the share of the user's words found in the label, half is overall text similarity."""
    q, l = tokens(query), tokens(label)
    if not q or not l:
        return 0.0
    fraction = sum(_token_found(t, l) for t in q) / len(q)
    similarity = SequenceMatcher(None, " ".join(q), " ".join(l)).ratio()
    return 0.5 * fraction + 0.5 * similarity


def readable_names(raw_text) -> list:
    """The cleaned names of a list, or [] if it is empty or has a name over MAX_NAME_LEN
    (an unsplit list or label text, which cannot be trusted)."""
    names = ingredient_names(raw_text)
    return names if names and not any(is_long_name(n) for n in names) else []


class ProductIndex:
    def __init__(self, products: pd.DataFrame):
        """products needs the columns: code, brand, product_name, ingredients_raw (and optionally us_sold)."""
        self.entries = []
        for p in products.to_dict("records"):
            brand, name = str(p.get("brand") or ""), str(p.get("product_name") or "")
            self.entries.append({"code": p["code"], "name": name, "label": f"{brand} {name}".strip(),
                                 "raw": p["ingredients_raw"], "us_sold": bool(p.get("us_sold", False)),
                                 "source": p.get("source"), "product_type": p.get("product_type")})
        self.by_code = {e["code"]: e for e in self.entries}

    def search(self, query: str) -> list:
        """Possible matches, best first: [{code, label, score, us_sold}]."""
        scored = []
        for e in self.entries:
            score = max(match_score(query, e["label"]), match_score(query, e["name"]))
            if score >= CANDIDATE_SCORE:
                scored.append({"code": e["code"], "label": e["label"], "score": round(score, 3),
                               "us_sold": e["us_sold"]})
        return sorted(scored, key=lambda c: -c["score"])[:MAX_CANDIDATES]


def _from_table(entry, synonyms, status="MATCHED") -> dict:
    if not readable_names(entry["raw"]):  # we know the product, but its stored list is unusable
        return {"status": "NEEDS_LIST", "message": f"We have '{entry['label']}' but couldn't read its "
                                                   f"ingredient list. " + NEEDS_LIST_MESSAGE.split(". ", 1)[1]}
    return {"status": status, "matched_label": entry["label"], "code": entry["code"],
            "ingredients": standard_names(entry["raw"], synonyms)}


def resolve(index: ProductIndex, query: str = "", pasted_list: str = None, chosen_code=None,
            synonyms: dict = None, screen=None) -> dict:
    """Find the ingredients for one product the user mentioned.
    pasted_list   the ingredient list the user pasted (takes priority)
    chosen_code   the code the user picked from an AMBIGUOUS list
    screen        optional Screen; if given, a pasted list is also checked against the user's
                  banned ingredients (result["allergen_check"], same format as Screen.decide)"""
    synonyms = synonyms if synonyms is not None else load_synonyms()

    if pasted_list is not None:
        if not readable_names(pasted_list):
            return {"status": "NEEDS_LIST", "message": UNREADABLE_MESSAGE}
        result = {"status": "PASTED", "ingredients": standard_names(pasted_list, synonyms)}
        if screen is not None:
            result["allergen_check"] = screen.decide(screen.analyze(pasted_list))
        return result

    if chosen_code is not None:
        return _from_table(index.by_code[chosen_code], synonyms)

    candidates = index.search(query)
    if not candidates or candidates[0]["score"] < CANDIDATE_SCORE:
        return {"status": "NEEDS_LIST", "message": NEEDS_LIST_MESSAGE}
    best, second = candidates[0], (candidates[1]["score"] if len(candidates) > 1 else 0.0)
    if best["score"] >= MATCH_SCORE and best["score"] - second >= MATCH_GAP:
        return _from_table(index.by_code[best["code"]], synonyms)
    return {"status": "AMBIGUOUS", "candidates": candidates}


def build_history(items: list):
    """items = [(resolve result, "reacted" or "tolerated"), ...].
    Returns (history for the scorer, list of results that could not be used)."""
    history, left_out = [], []
    for result, label in items:
        if "ingredients" in result:
            history.append((result["ingredients"], label))
        else:
            left_out.append(result)
    return history, left_out
