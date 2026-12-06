"""3P-1: the 40 real "Grand Theft Auto V PS4" comparables keep their approved verdicts.

Each listing of tests/fixtures/real_listings/r3_0_gta_v_ps4_comparables.json says
whether it must be ACCEPTED as a comparable or REJECTED, and by which rule
(see the README of that folder). Offline: detector, policy and filter only.
"""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from domain.entities.candidate_classification import CandidateDisposition
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, Platform
from domain.entities.game_identity import GameIdentity
from domain.entities.game_record import GameRecord, IdentityStatus, ReleaseIdentity
from domain.interfaces.comparable_filter import ComparableFilterInput
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from infrastructure.filters.rule_based_comparable_filter import RuleBasedComparableFilter
from infrastructure.matching.candidate_identity import needs_identity_resolution

pytestmark = pytest.mark.integration

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "real_listings"
    / "r3_0_gta_v_ps4_comparables.json"
)
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))
CATALOG = PackagedGameCatalog()
DETECTOR = FuzzyGameDetector(CATALOG)
RULES = {"identity_residue", "not_eligible_individual", "other_product", "target_not_detected"}


def _target() -> DetectedGame:
    games = DETECTOR.detect_games(ListingText("Grand Theft Auto V PS4", ""))
    return next(game for game in games if game.canonical_name == "Grand Theft Auto V")


def test_fixture_is_anonymized_and_complete() -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    listings = DATA["listings"]
    assert [item["id"] for item in listings] == [f"g{index:03d}" for index in range(1, 41)]
    for item in listings:
        assert set(item) - {"rule"} == {
            "id",
            "title",
            "description",
            "price",
            "currency",
            "expected",
        }
        assert item["expected"] in {"ACCEPTED", "REJECTED"}
        assert ("rule" in item) is (item["expected"] == "REJECTED")
        assert item.get("rule", "identity_residue") in RULES
    assert not re.search(r"https?://|www\.|wallapop\.com", text, re.IGNORECASE)
    assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    assert sum(item["expected"] == "ACCEPTED" for item in listings) == 15


@pytest.mark.parametrize("item", DATA["listings"], ids=[item["id"] for item in DATA["listings"]])
def test_each_real_comparable_keeps_its_verdict(item: dict[str, str]) -> None:
    target = _target()
    price = Decimal(item["price"])
    accepted = RuleBasedComparableFilter(DETECTOR, CATALOG).is_valid_comparable(
        target,
        ComparableFilterInput(item["title"], item["description"], price, None, item["currency"]),
    )
    assert accepted is (item["expected"] == "ACCEPTED")

    games = tuple(DETECTOR.detect_games(ListingText(item["title"], item["description"])))
    listing = CandidateListing(
        "comparable", item["title"], item["description"], price, item["currency"], ""
    )
    rule = item.get("rule")
    if rule == "target_not_detected":
        assert GameIdentity.from_game(target) not in {
            GameIdentity.from_game(game) for game in games
        }
        return
    classification = RuleBasedCandidateEligibilityPolicy().classify(listing, games)
    eligible = classification.disposition is CandidateDisposition.ELIGIBLE_INDIVIDUAL
    assert eligible is (rule != "not_eligible_individual")
    if eligible:
        residue = needs_identity_resolution(listing, classification.included_games, CATALOG)
        assert residue is (rule == "identity_residue")


def test_aliases_learned_by_the_registry_count_as_names(tmp_path: Path) -> None:
    # A game that only the SQLite registry knows (as IGDB-learned games will be).
    registry = SqliteGameRegistry(tmp_path / "registry.sqlite3")
    registry.save_game(GameRecord("zyx-game", "Zyxqv Saga Origins", (), IdentityStatus.CONFIRMED))
    registry.save_release(ReleaseIdentity("zyx-game", "zyx-release", Platform.PS4), ("zso",))
    title = "Zyxqv Saga Origins (ZSO) PS4"
    games = tuple(
        FuzzyGameDetector(registry).detect_games(ListingText(title, "Juego fisico completo"))
    )
    assert [game.canonical_name for game in games] == ["Zyxqv Saga Origins"]
    listing = CandidateListing("listing", title, "Juego fisico completo", Decimal("20"), "EUR", "")
    assert needs_identity_resolution(listing, games, registry) is False
    assert needs_identity_resolution(listing, games, CATALOG) is True
