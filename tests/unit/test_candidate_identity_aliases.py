"""3P-1: every name of the SAME identity counts as the name, never as leftover text.

needs_identity_resolution gets the names through the IGameNameSource port (the
game registry in use), never by reading the packaged catalog file itself.
"""

from decimal import Decimal

import pytest

from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, DetectionMethod, Platform
from domain.interfaces.comparable_filter import ComparableFilterInput
from domain.interfaces.game_detector import ListingText
from domain.interfaces.game_names import IGameNameSource
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from infrastructure.filters.rule_based_comparable_filter import RuleBasedComparableFilter
from infrastructure.matching.candidate_identity import needs_identity_resolution

pytestmark = pytest.mark.unit

DESCRIPTION = "Juego fisico completo"
CATALOG = PackagedGameCatalog()
DETECTOR = FuzzyGameDetector(CATALOG)


def _listing(title: str, description: str = DESCRIPTION) -> CandidateListing:
    return CandidateListing("listing", title, description, Decimal("20"), "EUR", "")


def _detected(title: str, description: str = DESCRIPTION) -> tuple[DetectedGame, ...]:
    return tuple(DETECTOR.detect_games(ListingText(title, description)))


def _target(name: str, platform: Platform) -> DetectedGame:
    entry = next(
        entry
        for entry in CATALOG.list_games()
        if entry.canonical_name == name and entry.platform is platform
    )
    return DetectedGame(
        canonical_name=entry.canonical_name,
        matched_text=entry.canonical_name.casefold(),
        platform=entry.platform,
        confidence=1.0,
        detection_method=DetectionMethod.EXACT_MATCH,
        release_identity=entry.release_identity,
    )


def _as(name: str, platform: Platform, matched_text: str) -> DetectedGame:
    """A literal detection of one catalog game through one of its own names."""
    target = _target(name, platform)
    return DetectedGame(
        canonical_name=target.canonical_name,
        matched_text=matched_text,
        platform=target.platform,
        confidence=1.0,
        detection_method=DetectionMethod.EXACT_MATCH,
        release_identity=target.release_identity,
    )


def _comparable(target: DetectedGame, title: str) -> bool:
    return RuleBasedComparableFilter(DETECTOR, CATALOG).is_valid_comparable(
        target, ComparableFilterInput(title, DESCRIPTION, Decimal("20"))
    )


def test_the_registry_in_use_is_the_name_source() -> None:
    assert isinstance(CATALOG, IGameNameSource)


@pytest.mark.parametrize(
    "title",
    [
        "Grand Theft Auto V (GTA V) PS4",
        "Grand Theft Auto V (GTA 5) PS4",
        "GTA 5 (Grand Theft Auto V) PS4",
        "GTA V - Grand Theft Auto V PS4",
        "Grand Theft Auto V Grand Theft Auto V PS4",
    ],
)
def test_aliases_of_the_same_game_are_not_leftover_text(title: str) -> None:
    games = _detected(title)
    assert [game.canonical_name for game in games] == ["Grand Theft Auto V"]
    assert needs_identity_resolution(_listing(title), games, CATALOG) is False
    assert _comparable(_target("Grand Theft Auto V", Platform.PS4), title) is True


@pytest.mark.parametrize(
    "title",
    [
        "GTA V (GTA IV) PS4",
        "GTA V Online PS4",
        "Carátula GTA V PS4",
    ],
)
def test_other_text_next_to_gta_v_is_still_leftover(title: str) -> None:
    games = _detected(title)
    assert [game.canonical_name for game in games] == ["Grand Theft Auto V"]
    assert needs_identity_resolution(_listing(title), games, CATALOG) is True
    assert _comparable(_target("Grand Theft Auto V", Platform.PS4), title) is False


@pytest.mark.parametrize("title", ["Elden Ring 2 PS5", "Elden Ring Nightreign PS5"])
def test_a_longer_unknown_title_still_needs_its_own_identity(title: str) -> None:
    games = _detected(title)
    assert [game.canonical_name for game in games] == ["Elden Ring"]
    assert needs_identity_resolution(_listing(title), games, CATALOG) is True
    assert _comparable(_target("Elden Ring", Platform.PS5), title) is False


def test_an_unknown_sequel_number_is_not_the_known_game() -> None:
    title = "Red Dead Redemption 3 PS4"
    assert _comparable(_target("Red Dead Redemption 2", Platform.PS4), title) is False
    prefix = _as("Red Dead Redemption 2", Platform.PS4, "red dead redemption")
    assert needs_identity_resolution(_listing(title), (prefix,), CATALOG) is True


@pytest.mark.parametrize(
    "name,platform,matched,title",
    [
        # "tlou" is an alias of Remastered and a prefix of Part II's alias "tlou 2".
        ("The Last of Us Remastered", Platform.PS4, "tlou", "TLOU 2 PS4"),
        # "the last of us" (Remastered) is part of Part II's name: only Remastered's
        # names may be removed, so "part ii" stays as leftover.
        ("The Last of Us Remastered", Platform.PS4, "the last of us", "The Last of Us Part II PS4"),
        # "dark souls" is the whole name of Dark Souls and the start of "dark souls 2".
        ("Dark Souls", Platform.PS3, "dark souls", "Dark Souls 2 PS3"),
    ],
)
def test_a_short_alias_never_swallows_another_title(
    name: str, platform: Platform, matched: str, title: str
) -> None:
    game = _as(name, platform, matched)
    assert needs_identity_resolution(_listing(title), (game,), CATALOG) is True


def test_names_of_another_identity_are_never_removed() -> None:
    # "GTA IV" is a real name, but of a different game: it is leftover for GTA V.
    gta_v = _as("Grand Theft Auto V", Platform.PS4, "gta v")
    assert needs_identity_resolution(_listing("GTA V GTA IV PS4"), (gta_v,), CATALOG) is True


def test_names_come_from_the_injected_source_only() -> None:
    class NoAliases(IGameNameSource):
        def names_for(self, game: DetectedGame) -> tuple[str, ...]:
            return ()

    title = "Grand Theft Auto V (GTA V) PS4"
    games = _detected(title)
    assert needs_identity_resolution(_listing(title), games, NoAliases()) is True
    assert needs_identity_resolution(_listing(title), games, CATALOG) is False


def test_an_alias_alone_does_not_start_a_description_check() -> None:
    # Only the canonical name or the matched text make a description clause a
    # product assertion (unchanged by 3P-1); aliases only count as names.
    title = "Grand Theft Auto V PS4"
    description = "GTA 5 version PS4 con mapa"
    games = _detected(title, description)
    assert [game.canonical_name for game in games] == ["Grand Theft Auto V"]
    assert needs_identity_resolution(_listing(title, description), games, CATALOG) is False
