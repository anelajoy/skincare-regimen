"""Unknown-ingredient screen.

The problem: the synonym file does not know every ingredient name. A name we do not
know might still be a banned ingredient in disguise (a typo like "linalol", or a
glued-together name like "linalool tocopherol"). This screen handles that:

  1. A name is RECOGNIZED if it appears in the synonym file (as a variant or standard name).
  2. Every name is first turned into its standard name. If that is a banned term, the
     product is excluded (EXACT match).
  3. Any other name is compared with every banned term in two ways:
        keyword rule: the banned term appears inside it as a whole word (every name)
        fuzzy rule:   it is a few typing mistakes away from the banned term (unrecognized names only)
     A hit excludes the product with a POSSIBLE_MATCH reason.
  4. If too many names are unrecognized, the product is UNPARSEABLE (we cannot check it).

Everything here is plain code. No LLM is involved.
"""
import re

from regimen.data.ingredient_frequency import is_long_name
from regimen.data.normalize import ingredient_names, may_contain_names

DEFAULT_CUTOFF = 0.20    # unparseable if MORE than this share of names is unrecognized
MAX_NAME_LEN = 60        # a longer "name" is probably an unsplit list or label text
MIN_SIMILARITY = 0.85    # fuzzy rule: how alike two names must be (1.0 = identical)
GENERIC_TERMS = {"alcohol"}  # too common inside other names ("cetyl alcohol"): skip the keyword rule


def edit_distance(a: str, b: str, limit: int = None) -> int:
    """Number of single-letter inserts, deletes, changes or swaps of two neighbouring letters
    needed to turn a into b ("limnoene" -> "limonene" is ONE swap: a very common typing slip).
    With a limit, it gives up early once the answer must be above the limit and returns
    limit + 1 (we only care whether the distance is small, and this is much faster)."""
    two_rows_back = None
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            cost = min(previous[j] + 1,                  # delete a letter
                       current[j - 1] + 1,               # insert a letter
                       previous[j - 1] + (ca != cb))     # change a letter
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cost = min(cost, two_rows_back[j - 2] + 1)  # swap two neighbouring letters
            current.append(cost)
        if limit is not None and min(current) > limit and min(previous) > limit:  # every path is too costly
            return limit + 1
        two_rows_back, previous = previous, current
    return previous[-1]


def is_close(a: str, b: str) -> bool:
    """True if a and b are at least MIN_SIMILARITY alike.
    Short names (under 7 letters) must match exactly, which avoids false alarms."""
    longest = max(len(a), len(b))
    allowed = int(longest * (1 - MIN_SIMILARITY) + 1e-9)  # most mistakes we tolerate
    if abs(len(a) - len(b)) > allowed:                    # quick reject, saves time
        return False
    return edit_distance(a, b, limit=allowed) <= allowed


class Screen:
    def __init__(self, banned: dict, synonyms: dict, extra_recognized=(), keywords=None, limits=None):
        self.banned = banned
        self.keywords = keywords or {}   # {keyword: reason}: banned if a name contains the keyword
        self.limits = limits or {}       # {name: n}: banned only in the first n positions
        self.reasons = {**self.keywords, **banned}  # reason text for any banned name or keyword
        self.synonyms = synonyms
        self.recognized = set(synonyms) | set(synonyms.values()) | set(extra_recognized)
        # one whole-word pattern per banned term, built once
        self._keyword = [(t, re.compile(rf"(?<![a-z]){re.escape(t)}(?![a-z])"))
                         for t in banned if t not in GENERIC_TERMS]
        self._cache = {}

    def _keyword_hit(self, name: str):
        """Keyword rule: the banned term it contains as a whole word, or None."""
        key = ("keyword", name)
        if key not in self._cache:
            self._cache[key] = next((t for t, pattern in self._keyword if pattern.search(name)), None)
        return self._cache[key]

    def _fuzzy_hit(self, name: str):
        """Fuzzy rule: the banned term it is a few typos away from, or None."""
        key = ("fuzzy", name)
        if key not in self._cache:
            self._cache[key] = next((t for t in self.banned if is_close(name, t)), None)
        return self._cache[key]

    def analyze(self, raw_text) -> dict:
        """Look at one product. The result does not depend on the cutoff."""
        names = ingredient_names(raw_text)
        exact, possible, unrecognized = [], [], []
        for position, name in enumerate(names):
            standard = self.synonyms.get(name, name)
            keyword = next((k for k in self.keywords if k in name), None)
            if keyword:
                exact.append((name, keyword))
            elif standard in self.banned:
                # a name with a position limit only counts near the top of the list
                if position < self.limits.get(standard, len(names) + 1):
                    exact.append((name, standard))
            else:
                # The keyword rule runs on EVERY name, known or not: a known name such as
                # "parfum (natural)" must not slip through just because we have seen it before.
                term = self._keyword_hit(name)
                if name not in self.recognized:
                    unrecognized.append(name)
                    term = term or self._fuzzy_hit(name)  # typos are only checked for unknown names
                # a banned term with a position limit only counts near the top of the list here too,
                # so "silica dimethyl silylate" deep in the list does not trigger the "silica" rule
                if term and position >= self.limits.get(term, len(names) + 1):
                    term = None
                if term:
                    possible.append((name, term))
        # "May contain" names (usually colorants) are not in the main list, but the product might have
        # them, so a banned one still excludes the product. Names with a position limit are skipped:
        # they only matter in large amounts.
        may_contain = []
        for name in may_contain_names(raw_text):
            standard = self.synonyms.get(name, name)
            term = standard if standard in self.banned else self._keyword_hit(name)
            if term and term not in self.limits:
                may_contain.append((name, term))
        return {"names": names, "unrecognized": unrecognized, "exact": exact, "possible": possible,
                "may_contain": may_contain, "long_names": [n for n in names if is_long_name(n)]}

    def decide(self, info: dict, cutoff: float = DEFAULT_CUTOFF) -> dict:
        """Turn the analysis into a status (KEEP, EXCLUDE or UNPARSEABLE) plus reason codes."""
        if not info["names"]:
            return {"status": "UNPARSEABLE", "reasons": ["EMPTY_LIST"]}
        reasons = []
        if info["long_names"]:
            reasons.append(f"LONG_NAME: {len(info['long_names'])} name(s) over {MAX_NAME_LEN} characters")
        share = len(info["unrecognized"]) / len(info["names"])
        if share > cutoff:
            reasons.append(f"UNRECOGNIZED_SHARE: {share:.0%} of names unrecognized (cutoff {cutoff:.0%})")
        if reasons:
            return {"status": "UNPARSEABLE", "reasons": reasons}
        for name, term in info["exact"]:
            reasons.append(f"EXCLUDED: contains {term} ({self.reasons[term]})")
        for name, term in info["may_contain"]:
            reasons.append(f"EXCLUDED: may contain {term} ({self.reasons[term]})")
        for name, term in info["possible"]:
            reasons.append(f"POSSIBLE_MATCH: '{name}' resembles '{term}' ({self.reasons[term]})")
        return {"status": "EXCLUDE" if reasons else "KEEP", "reasons": reasons}
