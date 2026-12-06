"""3P-2: steps 1-6 of the typical price over a price dataset.

Steps 1-2 (cheap junk, expensive Tukey outliers) are ResaleOutlierRemoval;
steps 3-6 are TypicalMarketPriceEstimator. Confidence keeps the median
estimator's formula, computed on the clean set.
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from domain.interfaces.game_detector import DetectedGame, DetectionMethod, Platform
from domain.interfaces.market_price_estimator import EstimationStrategy, MarketPriceEstimate
from domain.interfaces.outlier_removal import OutlierMethod, OutlierReason
from domain.interfaces.price_dataset_builder import PriceDataset, PriceObservation
from domain.value_objects.typical_price import DEFAULT_TYPICAL_PRICE_PARAMETERS
from infrastructure.estimators.default_market_price_estimator import (
    DefaultMarketPriceEstimator,
)
from infrastructure.estimators.typical_market_price_estimator import (
    TypicalMarketPriceEstimator,
)
from infrastructure.outliers.resale_outlier_removal import ResaleOutlierRemoval
from infrastructure.statistics.default_price_statistics import DefaultPriceStatistics

pytestmark = pytest.mark.unit

D = Decimal
GAME = DetectedGame(
    canonical_name="Super Mario Maker 2",
    matched_text="super mario maker 2",
    platform=Platform.SWITCH,
    confidence=1.0,
    detection_method=DetectionMethod.EXACT_MATCH,
)
STATISTICS = DefaultPriceStatistics()


def _dataset(*prices: str) -> PriceDataset:
    observations = [
        PriceObservation(
            price=D(price),
            currency="EUR",
            listing_id=str(index),
            title=f"Listing {index}",
            platform=Platform.SWITCH,
            source="test",
            raw_listing={},
        )
        for index, price in enumerate(prices, 1)
    ]
    return PriceDataset(
        observations=observations,
        game=GAME,
        created_at=datetime.now(UTC),
        sample_size=len(observations),
        currency="EUR",
    )


def _typical(*prices: str) -> MarketPriceEstimate:
    dataset = _dataset(*prices)
    removal = ResaleOutlierRemoval(DEFAULT_TYPICAL_PRICE_PARAMETERS, STATISTICS)
    result = removal.remove_outliers(dataset, STATISTICS.calculate(dataset))
    clean = result.clean_dataset
    return TypicalMarketPriceEstimator(DEFAULT_TYPICAL_PRICE_PARAMETERS).estimate(
        clean, STATISTICS.calculate(clean), result.removed_count
    )


def _prices(dataset: PriceDataset) -> list[Decimal]:
    return [observation.price for observation in dataset.observations]


# --- the user's rule ------------------------------------------------------------


def test_most_listings_at_twenty_give_twenty() -> None:
    estimate = _typical("19", "19", "20", "20", "20", "20", "24", "24")
    assert estimate.estimated_price == D("20.00")
    assert estimate.support_count == 6
    assert estimate.typical_price_supported is True
    assert estimate.strategy is EstimationStrategy.TYPICAL


def test_from_nine_ninety_nine_many_at_ten_gives_ten() -> None:
    estimate = _typical("9.99", "10", "10", "10", "12")
    assert (estimate.estimated_price, estimate.support_count) == (D("10.00"), 4)


def test_one_euro_junk_is_dropped_before_the_typical_price() -> None:
    estimate = _typical("1", "30", "30", "31", "35")
    assert estimate.estimated_price == D("30.00")
    assert estimate.support_count == 3
    assert estimate.observations_removed == 1
    assert (estimate.sample_size, estimate.minimum_price) == (4, D("30"))


def test_unsupported_typical_price_is_the_clean_median() -> None:
    estimate = _typical("20", "30", "40", "50")
    assert estimate.estimated_price == D("35.00")
    assert (estimate.support_count, estimate.typical_price_supported) == (1, False)
    assert estimate.strategy is EstimationStrategy.TYPICAL


def test_single_price() -> None:
    estimate = _typical("22")
    assert estimate.estimated_price == D("22.00")
    assert (estimate.support_count, estimate.typical_price_supported) == (1, False)


def test_all_prices_equal() -> None:
    estimate = _typical("15", "15", "15", "15")
    assert (estimate.estimated_price, estimate.support_count) == (D("15.00"), 4)
    assert estimate.observations_removed == 0


def test_cheap_game_uses_the_minimum_window() -> None:
    estimate = _typical("2", "2.50", "3", "2.50")
    assert (estimate.estimated_price, estimate.support_count) == (D("2.50"), 4)


# --- steps 1 and 2 --------------------------------------------------------------


def test_junk_is_strictly_below_half_the_median() -> None:
    dataset = _dataset("15", "30", "30", "30", "31")
    result = ResaleOutlierRemoval(DEFAULT_TYPICAL_PRICE_PARAMETERS, STATISTICS).remove_outliers(
        dataset, STATISTICS.calculate(dataset)
    )
    assert _prices(result.clean_dataset) == [D("15"), D("30"), D("30"), D("30"), D("31")]
    assert result.removed_count == 0


def test_expensive_outliers_above_the_upper_fence_are_removed() -> None:
    dataset = _dataset("20", "20", "21", "22", "20", "60")
    result = ResaleOutlierRemoval(DEFAULT_TYPICAL_PRICE_PARAMETERS, STATISTICS).remove_outliers(
        dataset, STATISTICS.calculate(dataset)
    )
    assert _prices(result.clean_dataset) == [D("20"), D("20"), D("21"), D("22"), D("20")]
    assert [outlier.reason for outlier in result.removed_observations] == [
        OutlierReason.ABOVE_UPPER_BOUND
    ]
    assert result.method is OutlierMethod.JUNK_RATIO_AND_UPPER_IQR


def test_low_tukey_outliers_are_not_removed() -> None:
    # Tukey's lower fence here is 18.5: 16 would go with the median method.
    dataset = _dataset("16", "20", "20", "20", "21", "21", "21")
    statistics = STATISTICS.calculate(dataset)
    assert statistics.q1 - D("1.5") * statistics.iqr > D("16")
    result = ResaleOutlierRemoval(DEFAULT_TYPICAL_PRICE_PARAMETERS, STATISTICS).remove_outliers(
        dataset, statistics
    )
    assert result.removed_count == 0


def test_upper_fence_is_computed_after_the_junk_is_gone() -> None:
    # With the junk inside, Tukey's upper fence is 64 and 60 would stay.
    dataset = _dataset("1", "2", "30", "30", "30", "31", "31", "60")
    raw_statistics = STATISTICS.calculate(dataset)
    assert raw_statistics.q3 + D("1.5") * raw_statistics.iqr > D("60")
    result = ResaleOutlierRemoval(DEFAULT_TYPICAL_PRICE_PARAMETERS, STATISTICS).remove_outliers(
        dataset, raw_statistics
    )
    assert _prices(result.clean_dataset) == [D("30"), D("30"), D("30"), D("31"), D("31")]
    assert [outlier.reason for outlier in result.removed_observations] == [
        OutlierReason.BELOW_JUNK_RATIO,
        OutlierReason.BELOW_JUNK_RATIO,
        OutlierReason.ABOVE_UPPER_BOUND,
    ]
    assert result.removed_count == 3


def test_small_or_flat_sets_keep_tukey_abstentions() -> None:
    for prices in (("10", "11", "40"), ("10", "10", "10", "10", "10", "10", "50")):
        dataset = _dataset(*prices)
        result = ResaleOutlierRemoval(DEFAULT_TYPICAL_PRICE_PARAMETERS, STATISTICS).remove_outliers(
            dataset, STATISTICS.calculate(dataset)
        )
        assert result.removed_count == 0, prices


# --- confidence and neutrality ------------------------------------------------


def test_confidence_keeps_the_median_formula_on_the_clean_set() -> None:
    dataset = _dataset("19", "19", "20", "20", "20", "20", "24", "24")
    statistics = STATISTICS.calculate(dataset)
    median_estimate = DefaultMarketPriceEstimator().estimate(dataset, statistics, 0)
    typical = TypicalMarketPriceEstimator(DEFAULT_TYPICAL_PRICE_PARAMETERS).estimate(
        dataset, statistics, 0
    )
    assert typical.confidence_score == median_estimate.confidence_score
    assert typical.confidence_level == median_estimate.confidence_level
    assert typical.reason_code == median_estimate.reason_code
    assert typical.sample_size == median_estimate.sample_size


def test_median_estimator_marks_no_support() -> None:
    dataset = _dataset("19", "19", "20", "20", "20", "20", "24", "24")
    estimate = DefaultMarketPriceEstimator().estimate(dataset, STATISTICS.calculate(dataset), 0)
    assert estimate.strategy is EstimationStrategy.MEDIAN
    assert estimate.estimated_price == D("20")
    assert estimate.support_count is None
    assert estimate.typical_price_supported is None
