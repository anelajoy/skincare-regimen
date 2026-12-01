"""Tests for the scorer, baselines and synthetic user generator. Run from the project folder:
    .venv/bin/python -m pytest test/test_inference.py
"""
import random
from pathlib import Path

from regimen.inference.baselines import frequency_rank, odds_ratio_rank, random_rank
from regimen.inference.scorer import candidates, rank_suspects
from regimen.inference.synthetic import UserGenerator

R, T = "reacted", "tolerated"


def toy_history():
    # "x" is in every reacted product and in no tolerated one; "y" is in one of each
    return [(["aqua", "x", "y"], R), (["aqua", "x", "z"], R), (["aqua", "y", "w"], T), (["aqua", "w"], T)]


def test_scorer_puts_the_clear_culprit_first():
    result = rank_suspects(toy_history(), known=set())
    assert result["ranking"][0][0] == "x"
    assert result["patch_test"][0] == "x"


def test_candidates_only_come_from_reacted_products():
    assert candidates(toy_history()) == ["aqua", "x", "y", "z"]


def test_prior_lifts_a_known_allergen():
    history = [(["a", "b"], R), (["a", "b"], T)]  # a and b look identical
    plain = dict(rank_suspects(history, known=set(), use_prior=True)["ranking"])
    boosted = dict(rank_suspects(history, known={"b"}, use_prior=True)["ranking"])
    assert plain["a"] == plain["b"] and boosted["b"] > boosted["a"]


def test_earlier_position_scores_higher():
    scores = dict(rank_suspects([(["p0", "x1", "x2", "x3", "x4", "x5", "x6", "x7", "x8", "x9", "late"], R),
                                 (["early", "p1"], R)], known=set())["ranking"])
    assert scores["p0"] > scores["late"]


def test_abstains_with_no_reacted_product_or_many_ties():
    assert rank_suspects([(["a"], T), (["b"], T)])["abstain"]
    one_product = [(["i1", "i2", "i3", "i4", "i5", "i6", "i7", "i8"], R), (["z"], T)]  # 8 suspects all tied
    assert rank_suspects(one_product, known=set(), use_position=False)["abstain"]
    assert not rank_suspects(toy_history(), known=set())["abstain"]


def test_baselines_return_every_candidate_once():
    for method in (random_rank, frequency_rank, odds_ratio_rank):
        ranking = method(toy_history(), random.Random(1))
        assert sorted(ranking) == candidates(toy_history())


def test_odds_ratio_baseline_handles_zero_counts_without_crashing():
    history = [(["x"], R), (["x"], T), (["y"], R)]
    assert set(odds_ratio_rank(history)) == {"x", "y"}


POOL = {i: [f"i{i % 7}", f"i{(i * 3) % 11 + 20}", f"i{(i * 5) % 13 + 40}", "aqua"] for i in range(200)}


def test_generator_is_repeatable_and_history_contains_the_culprit():
    a = UserGenerator(POOL, seed=5).make_user(5, noise=0.1, confounder=0.2)
    b = UserGenerator(POOL, seed=5).make_user(5, noise=0.1, confounder=0.2)
    assert a == b
    assert any(a["culprit"] in names for names, _ in a["history"])
    assert a["culprit"] not in {"aqua", "glycerin"}


def test_generator_never_imports_scoring_code():
    source = Path("regimen/inference/synthetic.py").read_text()
    imports = [line for line in source.splitlines() if line.startswith(("import ", "from "))]
    assert not any("scorer" in line or "baselines" in line for line in imports)
