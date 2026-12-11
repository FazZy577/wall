"""Numeral equivalence: the one source for detection, name identity and aliases (3B-9).

Pure domain. Works on NORMALIZED text (lowercase words separated by spaces). A numeral
is a digit run, a roman numeral from i to xx ("iiii", the clock-face 4, too), or a
number word from one/uno to twenty/veinte. Two numerals are equivalent when they have
the same value, or when one is two digits and the other the year 19xx/20xx that ends in them ("06" = "2006",
"17" = "2017"). Zero is not a numeral ("Horizon Zero Dawn").

3B-10: the equivalence BLOCKS (name taken, alias collision, refused approximate
matches) and lets a seed link happen only behind the platform guard after IGDB; it
never CONFIRMS an identity without IGDB (KNOWN needs the identical name).
"""

from collections.abc import Iterable
from functools import lru_cache
from typing import Final

_ROMAN: Final = (
    "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x",
    "xi", "xii", "xiii", "xiv", "xv", "xvi", "xvii", "xviii", "xix", "xx",
)  # fmt: skip
_ENGLISH: Final = (
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
    "eighteen", "nineteen", "twenty",
)  # fmt: skip
_SPANISH: Final = (
    "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez",
    "once", "doce", "trece", "catorce", "quince", "dieciseis", "diecisiete", "dieciocho",
    "diecinueve", "veinte",
)  # fmt: skip
_WORDS: Final = {
    word: value
    for table in (_ROMAN, _ENGLISH, _SPANISH)
    for value, word in enumerate(table, start=1)
} | {"iiii": 4}  # the clock-face 4, a real stylized title ("Call of Duty: Black Ops IIII")


def numeral_value(word: str) -> int | None:
    """The value of one numeral word, or None when the word is not a numeral."""
    if word.isascii() and word.isdecimal():
        return int(word)
    return _WORDS.get(word)


def _year_pair(short: str, long: str) -> bool:
    return (
        len(short) == 2
        and short.isdecimal()
        and len(long) == 4
        and long.isdecimal()
        and long[:2] in {"19", "20"}
        and long[2:] == short
    )


def numerals_equivalent(left: str, right: str) -> bool:
    """Both words are numerals and name the same number (or the same year)."""
    left_value, right_value = numeral_value(left), numeral_value(right)
    if left_value is None or right_value is None:
        return False
    if _year_pair(left, right) or _year_pair(right, left):
        return True
    if len(left) == 4 and left.isdecimal() and len(right) == 4 and right.isdecimal():
        return left == right
    return left_value == right_value


@lru_cache(maxsize=65_536)
def numerals(text: str) -> tuple[str, ...]:
    """The numeral words of a normalized text, in order."""
    return tuple(word for word in text.split() if numeral_value(word) is not None)


def same_numerals(left: str, right: str) -> bool:
    """Every numeral of each text has an equivalent in the other (none on both sides: True)."""
    left_numerals, right_numerals = numerals(left), numerals(right)
    return all(
        any(numerals_equivalent(word, other) for other in right_numerals) for word in left_numerals
    ) and all(
        any(numerals_equivalent(word, other) for other in left_numerals) for word in right_numerals
    )


def same_name(left: str, right: str) -> bool:
    """Two normalized names that differ at most in the form of equivalent numerals."""
    if left == right:
        return True
    left_words, right_words = left.split(), right.split()
    return len(left_words) == len(right_words) and all(
        a == b or numerals_equivalent(a, b) for a, b in zip(left_words, right_words, strict=True)
    )


def has_name(names: Iterable[str], name: str) -> bool:
    """``name`` is one of ``names`` (normalized), up to the form of its numerals."""
    return any(same_name(name, other) for other in names)
