"""3B-10 d): an approximate match accepted by an equivalent numeral ("Black Ops III"
for "Black Ops 3") is never a comparable and never resolves a listing by itself."""

from decimal import Decimal

import pytest

from domain.entities.candidate_listing import CandidateListing
from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.entities.game_record import ReleaseIdentity
from domain.interfaces.comparable_filter import ComparableFilterInput
from domain.interfaces.game_detector import DetectionMethod, ListingText, Platform
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from infrastructure.filters.rule_based_comparable_filter import RuleBasedComparableFilter
from infrastructure.matching.candidate_identity import needs_identity_resolution
from tests.unit.test_fuzzy_game_detector import _InMemoryGameCatalog

pytestmark = pytest.mark.unit

NAMES = ("Call of Duty: Black Ops 3", "FIFA 19", "Crash Bandicoot N. Sane Trilogy")
DETECTOR = FuzzyGameDetector(
    _InMemoryGameCatalog(
        tuple(
            GameCatalogEntry(
                name, Platform.PS4, (), ReleaseIdentity(f"g{i}", f"g{i}-ps4", Platform.PS4)
            )
            for i, name in enumerate(NAMES)
        )
    )
)


def classify(title: str, description: str = ""):  # type: ignore[no-untyped-def]
    listing = CandidateListing("x", title, description, Decimal("30"), "EUR", "")
    games = tuple(DETECTOR.detect_games(ListingText(title, description)))
    return listing, games, RuleBasedCandidateEligibilityPolicy().classify(listing, games)


def test_the_match_is_approximate() -> None:
    _, games, _ = classify("Call of Dut Black Ops III PS4")
    assert [(g.canonical_name, g.detection_method) for g in games] == [
        ("Call of Duty: Black Ops 3", DetectionMethod.FUZZY_MATCH)
    ]


def test_a_single_approximate_match_needs_identity_resolution() -> None:
    listing, games, classification = classify("Call of Dut Black Ops III PS4", "Buen estado")
    assert needs_identity_resolution(listing, games, {})
    assert classification.included_games == ()


@pytest.mark.parametrize(
    ("title", "description"),
    [
        (
            "Lote 3 juegos PS4",
            "- FIFA 19\n- Crash Bandicoot N. Sane Trilogy\n- Call of Dut Black Ops III",
        ),
        ("Lote 2 juegos PS4: FIFA 19 y Call of Dut Black Ops III", ""),
        ("Lote FIFA 19 + Call of Dut Black Ops III PS4", ""),
    ],
)
def test_a_lot_with_an_approximate_match_is_not_resolved(title: str, description: str) -> None:
    _, _, classification = classify(title, description)
    assert classification.disposition.value == "ambiguous"
    assert all(
        game.detection_method is not DetectionMethod.FUZZY_MATCH
        for game in classification.included_games
    )


def comparable(title: str) -> bool:
    (target,) = DETECTOR.detect_games(ListingText("Call of Duty: Black Ops 3 PS4", ""))
    listing = ComparableFilterInput(title, "Juego fisico completo", Decimal("20"))
    return RuleBasedComparableFilter(DETECTOR).is_valid_comparable(target, listing)


def test_the_exact_name_is_a_comparable() -> None:
    assert comparable("Call of Duty: Black Ops 3 PS4")


def test_an_approximate_match_by_an_equivalent_numeral_is_not_a_comparable() -> None:
    assert not comparable("Call of Dut Black Ops III PS4")
