"""3B-9: one source of numeral equivalence (domain, pure)."""

import pytest

from domain.value_objects.numerals import (
    has_name,
    numeral_value,
    numerals_equivalent,
    same_name,
    same_numerals,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("word", "value"),
    [
        ("3", 3),
        ("06", 6),
        ("2003", 2003),
        ("iii", 3),
        ("iv", 4),
        ("xx", 20),
        ("five", 5),
        ("twenty", 20),
        ("cinco", 5),
        ("dieciseis", 16),
        ("veinte", 20),
        ("iiii", 4),  # real stylized title: "Call of Duty: Black Ops IIII"
    ],
)
def test_numeral_value_reads_arabic_roman_and_words(word: str, value: int) -> None:
    assert numeral_value(word) == value


@pytest.mark.parametrize("word", ["", "xxi", "zero", "fifa", "ops", "vix", "iiiii", "dlc", "4k"])
def test_numeral_value_is_none_for_other_words(word: str) -> None:
    assert numeral_value(word) is None


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("iii", "3"),
        ("3", "three"),
        ("tres", "iii"),
        ("v", "five"),
        ("06", "2006"),
        ("17", "2017"),
        ("99", "1999"),
        ("06", "6"),
        ("2017", "17"),
    ],
)
def test_equivalent_numerals(left: str, right: str) -> None:
    assert numerals_equivalent(left, right)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("06", "2003"),
        ("18", "19"),
        ("ii", "iii"),
        ("4", "v"),
        ("3", "2003"),  # one digit is not a year
        ("2017", "1917"),
        ("17", "2117"),  # only 19xx / 20xx
        ("fifa", "fifa"),  # not numerals
        ("3", "fifa"),
    ],
)
def test_different_numerals(left: str, right: str) -> None:
    assert not numerals_equivalent(left, right)


@pytest.mark.parametrize(
    ("text", "name", "same"),
    [
        ("formula one 06", "formula one 2003", False),
        ("formula one 06", "formula one 2006", True),
        ("gta 4", "gta v", False),
        ("fifa 18", "fifa 19", False),
        ("black ops iii", "black ops 3", True),
        ("synthetic quest", "synthetic quest 2", False),
        ("synthetic quest 2", "synthetic quest", False),
        ("resident evil 2", "resident evil 3", False),
        ("resident evil", "resident evil village", True),  # no numeral on either side
        ("fifa 17", "fifa 2017", True),
    ],
)
def test_same_numerals_compares_the_sets(text: str, name: str, same: bool) -> None:
    assert same_numerals(text, name) is same


@pytest.mark.parametrize(
    ("left", "right", "same"),
    [
        ("call of duty black ops iii", "call of duty black ops 3", True),
        ("grand theft auto five", "grand theft auto v", True),
        ("call of duty black ops ii", "call of duty black ops iii", False),
        ("call of duty black ops", "call of duty black ops 3", False),
        ("fifa 17", "fifa 2017", True),
        ("fifa 17", "pes 2017", False),
        ("the sims 4", "the sims 4", True),
    ],
)
def test_same_name_only_lets_numerals_change_form(left: str, right: str, same: bool) -> None:
    assert same_name(left, right) is same
    assert same_name(right, left) is same


def test_has_name_looks_in_a_collection() -> None:
    names = {"call of duty black ops 3", "fifa 23"}
    assert has_name(names, "call of duty black ops iii")
    assert not has_name(names, "call of duty black ops ii")
