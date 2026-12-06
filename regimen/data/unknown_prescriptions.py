"""Prescriptions that people entered but our rules do not cover yet.

    names = not_in_rules(profile["prescriptions"], set(load_rules()))
    save_requests(names)                    # when the person presses Build
    save_requests(names, email="a@b.com")   # when they also ask to be told

They go to data/unknown_prescriptions.csv, one row per prescription (and per email):
    requested_at, prescription, email, notified_at
Open that file, look at the names, and add the ones you can source to knowledge/rules.csv.
The file is not committed, because it can hold email addresses.

The app never sends email. Once a prescription is in rules.csv, run
    .venv/bin/python -m regimen.data.notify_prescriptions
to see who would be told (add --send to really send). notified_at is filled in after a send,
so nobody is emailed twice.
"""
import csv
import re
from datetime import datetime
from pathlib import Path

PATH = Path(__file__).resolve().parents[2] / "data/unknown_prescriptions.csv"
COLUMNS = ["requested_at", "prescription", "email", "notified_at"]
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def not_in_rules(prescriptions, known) -> list:
    """The prescription names (lowercase, no repeats) that are not in the rules."""
    names = (" ".join(str(p).lower().split()) for p in prescriptions)
    return [n for n in dict.fromkeys(names) if n and n not in known]


def is_valid_email(text: str) -> bool:
    return bool(EMAIL.match(text.strip()))


def load_requests(path: Path | None = None) -> list:
    path = path or PATH
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_requests(rows: list, path: Path | None = None):
    path = path or PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def save_requests(names, email: str = "", path: Path | None = None) -> int:
    """Add one row per name. A name already saved with the same email is not added again.
    Returns how many rows were added."""
    email = email.strip().lower()
    rows = load_requests(path)
    seen = {(r["prescription"], r["email"]) for r in rows}
    now = datetime.now().isoformat(timespec="seconds")
    new = [{"requested_at": now, "prescription": n, "email": email, "notified_at": ""}
           for n in names if (n, email) not in seen]
    if new:
        write_requests(rows + new, path)
    return len(new)


def due_notifications(known, path: Path | None = None) -> dict:
    """{email: [prescriptions]} for people who left an email, whose prescription is now in the
    rules, and who have not been told yet."""
    due = {}
    for r in load_requests(path):
        if r["email"] and not r["notified_at"] and r["prescription"] in known:
            due.setdefault(r["email"], []).append(r["prescription"])
    return due


def mark_notified(email: str, prescriptions, path: Path | None = None):
    """Fill in notified_at for these rows, after the email was sent."""
    now = datetime.now().isoformat(timespec="seconds")
    rows = load_requests(path)
    for r in rows:
        if r["email"] == email and r["prescription"] in prescriptions and not r["notified_at"]:
            r["notified_at"] = now
    write_requests(rows, path)
