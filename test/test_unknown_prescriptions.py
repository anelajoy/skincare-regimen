"""Tests for the unknown-prescription log and the notify script. Run from the project folder:
    .venv/bin/python -m pytest test/test_unknown_prescriptions.py
"""
from regimen.data.notify_prescriptions import notify
from regimen.data.unknown_prescriptions import (
    due_notifications,
    is_valid_email,
    load_requests,
    not_in_rules,
    save_requests,
)

KNOWN = {"tretinoin", "spironolactone"}


def test_only_names_outside_the_rules_are_kept_lowercase_without_repeats():
    assert not_in_rules(["Metformin", " metformin ", "tretinoin", "", "Hydroxy  urea"], KNOWN) == ["metformin", "hydroxy urea"]


def test_email_check_is_simple():
    assert is_valid_email(" a@b.co ") and not is_valid_email("a@b") and not is_valid_email("nope")


def test_requests_are_saved_once_per_name_and_email(tmp_path):
    path = tmp_path / "r.csv"
    assert save_requests(["metformin"], path=path) == 1
    assert save_requests(["metformin"], path=path) == 0
    assert save_requests(["metformin"], email="A@B.com", path=path) == 1
    assert [(r["prescription"], r["email"]) for r in load_requests(path)] == [("metformin", ""), ("metformin", "a@b.com")]


def test_nothing_is_due_until_the_prescription_is_in_the_rules(tmp_path):
    path = tmp_path / "r.csv"
    save_requests(["metformin", "x"], email="a@b.com", path=path)
    assert due_notifications(KNOWN, path) == {}
    assert due_notifications(KNOWN | {"metformin"}, path) == {"a@b.com": ["metformin"]}


def test_dry_run_sends_nothing_and_a_real_send_marks_people_so_they_are_told_once(tmp_path):
    path = tmp_path / "r.csv"
    save_requests(["metformin"], path=path)                       # no email: never contacted
    save_requests(["metformin"], email="a@b.com", path=path)
    known = KNOWN | {"metformin"}
    assert notify(known, send=None, path=path) == [("a@b.com", ["metformin"])]
    assert all(not r["notified_at"] for r in load_requests(path))  # a dry run changes nothing
    sent = []
    assert notify(known, send=sent.append, path=path, sender="me@x.org") == [("a@b.com", ["metformin"])]
    assert len(sent) == 1 and sent[0]["To"] == "a@b.com" and "metformin" in sent[0].get_content()
    assert notify(known, send=sent.append, path=path) == [] and len(sent) == 1  # second run: nobody left
