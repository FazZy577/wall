"""Outlier removal for the reseller's typical price (3P-2, steps 1-2).

1. Cheap junk: prices strictly below low_junk_ratio x the median of the
   incoming dataset are removed (1 EUR "consult me" listings and the like).
2. Expensive outliers: on what is left, Tukey's UPPER fence only
   (Q3 + 1.5 x IQR, recalculated, with the same abstentions as
   DefaultOutlierRemoval: fewer than 4 prices or a zero IQR remove nothing).
   Nothing is removed below with the IQR: step 1 already handles that side.
"""

from datetime import UTC, datetime
from decimal import Decimal

from domain.currency import CurrencyMismatchError
from domain.interfaces.outlier_removal import (
    IOutlierRemoval,
    OutlierMethod,
    OutlierObservation,
    OutlierReason,
    OutlierRemovalResult,
)
from domain.interfaces.price_dataset_builder import PriceDataset, PriceObservation
from domain.interfaces.price_statistics import IPriceStatistics, PriceStatisticsResult
from domain.value_objects.typical_price import TypicalPriceParameters, low_junk_threshold

TUKEY_MULTIPLIER = Decimal("1.5")
TUKEY_MIN_OBSERVATIONS = 4


class ResaleOutlierRemoval(IOutlierRemoval):
    """Cheap junk below a ratio of the median, then Tukey's upper fence."""

    def __init__(self, parameters: TypicalPriceParameters, statistics: IPriceStatistics) -> None:
        if not isinstance(parameters, TypicalPriceParameters):
            raise TypeError("parameters must be TypicalPriceParameters")
        self.parameters = parameters
        self.statistics = statistics

    def remove_outliers(
        self, dataset: PriceDataset, statistics: PriceStatisticsResult
    ) -> OutlierRemovalResult:
        if dataset.currency != statistics.currency:
            raise CurrencyMismatchError(dataset.currency, statistics.currency, "OutlierRemoval")
        threshold = low_junk_threshold(statistics.median_price, self.parameters)
        removed: list[OutlierObservation] = []
        kept: list[PriceObservation] = []
        for observation in dataset.observations:
            if observation.price < threshold:
                removed.append(self._outlier(observation, OutlierReason.BELOW_JUNK_RATIO))
            else:
                kept.append(observation)

        upper_bound = statistics.max_price
        if len(kept) >= TUKEY_MIN_OBSERVATIONS:
            kept_statistics = self.statistics.calculate(self._dataset(dataset, kept))
            if kept_statistics.iqr != Decimal("0"):
                upper_bound = kept_statistics.q3 + TUKEY_MULTIPLIER * kept_statistics.iqr
                above = [observation for observation in kept if observation.price > upper_bound]
                removed.extend(
                    self._outlier(observation, OutlierReason.ABOVE_UPPER_BOUND)
                    for observation in above
                )
                kept = [observation for observation in kept if observation.price <= upper_bound]

        return OutlierRemovalResult(
            clean_dataset=self._dataset(dataset, kept),
            removed_observations=removed,
            removed_count=len(removed),
            kept_count=len(kept),
            lower_bound=threshold,
            upper_bound=upper_bound,
            method=OutlierMethod.JUNK_RATIO_AND_UPPER_IQR,
        )

    @staticmethod
    def _dataset(source: PriceDataset, observations: list[PriceObservation]) -> PriceDataset:
        return PriceDataset(
            observations=list(observations),
            game=source.game,
            created_at=datetime.now(UTC),
            sample_size=len(observations),
            currency=source.currency,
        )

    @staticmethod
    def _outlier(observation: PriceObservation, reason: OutlierReason) -> OutlierObservation:
        return OutlierObservation(
            price=observation.price,
            currency=observation.currency,
            reason=reason,
            original_observation=observation,
        )
