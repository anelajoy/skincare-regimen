"""Tests for the ingredient-name helpers. Run from the project folder:
    .venv/bin/python -m pytest test/test_ingredient_lists.py
"""
import pandas as pd

from regimen.data.ingredient_lists import curated_names


def test_curated_names_come_only_from_curated_rows():
    products = pd.DataFrame({"source": ["curated", "obf"], "ingredients_raw": ["Water, Zinc PCA", "Aqua, Parfum"]})
    names = curated_names(products)
    assert "zinc pca" in names and "parfum" not in names


def test_without_a_source_column_there_are_no_curated_names():
    assert curated_names(pd.DataFrame({"ingredients_raw": ["Water"]})) == []
