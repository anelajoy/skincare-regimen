"""Products that people add themselves, kept apart from our own data.

    result = add_product(brand, name, product_type, ingredient_text)
    users = load_user_products()

Why a separate file (data/user_added.csv, not committed): anyone can paste anything, so these lists
are not verified. They are used ONLY to answer "is this product good for me?" questions. They are
never put in the product table that the regimen picks, the safety evaluation or the experiments use.

Nothing here asks a language model for ingredients. The person pastes the list; this file only
cuts the label text down to the list, checks that code can read it, and saves it.
"""
import csv
import re
from pathlib import Path

import pandas as pd

from regimen.data.lookup import readable_names

PATH = Path(__file__).resolve().parents[2] / "data/user_added.csv"
COLUMNS = ["code", "brand", "product_name", "product_type", "ingredients_raw", "us_sold", "source"]
PRODUCT_TYPES = ("cleanser", "moisturizer", "sunscreen")
MIN_INGREDIENTS = 3  # a real list is longer; this catches a single word or a stray sentence

# where an ingredient list starts and where the rest of the label starts
START = re.compile(r"(?:(?:in)?active\s+)?ingr[eé]dients?\s*[:\-]", re.IGNORECASE)
STOP = re.compile(r"\b(?:directions?|warnings?|how to use|uses?\s*:|questions\??|other information|"
                  r"distributed by|manufactured|made in|caution|for external use)\b", re.IGNORECASE)


def list_from_label_text(text: str) -> str:
    """Cut pasted label text down to the ingredient list: start at the first 'ingredients:' (or
    'active ingredients:') and stop at 'Directions', 'Warnings' and similar. Text with no
    'ingredients:' label is taken to be the list itself."""
    text = " ".join(str(text).split())
    start = START.search(text)
    if start:
        text = text[start.start():]
        stop = STOP.search(text)
        if stop:
            text = text[:stop.start()]
    return text.strip(" .;")


def load_user_products(path: Path | None = None) -> pd.DataFrame:
    path = path or PATH
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(path, dtype={"code": str}).fillna("")


def add_product(brand: str, name: str, product_type: str, ingredient_text: str, path: Path | None = None) -> dict:
    """Check and save one product. Returns {"ok": True, "code", "ingredients_raw"} or {"ok": False, "error"}."""
    path = path or PATH
    brand, name = " ".join(brand.split()), " ".join(name.split())
    if not brand or not name:
        return {"ok": False, "error": "Please give the brand and the product name."}
    if product_type not in PRODUCT_TYPES:
        return {"ok": False, "error": "Please choose cleanser, moisturizer or sunscreen."}
    raw = list_from_label_text(ingredient_text)
    names = readable_names(raw)
    if len(names) < MIN_INGREDIENTS:
        return {"ok": False, "error": f"We could not read an ingredient list with at least {MIN_INGREDIENTS} "
                                      "ingredients. Paste it separated by commas."}
    existing = load_user_products(path)
    same = existing[(existing.brand.str.lower() == brand.lower()) & (existing.product_name.str.lower() == name.lower())]
    if not same.empty:
        return {"ok": False, "error": f"{brand} {name} was already added."}
    code = f"user-{len(existing) + 1}"
    new_file = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        if new_file:
            writer.writeheader()
        writer.writerow({"code": code, "brand": brand, "product_name": name, "product_type": product_type,
                         "ingredients_raw": raw, "us_sold": False, "source": "user"})
    return {"ok": True, "code": code, "ingredients_raw": raw}
