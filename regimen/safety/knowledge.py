"""Load the files in knowledge/ and turn a user profile into a list of banned terms.

A profile is a plain dictionary, for example:
    {"avoid_ingredients": ["linalool"],        # names the user typed
     "avoid_categories":  ["fragrance"],       # category words the user typed
     "prescriptions":     ["tretinoin"]}       # actives from the prescription list

build_banned_terms returns {banned name: reason}. The reason says WHY the name is
banned, and it becomes the explanation shown to the user.

Rows with match = "contains" (keyword rules such as "extract" or "benzoyl peroxide")
are skipped here: they cannot be turned into a list of names.
"""
import csv
from pathlib import Path

from regimen.safety.screen import edit_distance

KNOWLEDGE = Path(__file__).resolve().parents[2] / "knowledge"


def _rows(filename):
    with open(KNOWLEDGE / filename, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_synonyms() -> dict:
    """{variant spelling: standard name}"""
    return {r["variant"]: r["standard"] for r in _rows("synonyms.csv")}


def load_canonical_names() -> list:
    """The official ingredient names from the EU glossary (built by regimen/data/build_canonical.py)."""
    return [r["name"] for r in _rows("canonical_ingredients.csv")]


def load_members(filename: str, key_column: str) -> dict:
    """{category or class: [ingredient names]}, exact-match rows only."""
    members = {}
    for r in _rows(filename):
        if r["match"] == "exact":
            members.setdefault(r[key_column], []).append(r["ingredient"])
    return members


def load_keywords(filename: str, key_column: str) -> dict:
    """{category or class: [keywords]} for the match = "contains" rows."""
    keywords = {}
    for r in _rows(filename):
        if r["match"] == "contains":
            keywords.setdefault(r[key_column], []).append(r["ingredient"])
    return keywords


def load_class_limits() -> dict:
    """{(class, ingredient): n}: the ingredient only counts if it is in the first n positions."""
    return {(r["class"], r["ingredient"]): int(r["position_limit"])
            for r in _rows("ingredient_classes.csv") if r["position_limit"]}


def load_rules() -> dict:
    """{prescription active: [conflicting class names]}"""
    return {r["active"]: [c.strip() for c in r["conflicting_ingredient_classes"].split(";") if c.strip()]
            for r in _rows("rules.csv")}


def known_names(extra=()) -> set:
    """Every ingredient name the system has heard of: the synonym file, the category and class
    files, plus anything in `extra` (the app passes the canonical list there)."""
    names = set(extra)
    for variant, standard in load_synonyms().items():
        names.update((variant, standard))
    for filename in ("allergen_categories.csv", "ingredient_classes.csv"):
        names.update(r["ingredient"] for r in _rows(filename) if r["match"] == "exact")
    return names


def similar_known_names(typed: str, vocabulary) -> list:
    """Known names that look like a misspelling of what the user typed (one letter off, or two for
    long names). For a stated allergen it is safer to block too much than too little."""
    if len(typed) < 4:
        return []
    allowed = 1 if len(typed) < 10 else 2
    return sorted(v for v in vocabulary
                  if abs(len(v) - len(typed)) <= allowed and edit_distance(v, typed, limit=allowed) <= allowed)


def build_banned_terms(profile: dict, synonyms: dict = None) -> dict:
    """Just the {banned name: reason} part of build_rules."""
    return build_rules(profile, synonyms)["banned"]


def build_rules(profile: dict, synonyms: dict = None, vocabulary=None) -> dict:
    """Everything the screen needs for one user:
        banned    {name: reason}       names that are banned
        keywords  {keyword: reason}    banned if a name CONTAINS the keyword
        limits    {name: n}            for conflicts from a prescription only: counts only if
                                       the name is in the first n positions of the list
    A name the user banned directly (allergen) is banned anywhere in the list, so it has no limit.
    vocabulary is the set of known ingredient names (see known_names). If a stated allergen is not
    one of them, we assume a typo and ALSO ban every known name that looks like it.
    Every banned name is also banned under all its other spellings from the synonym file, so
    "fragrance" in "masking fragrance" is caught when "parfum" is banned.
    """
    synonyms = synonyms if synonyms is not None else load_synonyms()
    categories = load_members("allergen_categories.csv", "category")
    category_keywords = load_keywords("allergen_categories.csv", "category")
    classes = load_members("ingredient_classes.csv", "class")
    class_keywords = load_keywords("ingredient_classes.csv", "class")
    class_limits = load_class_limits()
    rules = load_rules()

    banned, keywords, limits = {}, {}, {}
    unlimited = set()  # names banned with no position limit by at least one rule

    def add(term, reason, from_user=False, limit=None):
        term = term.lower()
        banned.setdefault(term, reason)  # first reason wins
        if from_user or limit is None:   # banned anywhere in the list: one such rule is enough
            unlimited.add(term)
            limits.pop(term, None)
        elif term not in unlimited:
            limits[term] = limit

    for name in profile.get("avoid_ingredients", []):
        typed = name.lower().strip()
        add(synonyms.get(typed, typed), f"stated allergen: {name}", from_user=True)
        if vocabulary is not None and typed not in vocabulary:  # not a name we know: maybe a typo
            for close in similar_known_names(typed, vocabulary):
                add(synonyms.get(close, close), f"stated allergen: {name} (read as '{close}')", from_user=True)

    for category in profile.get("avoid_categories", []):
        category = category.lower()
        if category not in categories:  # fail loudly: a typo here would silently skip a safety rule
            raise ValueError(f"unknown allergen category: {category!r}")
        reason = f"stated allergen category: {category}"
        add(category, reason, from_user=True)  # so a misspelled "fragrence" is caught
        for ingredient in categories[category]:
            add(ingredient, reason, from_user=True)
        for keyword in category_keywords.get(category, []):
            keywords.setdefault(keyword, reason)

    for drug in profile.get("prescriptions", []):
        drug = drug.lower()
        if drug not in rules:
            raise ValueError(f"prescription not in rule table: {drug!r}")
        for cls in rules[drug]:
            reason = f"{drug} conflicts with {cls}"
            for ingredient in classes.get(cls, []):
                add(ingredient, reason, limit=class_limits.get((cls, ingredient)))
            for keyword in class_keywords.get(cls, []):
                keywords.setdefault(keyword, reason)

    # Also ban every other spelling of each banned name (same reason, same position limit).
    spellings = {}
    for variant, standard in synonyms.items():
        spellings.setdefault(standard, []).append(variant)
    for term in list(banned):
        for variant in spellings.get(term, []):
            add(variant, banned[term], limit=limits.get(term))

    return {"banned": banned, "keywords": keywords, "limits": limits}
