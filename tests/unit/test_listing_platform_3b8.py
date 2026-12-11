"""3B-8: the listing's own platform for the titles of a lot (synthetic listings).

When the detected games give no single platform (none detected, or mixed), the title
candidates take the platform the LISTING mentions, only when it mentions exactly one
("compatible con ..." does not count). Two or more, or none: no platform (3C).
"""

from decimal import Decimal
from pathlib import Path

import pytest

from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, DetectionMethod, Platform
from domain.entities.title_candidates import extract_title_candidates
from domain.interfaces.game_detector import IGameDetector, ListingText
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from tests.unit.test_lot_title_resolution_orchestrator import Built, FakeTitleResolver, listing

P = Platform
ITEMS = "- Zyxqv Saga\n- Qwerty Racing"


@pytest.fixture
def detector(tmp_path: Path) -> FuzzyGameDetector:
    return FuzzyGameDetector(SqliteGameRegistry(tmp_path / "registry.sqlite3"))


@pytest.mark.parametrize(
    "title,description,expected",
    [
        ("Lote 5 juegos PS4", ITEMS, (P.PS4,)),
        ("Lote juegos PS4 y PS5", ITEMS, (P.PS4, P.PS5)),
        ("Lote juegos PS4", f"{ITEMS}\nTodos compatible con PS5", (P.PS4,)),
        ("Lote 5 juegos", f"Juegos de Nintendo Switch:\n{ITEMS}", (P.SWITCH,)),
        ("Lote 5 juegos", ITEMS, ()),
        ("Lote juegos PS4", f"{ITEMS}\nTambién para PlayStation 4", (P.PS4,)),
        ("Lote juegos Switch 2", ITEMS, (P.SWITCH_2,)),
    ],
)
def test_the_detector_lists_the_platforms_the_listing_mentions(
    detector: FuzzyGameDetector, title: str, description: str, expected: tuple[Platform, ...]
) -> None:
    assert detector.listing_platforms(ListingText(title, description)) == expected


def test_a_detector_without_the_method_mentions_no_platform() -> None:
    class Minimal(IGameDetector):
        def detect_games(self, listing_text: ListingText) -> list[DetectedGame]:
            return []

    assert Minimal().listing_platforms(ListingText("Lote PS4", "")) == ()


def _candidate_listing() -> CandidateListing:
    return CandidateListing("t", "Lote de juegos", ITEMS, Decimal("40"), "EUR", "")


def _game(platform: Platform) -> DetectedGame:
    return DetectedGame("Grand Theft Auto V", "gta v", platform, 1.0, DetectionMethod.EXACT_MATCH)


@pytest.mark.parametrize(
    "games,listing_platforms,expected",
    [
        ((), (P.PS4,), P.PS4),  # no game detected: the listing's one platform
        ((), (P.PS4, P.PS5), None),  # two platforms: still no platform (3C)
        ((), (), None),
        ((_game(P.PS4), _game(P.SWITCH)), (P.SWITCH,), P.SWITCH),  # mixed games
        ((_game(P.PS3),), (P.PS4,), P.PS3),  # the games' single platform wins
    ],
)
def test_the_listing_platform_is_the_fallback_of_the_detected_games(
    games: tuple[DetectedGame, ...],
    listing_platforms: tuple[Platform, ...],
    expected: Platform | None,
) -> None:
    candidates = extract_title_candidates(
        _candidate_listing(), games, listing_platforms=listing_platforms
    )
    assert [c.platform for c in candidates] == [expected, expected]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "platforms,expected", [((P.PS4,), P.PS4), ((P.PS4, P.PS5), None), ((), None)]
)
async def test_a_lot_without_detected_games_resolves_its_titles_on_the_first_pass(
    platforms: tuple[Platform, ...], expected: Platform | None
) -> None:
    resolver = FakeTitleResolver()
    built = Built((listing("lot-0", "Lote 5 juegos PS4", ITEMS),), [[]], resolver)
    built.detector.listing_platforms.return_value = platforms
    await built.run()
    ((listing_id, candidates),) = resolver.calls
    assert listing_id == "lot-0"
    assert [c.title for c in candidates] == ["zyxqv saga", "qwerty racing"]
    assert {c.platform for c in candidates} == {expected}
