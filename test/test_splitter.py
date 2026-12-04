"""Tests for the ingredient splitter. Run from the project folder:
    .venv/bin/python -m pytest test/test_splitter.py
"""
from regimen.data.ingredient_frequency import LONG_NAME, is_long_name, split_ingredients
from regimen.safety.screen import MAX_NAME_LEN


def test_long_name_limit_matches_the_screen():
    assert LONG_NAME == MAX_NAME_LEN


def test_a_real_long_ingredient_name_is_not_treated_as_junk():
    name = "hydroxyethyl acrylate/sodium acryloyldimethyl taurate copolymer"  # 63 characters, on real labels
    assert len(name) > LONG_NAME and is_long_name(name) is False
    assert split_ingredients(f"water, glycerin, {name}, dimethicone") == ["water", "glycerin", name, "dimethicone"]
    assert is_long_name("flush gently and thoroughly with water if irritation persists") is True  # label text


def test_normal_comma_list_is_unchanged():
    assert split_ingredients("Aqua, Glycerin, Parfum (Fragrance), 1,2-Hexanediol") == \
        ["aqua", "glycerin", "parfum (fragrance)", "1,2-hexanediol"]


def test_bullet_list_is_split_only_when_commas_fail():
    names = split_ingredients("AQUA / WATER • ALCOHOL DENAT. • HOMOSALATE • ETHYLHEXYL SALICYLATE • "
                              "BIS-ETHYLHEXYLOXYPHENOL METHOXYPHENYL TRIAZINE • GLYCERIN")
    assert names == ["aqua / water", "alcohol denat", "homosalate", "ethylhexyl salicylate",
                     "bis-ethylhexyloxyphenol methoxyphenyl triazine", "glycerin"]


def test_spaced_dash_list_is_split():
    names = split_ingredients("butane - aqua / water - dicaprylyl ether - homosalate - octocrylene - "
                              "butyl methoxydibenzoylmethane - dimethicone - glycerin")
    assert names[:3] == ["butane", "aqua / water", "dicaprylyl ether"] and max(map(len, names)) <= LONG_NAME


def test_full_stop_list_is_split():
    names = split_ingredients("water. sodium laureth sulfate. coceth sulfate. polysorbate 20. glycerin. "
                              "fragrance (parfum). sodium benzoate. lauric acid. disodium edta. citric acid")
    assert "glycerin" in names and "polysorbate 20" in names and len(names) == 10


def test_label_text_after_the_list_is_cut():
    names = split_ingredients("water, glycerin, linalool, phenoxyethanol, dimethicone, carbomer, xanthan gum, "
                              "made in france. www.example.com for questions or comments call us now at the "
                              "number on the back of the pack and our team will help")
    assert names[-1] == "xanthan gum" and max(map(len, names)) <= LONG_NAME


def test_junk_before_an_ingredients_marker_is_dropped():
    names = split_ingredients("69594631 - INGREDIENTS : AQUA / WATER, DIMETHICONE, GLYCERIN, " + "x" * 70)
    assert names[0] == "aqua / water"


def test_bracketed_sub_list_is_split_as_a_last_resort():
    names = split_ingredients("water, glycerin, soothing complex: [sodium hyaluronate, magnolia officinalis bark "
                              "extract, boswellia serrata extract], dimethicone")
    assert "sodium hyaluronate" in names and "dimethicone" in names and max(map(len, names)) <= LONG_NAME


def test_round_brackets_never_cut_an_ingredient_in_pieces():
    # a long unsplit name goes through the last-resort split; "(sunflower)" must stay inside its ingredient
    names = split_ingredients("water, glycerin, x" * 1 + "palmitoyl tripeptide-1 helianthus annuus (sunflower) seed oil, "
                              "[sodium hyaluronate, magnolia officinalis bark extract, boswellia serrata extract, "
                              "butyrospermum parkii (shea) butter, dimethicone, carbomer]")
    assert "butyrospermum parkii (shea) butter" in names
    assert "sunflower" not in names and "shea" not in names


def test_text_that_cannot_be_split_stays_long():
    names = split_ingredients("sodium chloride coco-glucoside salicylic acid sodium benzoate parfum zinc pca "
                              "glycery laurate potassium sorbate citric acid bisabolol sodium hydroxide")
    assert max(map(len, names)) > LONG_NAME  # no separators: stays unparseable instead of being guessed at


def test_unclosed_bracket_does_not_swallow_the_rest_of_the_list():
    names = split_ingredients("water, glycerin, sigesbeckia orientalis (st. paul's wort extract, " +
                              ", ".join(["ingredient number %d" % i for i in range(12)]))
    assert len(names) > 5
