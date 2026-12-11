"""3B-7: an alias may not bring distinctive words that the game's name lacks.

The kind IGDB gives an alias is not reliable (3B-6 stored "Call of Duty: Warzone" as an
alternative title of Modern Warfare), so the TEXT decides. Synthetic cases only.
"""

import pytest

from application.interfaces.game_metadata import GameMetadata
from domain.entities.detected_game import Platform
from infrastructure.catalogs.alias_filter import (
    introduces_new_words,
    screen_learned_aliases,
    screen_new_words,
)


@pytest.mark.parametrize(
    "alias,canonical",
    [
        ("GTA V", "Grand Theft Auto V"),  # d) acronym of a run of words
        ("GTA", "Grand Theft Auto V"),
        ("UFC 3", "EA Sports UFC 3"),  # a) a subset of the name
        ("Civilization VI", "Sid Meier's Civilization VI"),
        ("Snipperclips", "Snipperclips: Cut It Out, Together!"),
        ("Grand Theft Auto Five", "Grand Theft Auto V"),  # c) numeral word = roman
        ("TLOU", "The Last of Us"),  # d) acronym with empty words
        ("AC Unity", "Assassin's Creed Unity"),  # d) the possessive s is skipped
        ("Mafia 3", "Mafia III"),  # c) digit = roman
        ("Black Ops IIII", "Black Ops 4"),  # c) additive roman
        ("MGS5", "Metal Gear Solid V"),  # d) + c) acronym followed by a numeral
        ("MGSV: TPP", "Metal Gear Solid V: The Phantom Pain"),
        ("WatchDogs", "Watch Dogs"),  # e) spaces removed
        ("Watch-Dogs: Legion", "Watch Dogs Legion"),  # e) hyphen and colon
        ("Asterix and Obelix", "Astérix & Obélix"),  # b) and e) accents and &
        ("The Phantom Pain", "Metal Gear Solid V: The Phantom Pain"),
        ("Back4Blood", "Back 4 Blood"),
        ("Snipper Clips", "Snipperclips"),  # e) a name word split in two
    ],
)
def test_aliases_made_of_the_name_words_bring_nothing_new(alias: str, canonical: str) -> None:
    assert not introduces_new_words(alias, (canonical,))


@pytest.mark.parametrize(
    "alias,canonical",
    [
        ("Call of Duty: Warzone", "Call of Duty: Modern Warfare"),
        ("Project Z", "Dragon Ball Z: Kakarot"),
        ("Assassin's Creed Victory", "Assassin's Creed Syndicate"),
        ("Roman Rumble in Las Vegum: Asterix & Obelix XXL 2", "Astérix & Obélix XXL 2"),
        ("Call of Duty 2019", "Call of Duty: Modern Warfare"),
        ("Mafia 4", "Mafia III"),  # a different number is another game
        ("Civ 6", "Sid Meier's Civilization VI"),  # a truncated word is not an acronym
        ("The V", "Grand Theft Auto V"),  # empty words and numerals alone say nothing
    ],
)
def test_aliases_with_new_or_without_distinctive_words_are_refused(
    alias: str, canonical: str
) -> None:
    assert introduces_new_words(alias, (canonical,))


def test_a_one_letter_initial_is_not_an_acronym_of_one_word() -> None:
    assert introduces_new_words("K Fall", ("Killzone Shadow Fall",))
    assert not introduces_new_words("Killzone SF", ("Killzone Shadow Fall",))


def test_any_of_the_names_gives_words() -> None:
    names = ("Far Cry Primal", "Far Cry: Primal Edition")
    assert not introduces_new_words("FarCry Primal Edition", names)


def test_the_screen_discards_new_words_with_its_reason() -> None:
    kept, discarded = screen_new_words(
        ("CoD MW", "Call of Duty: Warzone", "Project Z"),
        ("Acronym", "Alternative title", "Alternative spelling"),
        ("Call of Duty: Modern Warfare", "Dragon Ball Z: Kakarot"),
    )
    assert kept == ("CoD MW",)
    assert discarded == (("Call of Duty: Warzone", "new_words"), ("Project Z", "new_words"))


@pytest.mark.parametrize(
    "kind",
    ["Spanish title", "English title", "spanish title - translated", "English Title - localized"],
)
def test_translated_titles_may_bring_new_words(kind: str) -> None:
    kept, discarded = screen_new_words(("Odisea Zyxqv: Mas Alla",), (kind,), ("Zyxqv Odyssey",))
    assert kept == ("Odisea Zyxqv: Mas Alla",) and discarded == ()


def test_an_alternative_title_that_only_changes_the_spelling_is_kept() -> None:
    kept, _ = screen_new_words(("Zyxqv-Odyssey 2",), ("Alternative title",), ("Zyxqv Odyssey II",))
    assert kept == ("Zyxqv-Odyssey 2",)


def test_an_alternative_spelling_with_a_new_word_is_discarded() -> None:
    _, discarded = screen_new_words(
        ("Project Z",), ("Alternative spelling",), ("Dragon Ball Z: Kakarot",)
    )
    assert discarded == (("Project Z", "new_words"),)


def test_learned_aliases_go_through_every_provider_screen_in_order() -> None:
    selected = GameMetadata(
        "igdb",
        "90001",
        "Zyxqv Odyssey II",
        (Platform.PS4,),
        ("ZO2", "Zyxqv Odyssey: Beyond", "Odisea Zyxqv 2", "zo2.exe", "Ocean Saga", "Zyxqv Dos"),
        "main game",
        alias_kinds=(
            "Acronym",
            "Alternative title",
            "Spanish title",
            "Alternative spelling",
            "Alternative title",
            "Working title",
        ),
    )
    other = GameMetadata("igdb", "90002", "Ocean Saga", (Platform.PS4,), (), "main game")
    kept, discarded = screen_learned_aliases(selected, (selected, other), ("Zyxqv Odyssey 2",))
    assert kept == ("ZO2", "Odisea Zyxqv 2")
    assert discarded == (
        ("zo2.exe", "file_name"),
        ("Ocean Saga", "other_game"),
        ("Zyxqv Dos", "name_kind"),
        ("Zyxqv Odyssey: Beyond", "new_words"),
    )
