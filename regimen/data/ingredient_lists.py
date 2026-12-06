"""Load the product table as simple ingredient lists, ready for the scorer experiments.

Each product becomes a list of STANDARD ingredient names in label order (first = most
of the product). Products with an empty list, or a name over 60 characters that is not a known long
ingredient (an unsplit list or label text), are left out because their ingredients cannot be read cleanly.
"""
from pathlib import Path

import pandas as pd

from regimen.data.ingredient_frequency import is_long_name
from regimen.data.normalize import ingredient_names
from regimen.safety.knowledge import load_synonyms

PRODUCTS = Path(__file__).resolve().parents[2] / "data/processed/products_all.parquet"


def standard_names(raw_text: str, synonyms: dict) -> list:
    """Clean, standardize with the synonym file, and drop repeats (keeping the first position)."""
    names = [synonyms.get(n, n) for n in ingredient_names(raw_text)]
    return list(dict.fromkeys(names))


def load_pool(path: Path = PRODUCTS) -> dict:
    """{product code: [standard ingredient names in label order]}"""
    synonyms = load_synonyms()
    pool = {}
    for code, raw in pd.read_parquet(path)[["code", "ingredients_raw"]].itertuples(index=False):
        names = ingredient_names(raw)
        if names and not any(is_long_name(n) for n in names):
            pool[code] = standard_names(raw, synonyms)
    return pool


def curated_names(products: pd.DataFrame) -> list:
    """Every ingredient name used by the hand-curated products (rows whose "source" is "curated").
    The app treats these as recognized, so a curated product is not left out just because its
    names are not among the most common ones. It does not remove any safety check: banned
    ingredients are still found by name and by keyword. Only the typo check skips these names."""
    if "source" not in products:
        return []
    names = set()
    for raw in products.loc[products["source"] == "curated", "ingredients_raw"]:
        names.update(ingredient_names(raw))
    return sorted(names)
