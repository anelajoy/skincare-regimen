"""
ingredient_frequency.py

Counts how many products contain each ingredient, so you know which
ingredients the synonym dictionary and allergen-category map must cover first.

Usage:
    python ingredient_frequency.py path/to/products.csv
    python ingredient_frequency.py path/to/products.csv --ingredients-col ingredients_text --type-col product_type

Outputs (written next to this script):
    ingredient_frequency.csv          one row per raw ingredient name, with counts
    ingredient_frequency_by_type.csv  the same counts split by product type (if a type column exists)
"""

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

import pandas as pd


def load_products(path: Path) -> pd.DataFrame:
    """Load CSV, Parquet, or JSON, depending on the file extension."""
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        return pd.read_parquet(path)
    if suffix in (".json", ".jsonl"):
        return pd.read_json(path, lines=(suffix == ".jsonl"))
    return pd.read_csv(path)


# A name longer than this is probably an unsplit list or label text, not one ingredient.
# Same value as MAX_NAME_LEN in regimen/safety/screen.py (a test checks they match).
LONG_NAME = 60


def _load_long_name_exceptions() -> set:
    """A few real ingredients have names over LONG_NAME characters (knowledge/long_names.csv)."""
    path = Path(__file__).resolve().parents[2] / "knowledge" / "long_names.csv"
    if not path.exists():
        return set()
    with open(path, newline="", encoding="utf-8") as f:
        return {row["name"].strip().lower() for row in csv.DictReader(f)}


LONG_NAME_EXCEPTIONS = _load_long_name_exceptions()


def is_long_name(name: str) -> bool:
    """True if a name is too long to be one ingredient (and is not a known long ingredient)."""
    return len(name) > LONG_NAME and name not in LONG_NAME_EXCEPTIONS


PAREN_LIMIT = 80      # an opening bracket never swallows more than this many characters
MIN_PIECES = 3        # a repair split must give at least this many pieces to count as a list

# Repair step: used only when the normal split leaves a name over LONG_NAME characters.
TRAILING_LABEL = re.compile(r"\b(?:made in|www\.|questions\??|comments\?|directions|distributed by|dist\.|warning|call us)")
LEADING_MARKER = re.compile(r"(?<!active )(?:ingredients?|ingr[eé]dients?|composition|inci)\s*:")
ALTERNATIVE_SEPARATORS = [r"\s*[•·|;]\s*",   # bullets, pipes, semicolons
                          r"\s+[-–—]\s+",     # a dash with spaces around it ("aqua - glycerin")
                          r"\.\s+",           # a full stop then a space ("aqua. glycerin.")
                          r"[,\[\]]"]         # last resort: commas inside brackets ("complex: [a, b, c]").
                                              # Round brackets stay put: "helianthus annuus (sunflower) seed oil"
                                              # is ONE ingredient and must not be cut at the "(".


def _tidy(part: str) -> str:
    part = part.replace("\x00", ",")  # put the protected commas back
    return re.sub(r"\s+", " ", part).strip(" .;:")


def _split_on_commas(text: str) -> list[str]:
    """Split on commas outside parentheses, so "parfum (fragrance)" stays whole."""
    parts, depth, current = [], 0, []
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]" and depth > 0:
            depth -= 1
        if ch == "," and (depth == 0 or len(current) > PAREN_LIMIT):  # a bracket that never closes
            depth = 0                                                 # must not swallow the rest
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return [p for p in (_tidy(p) for p in parts) if p]


def _resplit(part: str) -> list[str]:
    """Try to cut one long name into several, using bullets, spaced dashes, or full stops."""
    for pattern in ALTERNATIVE_SEPARATORS:
        pieces = [p for p in (_tidy(p) for p in re.split(pattern, part)) if p]
        if len(pieces) >= MIN_PIECES:
            result = []
            for piece in pieces:
                result += _resplit(piece) if is_long_name(piece) else [piece]
            return result
    return [part]


def _repair(text: str) -> list[str]:
    """Second try for a product whose first split left a long name."""
    # 1. Cut label text after the list ("made in ...", "www....", "questions or comments?").
    match = TRAILING_LABEL.search(text)
    if match and match.start() > 20:
        text = text[:match.start()]
    # 2. If the list starts after an "ingredients :" marker with only junk before it, drop the junk.
    markers = list(LEADING_MARKER.finditer(text))
    if markers and text[:markers[-1].start()].count(",") <= 2:
        text = text[markers[-1].end():]
    # 3. Split on commas again, then try to cut any name that is still too long.
    parts = []
    for part in _split_on_commas(text):
        parts += _resplit(part) if is_long_name(part) else [part]
    return parts


MAY_CONTAIN = r"\bmay contain\b|\[\+/-\]|\(\+/-\)|\+/-"


def may_contain_names(text: str) -> list[str]:
    """The names after "may contain" / "+/-" (usually colorants). split_ingredients leaves them out of
    the ingredient list, but a safety check must still look at them: they may be in the product."""
    if not isinstance(text, str):
        return []
    names = []
    for part in re.split(MAY_CONTAIN, text.lower())[1:]:
        part = part.replace("*", " ")
        part = re.sub(r"(?<!\w)(\d+),(?=\d)", "\\1\x00", part)
        names += _split_on_commas(part)
    return names


def split_ingredients(text: str) -> list[str]:
    """
    Turn one INCI string into a list of cleaned ingredient names.
    This is deliberately simple: it lowercases, removes footnote marks and
    "may contain" sections, and splits on commas that are not inside parentheses.
    If that leaves a name over LONG_NAME characters (a list that was not separated
    by commas, or label text around the list), _repair tries again. Products that
    split cleanly the first time are never touched by the repair step.
    Real normalization (synonyms) happens later, in the dictionary you build.
    """
    if not isinstance(text, str) or not text.strip():
        return []

    text = text.lower()
    # Drop "may contain / +/-" sections, which list optional colorants.
    text = re.split(MAY_CONTAIN, text)[0]
    # Drop label prefixes such as "ingredients:" or "inci:".
    text = re.sub(r"^\s*(ingredients|inci)\s*:\s*", "", text)
    # Remove footnote marks like * or ** (often "organic"). A space, not "": "linalool*biologique"
    # must not become "linaloolbiologique".
    text = text.replace("*", " ")
    # "Active ingredients: avobenzone 3% Inactive ingredients: water" is two lists in one string:
    # the label words mark where one list ends and the next begins, so treat them as commas.
    text = re.sub(r"\b(?:in)?active\s+ingr[eé]dients?\s*:", ",", text)

    # Protect commas inside chemical numbers like "1,2-hexanediol" (a digit, a comma,
    # then a digit). Without this the name would be cut into "1" and "2-hexanediol".
    text = re.sub(r"(?<!\w)(\d+),(?=\d)", "\\1\x00", text)

    cleaned = _split_on_commas(text)
    if any(is_long_name(name) for name in cleaned):
        cleaned = _repair(text)
    return cleaned


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("products", type=Path, help="File produced by ingest.py")
    parser.add_argument("--ingredients-col", default="ingredients_text", help="Column holding the INCI list")
    parser.add_argument("--type-col", default="product_type", help="Column holding cleanser/moisturizer/sunscreen")
    parser.add_argument("--top", type=int, default=50, help="How many top ingredients to print")
    args = parser.parse_args()

    df = load_products(args.products)
    if args.ingredients_col not in df.columns:
        raise SystemExit(f"Column '{args.ingredients_col}' not found. Available columns: {list(df.columns)}")

    df["_ingredients"] = df[args.ingredients_col].apply(split_ingredients)
    n_products = len(df)
    n_empty = int((df["_ingredients"].str.len() == 0).sum())

    # Count each ingredient once per product (document frequency), not per mention.
    counts = Counter()
    for ings in df["_ingredients"]:
        counts.update(set(ings))

    out = pd.DataFrame(counts.most_common(), columns=["ingredient", "n_products"])
    out["pct_products"] = (100 * out["n_products"] / n_products).round(2)
    out["cumulative_pct_mentions"] = (100 * out["n_products"].cumsum() / out["n_products"].sum()).round(2)

    here = Path(__file__).resolve().parent
    out.to_csv(here / "ingredient_frequency.csv", index=False)

    print(f"Products: {n_products}  |  with no parseable ingredients: {n_empty}")
    print(f"Distinct raw ingredient names: {len(out)}")
    for k in (100, 200, 500):
        if len(out) >= k:
            print(f"Top {k} names cover {out['cumulative_pct_mentions'].iloc[k - 1]}% of all ingredient mentions")
    print(f"\nTop {args.top} ingredients:")
    print(out.head(args.top).to_string(index=False))

    if args.type_col in df.columns:
        rows = []
        for ptype, group in df.groupby(args.type_col):
            c = Counter()
            for ings in group["_ingredients"]:
                c.update(set(ings))
            for ing, n in c.items():
                rows.append({"product_type": ptype, "ingredient": ing, "n_products": n,
                             "pct_of_type": round(100 * n / len(group), 2)})
        by_type = pd.DataFrame(rows).sort_values(["product_type", "n_products"], ascending=[True, False])
        by_type.to_csv(here / "ingredient_frequency_by_type.csv", index=False)
        print(f"\nWrote per-type counts for: {sorted(df[args.type_col].unique())}")


if __name__ == "__main__":
    main()