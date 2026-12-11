"""3B-9: an approximate match is valid only when the numerals agree."""

import pytest

from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.interfaces.game_detector import DetectionMethod, ListingText, Platform
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from tests.unit.test_fuzzy_game_detector import _InMemoryGameCatalog

pytestmark = pytest.mark.unit


def detect(names: tuple[str, ...], text: str, platform: Platform = Platform.PS4) -> list:
    catalog = _InMemoryGameCatalog(tuple(GameCatalogEntry(name, platform, ()) for name in names))
    return FuzzyGameDetector(catalog).detect_games(ListingText(text, ""))


@pytest.mark.parametrize(
    ("catalog", "text"),
    [
        ("Formula One 2003", "Formula One 06 PS2"),
        ("Grand Theft Auto V", "Grand Thef Auto 4 PS2"),
        ("FIFA 19", "FIFA 18 PS2"),
        ("Resident Evil 3", "Resident Evil 2 PS2"),
        ("Synthetic Quest 2", "Synthetic Quest PS2"),
        ("Synthetic Quest", "Synthetc Quest 2 PS2"),
    ],
)
def test_a_fuzzy_match_with_other_numerals_is_dropped(catalog: str, text: str) -> None:
    assert detect((catalog,), text, Platform.PS2) == []


def test_the_dropped_match_is_not_replaced_by_another_game() -> None:
    games = detect(("Formula One 2003", "Formula Racer"), "Formula One 06 PS2", Platform.PS2)
    assert games == []


def test_equivalent_numerals_keep_the_fuzzy_match() -> None:
    (game,) = detect(("Call of Duty: Black Ops 3",), "Call of Dut Black Ops III PS4")
    assert game.canonical_name == "Call of Duty: Black Ops 3"
    assert game.detection_method is DetectionMethod.FUZZY_MATCH


def test_a_year_in_two_digits_keeps_the_fuzzy_match() -> None:
    (game,) = detect(("Formula One 2006",), "Formla One 06 PS2", Platform.PS2)
    assert game.canonical_name == "Formula One 2006"


def test_exact_matches_do_not_change() -> None:
    (game,) = detect(("FIFA 19",), "FIFA 19 PS4")
    assert game.detection_method is DetectionMethod.EXACT_MATCH


R1_053_TITLE = "Lote 5 Juegos PlayStation 2 (PS2)"
R1_053_DESCRIPTION = (
    "Colección de cinco títulos para la consola PlayStation 2.\n\n"
    "- Transformers The Game\n- WRC II Extreme\n- Stuntman\n- MotoGP 3\n- Formula One 06"
)


def test_r1_053_no_longer_detects_formula_one_2003() -> None:
    names = ("Transformers: The Game", "WRC II Extreme", "Stuntman", "MotoGP 3", "Formula One 2003")
    catalog = _InMemoryGameCatalog(tuple(GameCatalogEntry(n, Platform.PS2, ()) for n in names))
    games = FuzzyGameDetector(catalog).detect_games(ListingText(R1_053_TITLE, R1_053_DESCRIPTION))
    assert sorted(game.canonical_name for game in games) == [
        "MotoGP 3",
        "Stuntman",
        "Transformers: The Game",
        "WRC II Extreme",
    ]
