"""3B-8: aliases that point at the series instead of the game (synthetic rows).

a) drops_numeral: an alias never drops a numeral of the name ("V", "5", "2"...).
b) series_prefix: an alias that drops the subtitle, or is the acronym of a run that
   leaves it out, is kept only when no OTHER game of the answer or the registry has a
   name or alias that starts with it.
"""

import pytest

from application.interfaces.game_metadata import GameMetadata
from domain.entities.detected_game import Platform
from infrastructure.catalogs.alias_filter import screen_learned_aliases


def game(
    external_id: str,
    name: str,
    aliases: tuple[tuple[str, str], ...] = (),
    parent: str = "",
) -> GameMetadata:
    return GameMetadata(
        "igdb",
        external_id,
        name,
        (Platform.PS4,),
        tuple(alias for alias, _ in aliases),
        "main game",
        parent_external_id=parent,
        alias_kinds=tuple(kind for _, kind in aliases),
    )


PHANTOM = game(
    "91001",
    "Metal Gear Solid V: The Phantom Pain",
    (
        ("MGSV", "Acronym"),
        ("Metal Gear Solid V", "Abbreviation"),
        ("The Phantom Pain", "Alternative title"),
        ("MGSV: TPP", "Acronym"),
        ("Metal Gear Solid 5", "Alternative spelling"),
    ),
)
GROUND_ZEROES = game("91002", "Metal Gear Solid V: Ground Zeroes")


def test_series_names_are_discarded_when_another_game_of_the_answer_starts_with_them() -> None:
    kept, discarded = screen_learned_aliases(PHANTOM, (PHANTOM, GROUND_ZEROES), ())
    assert kept == ("MGSV: TPP",)
    assert discarded == (
        ("MGSV", "series_prefix"),
        ("Metal Gear Solid V", "series_prefix"),
        ("The Phantom Pain", "drops_numeral"),  # the rule says never, even the subtitle alone
        ("Metal Gear Solid 5", "series_prefix"),
    )


def test_another_game_of_the_registry_also_counts() -> None:
    _, discarded = screen_learned_aliases(
        PHANTOM, (PHANTOM,), (), registry_names=frozenset({"metal gear solid v ground zeroes"})
    )
    assert ("Metal Gear Solid V", "series_prefix") in discarded
    assert ("MGSV", "series_prefix") in discarded


def test_without_another_game_of_the_series_the_short_name_is_kept() -> None:
    kept, discarded = screen_learned_aliases(PHANTOM, (PHANTOM,), ())
    assert kept == ("MGSV", "Metal Gear Solid V", "MGSV: TPP", "Metal Gear Solid 5")
    assert discarded == (("The Phantom Pain", "drops_numeral"),)


def test_the_game_s_own_editions_do_not_make_it_a_series() -> None:
    edition = game("91003", "Metal Gear Solid V: The Phantom Pain - Definitive", parent="91001")
    kept, _ = screen_learned_aliases(PHANTOM, (PHANTOM, edition), ())
    assert "Metal Gear Solid V" in kept


SNIPPERCLIPS = game(
    "91010",
    "Snipperclips: Cut It Out, Together!",
    (("Snipperclips", "Abbreviation"), ("Snipperclips: ¡A recortar en compañía!", "Spanish title")),
)


def test_a_short_name_without_namesakes_is_kept() -> None:
    kept, discarded = screen_learned_aliases(SNIPPERCLIPS, (SNIPPERCLIPS,), ())
    assert kept == SNIPPERCLIPS.aliases and discarded == ()


def test_a_short_name_shared_by_another_game_is_a_series_prefix() -> None:
    plus = game("91011", "Snipperclips Plus: Cut It Out, Together!")
    kept, discarded = screen_learned_aliases(SNIPPERCLIPS, (SNIPPERCLIPS, plus), ())
    assert discarded == (("Snipperclips", "series_prefix"),)
    # A translated full title is compared as written: Plus does not start with it.
    assert kept == ("Snipperclips: ¡A recortar en compañía!",)


@pytest.mark.parametrize(
    "name,alias,kind",
    [
        ("Metal Gear Solid V", "Metal Gear Solid", "Abbreviation"),
        ("Metal Gear Solid V", "MGS", "Acronym"),
        ("The Sims 4", "Los Sims", "Spanish title"),  # never, not even a translation
        ("Zyxqv Odyssey 2: Beyond", "Zyxqv Odyssey: Beyond", "Alternative title"),
    ],
)
def test_an_alias_never_drops_a_numeral_of_the_name(name: str, alias: str, kind: str) -> None:
    selected = game("91020", name, ((alias, kind),))
    assert screen_learned_aliases(selected, (selected,), ()) == ((), ((alias, "drops_numeral"),))


@pytest.mark.parametrize(
    "name,alias,kind",
    [
        ("EA Sports UFC 3", "UFC 3", "Abbreviation"),
        ("Sid Meier's Civilization VI", "Civilization VI", "Alternative spelling"),
        ("Metal Gear Solid V", "MGS5", "Alternative spelling"),
        ("Metal Gear Solid V", "MGSV", "Acronym"),
        ("Grand Theft Auto V", "Grand Theft Auto Five", "Alternative spelling"),
        ("Back 4 Blood", "Back4Blood", "Alternative spelling"),
        ("Puyo Puyo Tetris 2", "PPT2", "Acronym"),
    ],
)
def test_aliases_that_keep_the_numeral_and_the_subtitle_are_kept(
    name: str, alias: str, kind: str
) -> None:
    namesake = game("91031", "Civilization VII")  # starts with "civilization vi" + "i"
    selected = game("91030", name, ((alias, kind),))
    assert screen_learned_aliases(selected, (selected, namesake), ()) == ((alias,), ())
