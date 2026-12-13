"""Market price estimator with the user's own rule, "undercut_cheapest" (7-1).

Runs the pure rule of domain/value_objects/undercut_price.py over the clean
dataset that ResaleOutlierRemoval leaves (cheap junk and Tukey's expensive
outliers removed). Each comparable's title and description (raw_listing) say
whether it states a condition risk and stays out of the anchor set. The floor of
an undercut is low_junk_ratio x the median of the clean dataset (the estimator
does not see the incoming dataset). Confidence is the default score times the
anchor's distance to the median, capped for small samples; the decision is kept
in the estimate as price_rule for the report.
"""

from dataclasses import replace
from decimal import Decimal

from domain.interfaces.market_price_estimator import EstimationStrategy, MarketPriceEstimate
from domain.interfaces.price_dataset_builder import PriceDataset, PriceObservation
from domain.interfaces.price_statistics import PriceStatisticsResult
from domain.value_objects.undercut_price import (
    AnchorCandidate,
    UndercutPriceParameters,
    UndercutSelection,
    select_undercut_price,
    states_condition_risk,
    undercut_confidence,
)
from infrastructure.estimators.default_market_price_estimator import (
    DefaultMarketPriceEstimator,
)


def _text(observation: PriceObservation, field: str) -> str:
    value = observation.raw_listing.get(field, "")
    return value if isinstance(value, str) else ""


class UndercutMarketPriceEstimator(DefaultMarketPriceEstimator):
    """The user's rule: match the anchor, or undercut it with many listings there."""

    def __init__(self, parameters: UndercutPriceParameters) -> None:
        super().__init__()
        if not isinstance(parameters, UndercutPriceParameters):
            raise TypeError("parameters must be UndercutPriceParameters")
        self.parameters = parameters
        self.strategy = EstimationStrategy.UNDERCUT_CHEAPEST
        self._last_selection: UndercutSelection | None = None
        self._last_dataset: PriceDataset | None = None

    def estimate(
        self,
        dataset: PriceDataset,
        statistics: PriceStatisticsResult,
        observations_removed: int,
    ) -> MarketPriceEstimate:
        # super() asks _select_price for the price: the rule is selected there once
        # and reused here, so the price and price_rule can never drift apart.
        self._last_selection = None
        base = super().estimate(dataset, statistics, observations_removed)
        selection = self._last_selection
        if selection is None or self._last_dataset is not dataset:
            selection = self._selection(dataset, statistics)
        confidence = undercut_confidence(base.confidence_score, selection, statistics.median_price)
        return replace(
            base,
            confidence_score=confidence,
            confidence_level=self._determine_confidence_level(confidence),
            reason_code=self._determine_reason_code(
                sample_size=dataset.sample_size, iqr=statistics.iqr, confidence_score=confidence
            ),
            price_rule=selection,
        )

    def _select_price(
        self,
        dataset: PriceDataset,
        statistics: PriceStatisticsResult,
    ) -> tuple[Decimal, int | None, bool | None]:
        selection = self._selection(dataset, statistics)
        self._last_selection, self._last_dataset = selection, dataset
        # No typical support: the listings at the anchor price live in price_rule.
        return selection.price, None, None

    def _selection(
        self, dataset: PriceDataset, statistics: PriceStatisticsResult
    ) -> UndercutSelection:
        candidates = [
            AnchorCandidate(
                observation.price,
                excluded=states_condition_risk(
                    _text(observation, "title") or observation.title,
                    _text(observation, "description"),
                ),
            )
            for observation in dataset.observations
        ]
        floor = self.parameters.low_junk_ratio * statistics.median_price
        return select_undercut_price(candidates, floor, self.parameters)
