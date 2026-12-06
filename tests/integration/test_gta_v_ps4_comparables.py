"""GTA V PS4 real comparables: ground truth separated from behaviour (3A-2).

Each listing of tests/fixtures/real_listings/r3_0_gta_v_ps4_comparables.json
carries a ground-truth label ("comparable_valido": true / false / "dudoso" and
"motivo"), with the same written rules as r3p2 (fixture README). The filter is
checked against the truth, not against its own past verdicts:
- hard rule: every accepted listing is labelled valid;
- the recall is a regression value, the one saved by the recall benchmark
  (tools/benchmarks/comparable_recall_benchmark.py, game "gta").
Offline: detector, policy and filter only.
"""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, Platform
from domain.entities.game_record import GameRecord, IdentityStatus, ReleaseIdentity
from domain.interfaces.comparable_filter import ComparableFilterInput
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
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
METRICS = FIXTURE.with_name("r3p2_comparable_recall_metrics.json")
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))
CATALOG = PackagedGameCatalog()
DETECTOR = FuzzyGameDetector(CATALOG)
VALID = [item["id"] for item in DATA["listings"] if item["comparable_valido"] is True]


def _target() -> DetectedGame:
    games = DETECTOR.detect_games(ListingText("Grand Theft Auto V PS4", ""))
    return next(game for game in games if game.canonical_name == "Grand Theft Auto V")


def _accepted() -> set[str]:
    target = _target()
    comparable_filter = RuleBasedComparableFilter(DETECTOR, CATALOG)
    return {
        item["id"]
        for item in DATA["listings"]
        if comparable_filter.is_valid_comparable(
            target,
            ComparableFilterInput(
                item["title"], item["description"], Decimal(item["price"]), None, item["currency"]
            ),
        )
    }


def test_fixture_is_anonymized_and_labelled() -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    listings = DATA["listings"]
    assert [item["id"] for item in listings] == [f"g{index:03d}" for index in range(1, 41)]
    for item in listings:
        assert set(item) == {
            "id",
            "title",
            "description",
            "price",
            "currency",
            "comparable_valido",
            "motivo",
        }
        assert item["comparable_valido"] in (True, False, "dudoso")
        assert (item["comparable_valido"] is True) is (item["motivo"] == "valido")
    assert not re.search(r"https?://|www\.|wallapop\.com", text, re.IGNORECASE)
    assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    assert len(VALID) == 19


def test_every_accepted_listing_is_valid() -> None:
    labels = {item["id"]: item["comparable_valido"] for item in DATA["listings"]}
    accepted = _accepted()
    assert accepted
    assert [(i, labels[i]) for i in sorted(accepted) if labels[i] is not True] == []


def test_recall_is_the_saved_regression_value() -> None:
    saved = json.loads(METRICS.read_text(encoding="utf-8"))["games"]["gta"]
    accepted = _accepted()
    assert sorted(set(VALID) - accepted) == saved["missed_valid"]
    assert len(accepted & set(VALID)) == saved["accepted_valid"]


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
