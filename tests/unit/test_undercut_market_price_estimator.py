"""7-1: UndercutMarketPriceEstimator, the user's rule over the clean dataset.

Steps 1-2 (cheap junk below low_junk_ratio x median, Tukey's upper fence) are the
same ResaleOutlierRemoval as the typical price. The estimator reads each
comparable's title and description (raw_listing) to leave the ones that state a
condition risk out of the anchor set, and keeps the decision in the estimate.
"""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from domain.interfaces.market_price_estimator import (
    ConfidenceLevel,
    EstimationStrategy,
    MarketPriceEstimate,
)
from domain.interfaces.price_dataset_builder import PriceDataset, PriceObservation
from domain.value_objects.typical_price import DEFAULT_TYPICAL_PRICE_PARAMETERS
from domain.value_objects.undercut_price import (
    DEFAULT_UNDERCUT_PRICE_PARAMETERS,
    SMALL_SAMPLE_CONFIDENCE_CAP,
    UndercutDecision,
)
from infrastructure.estimators.default_market_price_estimator import (
    DefaultMarketPriceEstimator,
)
from infrastructure.estimators.undercut_market_price_estimator import (
    UndercutMarketPriceEstimator,
)
from infrastructure.outliers.resale_outlier_removal import ResaleOutlierRemoval
from infrastructure.statistics.default_price_statistics import DefaultPriceStatistics
from tests.unit.test_typical_market_price_estimator import GAME

pytestmark = pytest.mark.unit

D = Decimal
STATISTICS = DefaultPriceStatistics()


def _dataset(*items: tuple[str, str]) -> PriceDataset:
    observations = [
        PriceObservation(
            price=D(price),
            currency="EUR",
            listing_id=str(index),
            title=f"Listing {index}",
            platform=GAME.platform,
            source="test",
            raw_listing={"title": f"Listing {index}", "description": description},
        )
        for index, (price, description) in enumerate(items, 1)
    ]
    return PriceDataset(
        observations=observations,
        game=GAME,
        created_at=datetime.now(UTC),
        sample_size=len(observations),
        currency="EUR",
    )


def _undercut(*items: tuple[str, str]) -> MarketPriceEstimate:
    dataset = _dataset(*items)
    removal = ResaleOutlierRemoval(DEFAULT_TYPICAL_PRICE_PARAMETERS, STATISTICS)
    result = removal.remove_outliers(dataset, STATISTICS.calculate(dataset))
    clean = result.clean_dataset
    return UndercutMarketPriceEstimator(DEFAULT_UNDERCUT_PRICE_PARAMETERS).estimate(
        clean, STATISTICS.calculate(clean), result.removed_count
    )


def _plain(*prices: str) -> tuple[tuple[str, str], ...]:
    return tuple((price, "Con su caja original.") for price in prices)


def test_strategy_and_price_rule_are_recorded() -> None:
    estimate = _undercut(*_plain("10", "12", "12", "13", "14", "15", "15", "15"))
    assert estimate.strategy is EstimationStrategy.UNDERCUT_CHEAPEST
    rule = estimate.price_rule
    assert rule is not None
    assert rule.anchor == D("12")
    assert rule.cheapest == D("10")
    assert rule.cheapest_ignored is True
    assert rule.anchor_count == 2
    assert rule.decision is UndercutDecision.MATCH
    assert rule.many_listings == 3
    assert rule.anchor_set_size == 8
    assert estimate.estimated_price == D("12.00")


def test_condition_risk_comparables_leave_the_anchor_set() -> None:
    estimate = _undercut(
        ("20", "Con su caja original."),
        ("20", "Cartucho sin carcasa"),
        ("22.50", "Cartucho del videojuego."),
        ("24.90", "Con caja."),
        ("26", "Con caja."),
    )
    assert estimate.price_rule is not None
    assert estimate.price_rule.excluded_count == 1
    assert estimate.estimated_price == D("22.50")


def test_undercut_when_three_share_the_anchor_price() -> None:
    estimate = _undercut(*_plain("15", "15", "15", "16", "17", "20", "20", "20"))
    assert estimate.price_rule is not None
    assert estimate.price_rule.decision is UndercutDecision.UNDERCUT
    assert estimate.estimated_price == D("14.50")


def test_confidence_is_the_default_score_times_the_anchor_distance() -> None:
    items = _plain("12", "12", "13", "14", "15", "15", "15", "15", "15", "15")
    estimate = _undercut(*items)
    clean = _dataset(*items)
    base = DefaultMarketPriceEstimator().estimate(clean, STATISTICS.calculate(clean), 0)
    # median 15, anchor 12: factor 1 - 3/15 = 0.8
    assert estimate.confidence_score == pytest.approx(round(base.confidence_score * 0.8, 2))


def test_small_sample_confidence_is_capped_and_very_low() -> None:
    estimate = _undercut(*_plain("20", "20", "21"))
    assert estimate.price_rule is not None
    assert estimate.price_rule.small_sample is True
    assert estimate.confidence_score <= SMALL_SAMPLE_CONFIDENCE_CAP
    assert estimate.confidence_level is ConfidenceLevel.VERY_LOW


def test_floor_is_the_junk_ratio_of_the_clean_median() -> None:
    estimate = _undercut(*_plain("3", "3", "3", "5", "5", "5", "5"))
    # anchor 3 with 3 listings -> 2.50, floor 0.50 x median 5 = 2.50
    assert estimate.estimated_price == D("2.50")


def test_missing_description_is_read_as_empty_text() -> None:
    dataset = _dataset(*_plain("10", "10", "11", "12"))
    observations = [replace(observation, raw_listing={}) for observation in dataset.observations]
    dataset = replace(dataset, observations=observations)
    estimate = UndercutMarketPriceEstimator(DEFAULT_UNDERCUT_PRICE_PARAMETERS).estimate(
        dataset, STATISTICS.calculate(dataset), 0
    )
    assert estimate.estimated_price == D("10.00")


def test_parameters_must_be_undercut_parameters() -> None:
    with pytest.raises(TypeError, match="UndercutPriceParameters"):
        UndercutMarketPriceEstimator(DEFAULT_TYPICAL_PRICE_PARAMETERS)  # type: ignore[arg-type]


def test_other_estimators_keep_no_price_rule() -> None:
    dataset = _dataset(*_plain("10", "12", "14"))
    estimate = DefaultMarketPriceEstimator().estimate(dataset, STATISTICS.calculate(dataset), 0)
    assert estimate.price_rule is None
