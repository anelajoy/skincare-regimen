"""Independent safety audit: re-checks the products the engine kept, using different code.

It reads the knowledge CSV files itself and searches the RAW ingredient text of a product.
It does NOT use the engine's splitter, cleaning, synonym lookup, fuzzy matching or any other
engine code, so a mistake in the engine's own logic cannot hide here. (test_audit.py checks that
this file imports none of that code.)

What it can and cannot show:
  - It CAN catch bugs in how the engine reads ingredient lists and applies the rules.
  - It CANNOT catch a wrong entry in the CSV files (e.g. an ingredient missing from a category),
    because it believes the same files. That needs a human with a source.

How it decides a product breaks a rule: the product's raw text contains a banned name as a whole
word. For every banned name it also searches all the other spellings listed in synonyms.csv.
Some banned names only count near the top of the list (position_limit in ingredient_classes.csv).
Here the position is estimated by counting separators before the match. That is cruder than the
engine, so the audit reports those cases as "limit" cases, apart from "hard" ones.
"""
import csv
import re
from collections import namedtuple
from pathlib import Path

KNOWLEDGE = Path(__file__).resolve().parents[2] / "knowledge"
SEPARATORS = re.compile(r"[,;•·|]")
# a standalone "alcohol" (ethanol) is banned, but "cetyl alcohol" (a fatty alcohol) is not
BARE_ALCOHOL = r"(?:^|(?<=[,;•·|]))\s*alcohol\s*(?=[.,;•·|]|$)"  # starts AFTER the separator, so it is counted

Needle = namedtuple("Needle", "text match limit why regex")
Hit = namedtuple("Hit", "text limit why")


def _read(filename):
    with open(KNOWLEDGE / filename, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Audit:
    def __init__(self):
        self.variants = {}     # standard name -> every spelling that means it (including itself)
        self.standard_of = {}  # any spelling -> its standard name
        for r in _read("synonyms.csv"):
            self.variants.setdefault(r["standard"], {r["standard"]}).add(r["variant"])
            self.standard_of[r["variant"]] = r["standard"]
        self.categories, self.classes = {}, {}
        for r in _read("allergen_categories.csv"):
            self.categories.setdefault(r["category"], []).append((r["ingredient"], r["match"], None))
        for r in _read("ingredient_classes.csv"):
            limit = int(r["position_limit"]) if r["position_limit"] else None
            self.classes.setdefault(r["class"], []).append((r["ingredient"], r["match"], limit))
        self.rules = {r["active"]: [c.strip() for c in r["conflicting_ingredient_classes"].split(";") if c.strip()]
                      for r in _read("rules.csv")}

    def ban_list(self, profile: dict) -> list:
        """Everything this user must not be shown, as a list of Needles. Use the INTENDED spelling
        of the profile (what the user meant), not what they typed."""
        wanted = {}  # (text, match) -> (limit, why)

        def add(name, match, limit, why):
            names = self.variants.get(name, {name}) if match == "exact" else {name}
            for text in names:
                key = (text, match)
                if limit is None or key not in wanted:  # a ban with no limit always wins
                    wanted[key] = (limit, why)

        for name in profile.get("avoid_ingredients", []):
            name = name.lower()
            add(self.standard_of.get(name, name), "exact", None, f"stated allergen: {name}")
        for category in profile.get("avoid_categories", []):
            if category.lower() not in self.categories:
                raise ValueError(f"unknown category {category!r}")
            for ingredient, match, limit in self.categories[category.lower()]:
                add(ingredient, match, limit, f"category: {category}")
        for drug in profile.get("prescriptions", []):
            for cls in self.rules[drug.lower()]:
                for ingredient, match, limit in self.classes.get(cls, []):
                    add(ingredient, match, limit, f"{drug} conflicts with {cls}")

        needles = []
        for (text, match), (limit, why) in wanted.items():
            if match == "contains":
                regex = None
            elif text == "alcohol":
                regex = re.compile(BARE_ALCOHOL)
            else:
                regex = re.compile(rf"(?<![a-z0-9]){re.escape(text)}(?![a-z0-9])")
            needles.append(Needle(text, match, limit, why, regex))
        return needles

    def hits(self, raw_text, needles: list) -> list:
        """The banned names found in this product's raw text (an empty list means it looks clean)."""
        text = str(raw_text).lower()
        found = []
        for n in needles:
            if n.match == "contains":
                if n.text in text:
                    found.append(Hit(n.text, n.limit, n.why))
                continue
            for m in n.regex.finditer(text):
                if n.limit is None or len(SEPARATORS.findall(text[:m.start()])) < n.limit:
                    found.append(Hit(n.text, n.limit, n.why))
                    break
        return found
