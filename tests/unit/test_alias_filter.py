"""3B-2 rule 6: IGDB aliases are filtered before they are stored, each discard with a reason."""

from pathlib import Path

import pytest

from domain.entities import sale_text_lexicon as lexicon
from infrastructure.catalogs.alias_filter import filter_aliases

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("alias", "reason"),
    [
        ("SQ", "short"),
        ("G.T", "short"),
        ("2017", "numeric"),
        ("1 2 3 4", "numeric"),
        ("PlayStation 4", "platform"),
        ("Nintendo Switch 2", "platform"),
        ("Xbox One", "platform"),
        ("PS Vita", "platform"),
        ("Deluxe", "generic"),
        ("Game of the Year Edition", "generic"),
        ("REMASTERED", "generic"),
        ("Other Game", "collision"),
    ],
)
def test_each_discard_reason(alias: str, reason: str) -> None:
    kept, discarded = filter_aliases("Sea Quest", (alias,), occupied={"other game"})
    assert kept == ()
    assert discarded == ((alias, reason),)


def test_good_aliases_are_kept_once_in_order() -> None:
    kept, discarded = filter_aliases(
        "Sea Quest", ("Sea Quest Saga", "SQ Saga", "sea quest saga", "Sea Quest"), occupied=set()
    )
    assert kept == ("Sea Quest Saga", "SQ Saga")
    assert discarded == ()


def test_a_title_that_only_contains_a_generic_word_is_kept() -> None:
    kept, _ = filter_aliases("Sea Quest", ("Sea Quest Deluxe", "Deluxe Racing"), occupied=set())
    assert kept == ("Sea Quest Deluxe", "Deluxe Racing")


def test_generic_alias_words_are_documented() -> None:
    readme = (Path(__file__).parents[2] / "docs" / "lexicon" / "README.md").read_text(
        encoding="utf-8"
    )
    section = readme.split("## Alias de IGDB (3B-2)", 1)[1].split("\n## ", 1)[0]
    for word in lexicon.GENERIC_ALIAS_WORDS:
        assert f"`{word}`" in section, word
    for word in ("collection", "edition", "remastered", "deluxe", "goty", "complete", "definitive"):
        assert word in lexicon.GENERIC_ALIAS_WORDS
