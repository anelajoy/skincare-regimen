"""Build knowledge/canonical_ingredients.csv from the EU glossary of common ingredient names.

Source: Commission Implementing Decision (EU) 2022/677 (CELEX 32022D0677), Annex. It lists the
official INCI-style names (30,070 entries) in a three-column table on rotated pages, so the
text has to be read by position, not line by line.

    pip install pymupdf        # only needed for this one-off build, not for the app
    .venv/bin/python -m regimen.data.build_canonical path/to/CELEX_32022D0677_EN_TXT.pdf

For each page: find the three "Entry" headers (one per column), keep the words inside each
column, find the entry numbers, and give each number the words closest to it. A name that wraps
onto two lines sits on both sides of its number, so its words are sorted by line, then position.
"""
import csv
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "knowledge" / "canonical_ingredients.csv"
HEADER_WORDS = ("Entry", "Common", "Ingredient", "Name")
MAX_NAME_LENGTH = 120  # longer "names" are plant-extract mixtures spread over several lines, never on a label


def read_entries(pdf_path) -> dict:
    import pymupdf  # imported here so the rest of the project does not need it

    entries = {}
    for page in pymupdf.open(pdf_path):
        words = page.get_text("words")  # (x0, y0, x1, y1, text, ...)
        headers = sorted((w for w in words if w[4] == "Entry"), key=lambda w: -w[3])
        tops = [h[3] for h in headers]
        for i, top in enumerate(tops):
            upper = 1e9 if i == 0 else _cut(tops, i - 1)
            lower = _cut(tops, i)
            column = [w for w in words if lower < (w[1] + w[3]) / 2 <= upper
                      and w[4] not in HEADER_WORDS and w[0] > 60]
            numbers = [w for w in column if re.fullmatch(r"\d{1,5}", w[4]) and w[3] >= top - 4]
            for number in numbers:
                mine = [w for w in column if w not in numbers
                        and min(numbers, key=lambda n: abs(n[0] - w[0])) is number]
                mine.sort(key=lambda w: (round(w[0] / 5), -w[3]))
                if mine:
                    entries[int(number[4])] = " ".join(w[4] for w in mine)
    return entries


def _cut(tops, i):
    """The y position below which column i ends (the next column's header), or -1 for the last."""
    return tops[i + 1] + 1 if i + 1 < len(tops) else -1


def clean(raw: str) -> str:
    """Drop the page watermark words, page markers and soft hyphens that got mixed into a name."""
    raw = raw.replace("\xad ", "").replace("\xad", "")
    # the glossary is all capitals; the watermark ("Official Journal of the European Union") is not
    tokens = [t for t in raw.split()
              if not re.search(r"[a-z]", t) and t != "EN"
              and not re.fullmatch(r"\d{3}/\d+|\d{1,2}\.\d{1,2}\.\d{4}", t)]
    return " ".join(tokens)


def main(pdf_path):
    rows, seen = [], set()
    for entry, raw in sorted(read_entries(pdf_path).items()):
        name = clean(raw)
        if name and len(name) <= MAX_NAME_LENGTH and name.lower() not in seen:
            seen.add(name.lower())
            rows.append((entry, name.lower()))
    with open(OUT, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["entry", "name"])
        writer.writerows(rows)
    print(f"Wrote {len(rows)} names to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
