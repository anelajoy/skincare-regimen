"""Check the hand-collected products in data/curated/curated_products.csv and merge them
with the Open Beauty Facts products.

Fill in one row per product (open the CSV in Excel, Numbers or a text editor):
    brand, product_name   as printed on the product
    product_type          cleanser, moisturizer or sunscreen
    ingredients_raw       the full list copied from the label or the maker's website, separated by
                          commas, in label order (for sunscreens paste the active AND inactive lists)
    source_url            the page you copied it from
    date_checked          when you copied it, for example 2026-12-02

Then run from the project folder:
    .venv/bin/python -m regimen.data.merge_curated

Errors (a missing field, an unreadable list, a repeated product) stop the merge and are listed by
row number. Warnings (a very short list, a missing URL) are shown but do not stop it.
The result is written to data/processed/products_all.parquet, in the same format as
products_raw.parquet. products_raw.parquet itself is never changed.
"""
import sys
import zlib
from pathlib import Path

import pandas as pd

from regimen.data.lookup import readable_names

ROOT = Path(__file__).resolve().parents[2]
CURATED = ROOT / "data/curated/curated_products.csv"
RAW = ROOT / "data/processed/products_raw.parquet"
OUT = ROOT / "data/processed/products_all.parquet"

REQUIRED = ["brand", "product_name", "product_type", "ingredients_raw", "source_url", "date_checked"]
TYPES = {"cleanser", "moisturizer", "sunscreen"}
CODE_BASE = 9_000_000_000_000  # far above real barcodes, so codes cannot clash
MIN_INGREDIENTS = 5            # a shorter list is probably cut off


def product_key(brand, name) -> str:
    return f"{str(brand).strip().lower()}|{str(name).strip().lower()}"


def make_code(brand, name) -> int:
    """The same product always gets the same code, even if you reorder or insert rows."""
    return CODE_BASE + zlib.crc32(product_key(brand, name).encode())


def check_rows(curated: pd.DataFrame, obf: pd.DataFrame):
    """Returns (errors, warnings), each a list of text lines. Row numbers match the CSV file."""
    errors, warnings = [], []
    missing = [c for c in REQUIRED if c not in curated.columns]
    if missing:
        return [f"the CSV is missing these columns: {', '.join(missing)}"], []

    obf_keys = {product_key(b, n) for b, n in zip(obf["brand"].fillna(""), obf["product_name"].fillna(""))}
    seen = {}
    for i, row in curated.iterrows():
        where = f"row {i + 2}"  # +2: the header is row 1 and counting starts at 1
        blanks = [c for c in ("brand", "product_name", "product_type", "ingredients_raw")
                  if not str(row[c]).strip()]
        if blanks:
            errors.append(f"{where}: empty {', '.join(blanks)}")
            continue
        label = f"{row['brand']} {row['product_name']}"
        if row["product_type"].strip().lower() not in TYPES:
            errors.append(f"{where} ({label}): product_type must be one of {sorted(TYPES)}")
        names = readable_names(row["ingredients_raw"])
        if not names:
            errors.append(f"{where} ({label}): can't read the ingredient list (it is empty, or has a "
                          f"name over 60 characters). Separate the ingredients with commas.")
        else:
            if len(names) < MIN_INGREDIENTS:
                warnings.append(f"{where} ({label}): only {len(names)} ingredients, was the list cut off?")
        if not str(row["source_url"]).strip().lower().startswith("http"):
            warnings.append(f"{where} ({label}): no source_url")
        if pd.isna(pd.to_datetime(str(row["date_checked"]), errors="coerce")):
            warnings.append(f"{where} ({label}): date_checked is missing or not a date")

        key = product_key(row["brand"], row["product_name"])
        if key in seen:
            errors.append(f"{where} ({label}): same product as row {seen[key]}")
        seen[key] = i + 2
        if key in obf_keys:
            warnings.append(f"{where} ({label}): also in Open Beauty Facts, the curated row will replace it")
    return errors, warnings


def to_dataset_rows(curated: pd.DataFrame) -> pd.DataFrame:
    """Same columns as products_raw.parquet."""
    return pd.DataFrame({
        "code": [make_code(b, n) for b, n in zip(curated["brand"], curated["product_name"])],
        "product_name": curated["product_name"].str.strip(),
        "brand": curated["brand"].str.strip(),
        "categories_tags": "en:curated",
        "countries_tags": "en:united-states",
        "ingredients_raw": curated["ingredients_raw"].str.strip(),
        "product_type": curated["product_type"].str.strip().str.lower(),
        "face_confidence": "high",
        "us_sold": True,
        "source": "curated",
    })


def shown(path: Path) -> Path:
    """The path relative to the project folder when possible (shorter to read)."""
    return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path


def main() -> int:
    curated = pd.read_csv(CURATED, dtype=str, keep_default_na=False)
    if curated.empty:
        print(f"{shown(CURATED)} has no products yet. Add rows, then run this again.")
        return 0
    obf = pd.read_parquet(RAW)
    errors, warnings = check_rows(curated, obf)
    for line in warnings:
        print("WARNING:", line)
    for line in errors:
        print("ERROR:  ", line)
    if errors:
        print(f"\n{len(errors)} error(s): nothing was merged. Fix the rows above and run this again.")
        return 1

    rows = to_dataset_rows(curated)
    keys = {product_key(b, n) for b, n in zip(curated["brand"], curated["product_name"])}
    is_replaced = [product_key(b, n) in keys for b, n in zip(obf["brand"].fillna(""), obf["product_name"].fillna(""))]
    merged = pd.concat([obf[[not r for r in is_replaced]], rows], ignore_index=True)
    merged = merged.astype({"code": "int64"})
    merged.to_parquet(OUT, index=False)

    print(f"\nMerged {len(rows)} curated products ({sum(is_replaced)} replaced an Open Beauty Facts row).")
    print(f"{len(merged)} products in total, {int(merged['us_sold'].sum())} US-tagged. Saved {shown(OUT)}")
    print(rows["product_type"].value_counts().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
