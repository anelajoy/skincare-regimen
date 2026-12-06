"""Tests for products that people add themselves. Run from the project folder:
    .venv/bin/python -m pytest test/test_user_products.py
"""
from regimen.data.user_products import (
    add_product,
    list_from_label_text,
    load_user_products,
)

LIST = "Water, Glycerin, Dimethicone, Panthenol"


def test_label_text_is_cut_down_to_the_list():
    text = "Uses: moisturizes. Directions: apply daily. Ingredients: Water, Glycerin, Panthenol. Warnings: external use only."
    assert list_from_label_text(text) == "Ingredients: Water, Glycerin, Panthenol"


def test_active_and_inactive_ingredients_are_both_kept():
    text = "Active ingredients: Zinc Oxide 20%. Inactive ingredients: Water, Glycerin. Directions: apply."
    assert list_from_label_text(text) == "Active ingredients: Zinc Oxide 20%. Inactive ingredients: Water, Glycerin"


def test_text_without_a_label_is_taken_as_the_list():
    assert list_from_label_text(" Water,  Glycerin,\n Panthenol ") == "Water, Glycerin, Panthenol"


def test_a_good_product_is_saved_and_loaded(tmp_path):
    path = tmp_path / "user.csv"
    result = add_product("Acme", "Soft Cream", "moisturizer", LIST, path=path)
    assert result["ok"] and result["code"] == "user-1"
    saved = load_user_products(path)
    assert saved.loc[0, "brand"] == "Acme" and saved.loc[0, "source"] == "user"
    assert add_product("acme", "soft cream", "moisturizer", LIST, path=path)["ok"] is False  # same product again


def test_bad_input_is_refused_and_nothing_is_written(tmp_path):
    path = tmp_path / "user.csv"
    assert not add_product("", "Cream", "moisturizer", LIST, path=path)["ok"]
    assert not add_product("Acme", "Cream", "serum", LIST, path=path)["ok"]
    assert not add_product("Acme", "Cream", "moisturizer", "just one thing", path=path)["ok"]
    assert not path.exists()


def test_no_file_means_no_user_products(tmp_path):
    assert load_user_products(tmp_path / "missing.csv").empty
