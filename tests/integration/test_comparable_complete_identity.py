"""C3.2: incomplete identities cannot contribute physical market prices."""

from dataclasses import replace
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from domain.entities.detected_game import DetectionMethod, Platform
from domain.entities.game_record import GameRecord, IdentityStatus, ReleaseIdentity
from domain.interfaces.comparable_filter import ComparableFilterInput
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from infrastructure.collectors.wallapop_price_collector import WallapopPriceCollector
from infrastructure.dataset_builders.default_price_dataset_builder import DefaultPriceDatasetBuilder
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from infrastructure.filters.rule_based_comparable_filter import RuleBasedComparableFilter
from infrastructure.statistics.default_price_statistics import DefaultPriceStatistics

pytestmark = pytest.mark.integration

INCOMPLETE = (
    ("Elden Ring Nightreign PS5", "Juego fisico completo"),
    ("Elden Ring PS5", "Elden Ring Nightreign PS5. Juego fisico completo"),
    ("Elden Ring: Zyxqv Odyssey IX PS5", "Juego fisico completo"),
    ("Elden Ring 2 PS5", "Juego fisico completo"),
    ("Elden Ring PS5", "El juego es Zyxqv Odyssey IX PS5. Juego fisico completo"),
)
PHYSICAL = (
    ("Elden Ring PS5", "Juego fisico completo"),
    ("Elden Ring PS5", "Busco Elden Ring Nightreign PS5"),
    ("Elden Ring PS5 20€", "Juego fisico completo"),
    ("Elden Ring PS5 edición estándar", "Juego fisico completo"),
    ("Elden Ring PS5", "El juego cuenta con caja y manual"),
    ("Elden Ring PS5", "No incluye cuenta PSN"),
    ("Elden Ring PS5", "Sin codigo de descarga"),
)


@pytest.fixture(scope="module")
def detector():
    return FuzzyGameDetector(PackagedGameCatalog())


@pytest.mark.parametrize("title,description", INCOMPLETE)
@pytest.mark.parametrize("snapshot", [False, True])
def test_incomplete_identity_is_rejected(detector, title, description, snapshot):
    target = detector.detect_games(ListingText("Elden Ring PS5", ""))[0]
    games = tuple(detector.detect_games(ListingText(title, description)))
    assert len(games) == 1
    assert games[0].release_identity == target.release_identity
    listing = ComparableFilterInput(
        title, description, Decimal("20"), detected_games=games if snapshot else None,
    )
    assert not RuleBasedComparableFilter(detector).is_valid_comparable(target, listing)


def test_exact_detection_label_does_not_confirm_a_partial_name(detector):
    title = "Elden Ring Nightreign PS5"
    target = detector.detect_games(ListingText("Elden Ring PS5", ""))[0]
    detected = detector.detect_games(ListingText(title, ""))[0]
    exact = replace(detected, detection_method=DetectionMethod.EXACT_MATCH, confidence=1.0)
    assert exact.canonical_name == "Elden Ring"
    assert not RuleBasedComparableFilter(detector).is_valid_comparable(
        target, ComparableFilterInput(title, price=Decimal("20"), detected_games=(exact,)),
    )


@pytest.mark.parametrize("title,description", PHYSICAL)
def test_complete_physical_identity_remains_valid(detector, title, description):
    target = detector.detect_games(ListingText("Elden Ring PS5", ""))[0]
    assert RuleBasedComparableFilter(detector).is_valid_comparable(
        target, ComparableFilterInput(title, description, Decimal("20")),
    )


@pytest.mark.parametrize("alias", ["GTA V", "GTA 5", "GTA5"])
def test_confirmed_alias_remains_valid(detector, alias):
    target = detector.detect_games(ListingText("Grand Theft Auto V PS4", ""))[0]
    assert RuleBasedComparableFilter(detector).is_valid_comparable(
        target, ComparableFilterInput(f"{alias} PS4", price=Decimal("20")),
    )


@pytest.mark.asyncio
async def test_collector_excludes_pending_identities_from_dataset_and_statistics(detector):
    target = detector.detect_games(ListingText("Elden Ring PS5", ""))[0]
    market = AsyncMock()
    market.search_listings.return_value = [
        {"id": f"valid-{index}", "title": title, "description": description, "price": "20", "currency": "EUR"}
        for index, (title, description) in enumerate(PHYSICAL)
    ] + [
        {"id": f"pending-{index}", "title": title, "description": description, "price": "1", "currency": "EUR"}
        for index, (title, description) in enumerate(INCOMPLETE)
    ]
    collector = WallapopPriceCollector(market, detector, RuleBasedComparableFilter(detector))
    comparables = await collector.collect_comparables(target, 40.4, -3.7)
    expected_ids = [f"valid-{index}" for index in range(len(PHYSICAL))]
    assert [item.listing_id for item in comparables] == expected_ids
    assert all(item.detected_game.release_identity == target.release_identity for item in comparables)
    assert all(item.source_query == "Elden Ring PS5" for item in comparables)
    dataset = DefaultPriceDatasetBuilder().build(comparables, "EUR")
    assert [item.listing_id for item in dataset.observations] == expected_ids
    stats = DefaultPriceStatistics().calculate(dataset)
    assert stats.count == len(PHYSICAL)
    assert stats.min_price == stats.max_price == stats.mean_price == stats.median_price == Decimal("20")
    market.search_listings.assert_awaited_once_with(
        keywords="Elden Ring PS5", latitude=40.4, longitude=-3.7, max_results=100,
    )


@pytest.mark.asyncio
async def test_confirmed_local_release_has_its_own_comparables(tmp_path):
    registry = SqliteGameRegistry(tmp_path / "registry.sqlite3")
    registry.import_seed(PackagedGameCatalog().list_games())
    name = "Elden Ring: Zyxqv Odyssey IX"
    assert all(entry.canonical_name != name for entry in registry.list_games())
    registry.save_game(GameRecord("new-game", name, status=IdentityStatus.CONFIRMED))
    identity = ReleaseIdentity("new-game", "new-release-ps5", Platform.PS5)
    registry.save_release(identity)
    detector = FuzzyGameDetector(registry)
    target = detector.detect_games(ListingText(f"{name} PS5", ""))[0]
    base = detector.detect_games(ListingText("Elden Ring PS5", ""))[0]
    assert target.release_identity == identity
    assert identity.game_id != base.release_identity.game_id
    assert identity.release_id != base.release_identity.release_id
    market = AsyncMock()
    market.search_listings.return_value = [
        {"id": "new", "title": f"{name} PS5", "description": f"{name} PS5. Juego fisico completo",
         "price": "40", "currency": "EUR"},
        {"id": "base", "title": "Elden Ring PS5", "description": "Juego fisico completo",
         "price": "10", "currency": "EUR"},
    ]
    comparable_filter = RuleBasedComparableFilter(detector)
    assert not comparable_filter.is_valid_comparable(
        base, ComparableFilterInput(f"{name} PS5", price=Decimal("40")),
    )
    result = await WallapopPriceCollector(market, detector, comparable_filter).collect_comparables(target, 40.4, -3.7)
    assert [item.listing_id for item in result] == ["new"]
    assert result[0].detected_game.release_identity == identity
    assert result[0].source_query == f"{name} PS5"
    market.search_listings.assert_awaited_once_with(
        keywords=f"{name} PS5", latitude=40.4, longitude=-3.7, max_results=100,
    )
