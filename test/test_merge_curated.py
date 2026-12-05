"""Tests for the curated-product check and merge. Run from the project folder:
    .venv/bin/python -m pytest test/test_merge_curated.py
"""
import pandas as pd

from regimen.data.merge_curated import check_rows, make_code, to_dataset_rows

OBF = pd.DataFrame({"brand": ["Neutrogena"], "product_name": ["Hydro Boost Water Gel"]})
GOOD_LIST = "Water, Glycerin, Dimethicone, Niacinamide, Phenoxyethanol, Carbomer"


def curated(**overrides):
    row = {"brand": "CeraVe", "product_name": "Moisturizing Cream", "product_type": "moisturizer",
           "ingredients_raw": GOOD_LIST, "source_url": "https://example.com/p", "date_checked": "2026-12-02"}
    row.update(overrides)
    return pd.DataFrame([row])


def test_a_good_row_has_no_errors_or_warnings():
    assert check_rows(curated(), OBF) == ([], [])


def test_empty_fields_wrong_type_and_unreadable_list_are_errors():
    assert "empty brand" in check_rows(curated(brand=""), OBF)[0][0]
    assert "product_type" in check_rows(curated(product_type="serum"), OBF)[0][0]
    assert "can't read" in check_rows(curated(ingredients_raw="x" * 90), OBF)[0][0]
    assert "row 2" in check_rows(curated(ingredients_raw=""), OBF)[0][0]  # first data row is row 2


def test_repeated_product_is_an_error():
    both = pd.concat([curated(), curated()], ignore_index=True)
    errors, _ = check_rows(both, OBF)
    assert any("same product as row 2" in e for e in errors)


def test_short_list_missing_url_and_bad_date_are_warnings_only():
    errors, warnings = check_rows(curated(ingredients_raw="water, glycerin", source_url="", date_checked="soon"), OBF)
    assert errors == [] and len(warnings) == 3


def test_product_already_in_obf_is_a_warning():
    errors, warnings = check_rows(curated(brand="neutrogena", product_name="HYDRO BOOST water gel"), OBF)
    assert errors == [] and any("replace" in w for w in warnings)


def test_missing_columns_are_reported():
    errors, _ = check_rows(pd.DataFrame({"brand": ["x"]}), OBF)
    assert "missing these columns" in errors[0]


def test_dataset_rows_match_the_product_table_format():
    rows = to_dataset_rows(curated(product_type=" Moisturizer "))
    assert list(rows.columns) == ["code", "product_name", "brand", "categories_tags", "countries_tags",
                                  "ingredients_raw", "product_type", "face_confidence", "us_sold", "source"]
    assert rows.loc[0, "product_type"] == "moisturizer" and bool(rows.loc[0, "us_sold"])
    assert rows.loc[0, "source"] == "curated" and rows.loc[0, "code"] == make_code("CeraVe", "Moisturizing Cream")


def test_code_is_stable_and_far_from_real_barcodes():
    assert make_code("A", "B") == make_code(" a ", "b") and make_code("A", "B") > 9_000_000_000_000
