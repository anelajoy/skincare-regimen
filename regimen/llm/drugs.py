"""Turn a typed prescription name into one or more drugs in our rule table, without guessing.

    match_drug("Retin-A 0.025% cream")  ->  {"status": "MATCHED", "actives": ["tretinoin"], "how": "alias", ...}
    match_drug("tretinion")             ->  MATCHED by a one-letter slip (how = "fuzzy")
    match_drug("metformin")        ->  {"status": "UNKNOWN", "actives": [], ...}

Plain code, no LLM. The order of attempts is:
    1. exact match with a drug in knowledge/rules.csv
    2. exact match with a brand name or short form in knowledge/drug_aliases.csv
    3. a close spelling (edit distance), allowed only when it is the ONLY close drug

A name that is not matched stays UNKNOWN. The pregnancy gate sends an unknown prescription to a
clinician, so a wrong match is much worse than no match: when two drugs are both nearly as close
(for example "tretinol" could mean tretinoin or retinol) we do NOT pick one.
"""
import csv
import re

from regimen.safety.knowledge import KNOWLEDGE, load_rules
from regimen.safety.screen import edit_distance

FILLER_WORDS = {"cream", "wash", "gel", "ointment", "lotion", "foam", "solution", "topical", "oral", "capsules",
                "capsule", "pills", "pill", "tablets", "tablet", "mg", "mcg", "g", "ml", "daily", "nightly",
                "prescription", "rx", "generic", "the", "my", "a", "of", "usp"}


def load_aliases() -> dict:
    """{alias: [actives]} from knowledge/drug_aliases.csv"""
    with open(KNOWLEDGE / "drug_aliases.csv", newline="", encoding="utf-8") as f:
        return {r["alias"]: [a.strip() for a in r["active"].split(";")] for r in csv.DictReader(f)}


def normalize(text: str) -> str:
    """Lowercase, drop strengths and form words: "Retin-A 0.025% Cream" -> "retin-a"."""
    text = re.sub(r"\d+([.,]\d+)?\s*(%|mg|mcg|g|ml)?", " ", text.lower())
    words = [w for w in re.split(r"[\s,/]+", text) if w and w not in FILLER_WORDS]
    return " ".join(words).strip(" .-")


def max_edits(name: str) -> int:
    """How many slips are allowed: none for short names, one for medium, two for long ones."""
    return 0 if len(name) < 6 else 1 if len(name) < 10 else 2


def match_drug(typed: str, actives=None, aliases=None) -> dict:
    actives = list(actives) if actives is not None else list(load_rules())
    aliases = aliases if aliases is not None else load_aliases()
    if "(" in typed:  # "Accutane (isotretinoin)": use it only if every part we recognize agrees
        parts = [match_drug(part, actives, aliases) for part in re.split(r"[()]", typed) if part.strip()]
        found = {tuple(p["actives"]) for p in parts if p["status"] == "MATCHED"}
        if len(found) == 1:
            return {**next(p for p in parts if p["status"] == "MATCHED"), "typed": typed}
        return {"status": "UNKNOWN", "actives": [], "how": "none", "typed": typed}
    name = normalize(typed)
    if name in actives:
        return {"status": "MATCHED", "actives": [name], "how": "exact", "typed": typed}
    if name in aliases:
        return {"status": "MATCHED", "actives": aliases[name], "how": "alias", "typed": typed}

    targets = {t: t for t in actives}
    targets.update({a: a for a in aliases})
    allowed = max_edits(name)
    close = {t: edit_distance(name, t, allowed + 1) for t in targets}
    best = [t for t, d in close.items() if 0 < d <= allowed]
    if allowed and len({tuple(aliases.get(t, [t])) for t in best}) == 1:
        # another, different drug within one more slip means we cannot tell which was meant
        rivals = {tuple(aliases.get(t, [t])) for t, d in close.items() if d <= allowed + 1}
        if len(rivals) == 1:
            t = min(best, key=lambda x: close[x])
            return {"status": "MATCHED", "actives": aliases.get(t, [t]), "how": "fuzzy", "typed": typed,
                    "read_as": t}
    words = name.split()
    if len(words) > 1:  # "differin adapalene": a brand and a generic name together
        parts = [match_drug(w, actives, aliases) for w in words]
        found = {tuple(p["actives"]) for p in parts if p["status"] == "MATCHED"}
        if all(p["status"] == "MATCHED" for p in parts) and len(found) == 1:  # every word known, all agree
            return {**parts[0], "how": "words", "typed": typed}
    return {"status": "UNKNOWN", "actives": [], "how": "none", "typed": typed}


def match_all(typed_names) -> dict:
    """Match a list of typed names. Returns {"prescriptions": [...], "corrections": [...]}.
    prescriptions: matched actives, plus the typed text of any unknown name (the gate refers those).
    corrections: what we assumed, so the app can show 'we read "tretinion" as tretinoin'."""
    actives, aliases = list(load_rules()), load_aliases()
    prescriptions, corrections = [], []
    for typed in typed_names:
        result = match_drug(typed, actives, aliases)
        if result["status"] == "MATCHED":
            prescriptions.extend(a for a in result["actives"] if a not in prescriptions)
            if result["how"] != "exact":
                corrections.append(f'"{typed}" read as {", ".join(result["actives"])}')
        elif typed.strip() and typed.strip() not in prescriptions:
            prescriptions.append(typed.strip())
    return {"prescriptions": prescriptions, "corrections": corrections}
