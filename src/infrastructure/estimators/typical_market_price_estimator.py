"""Market price estimator with the reseller's typical price (3P-2).

Steps 3-6 of the typical price over the clean dataset that
ResaleOutlierRemoval leaves (steps 1-2). Confidence, levels and reason codes
keep the median estimator's formulas, computed on that same clean set.
"""

from decimal import Decimal

from domain.interfaces.market_price_estimator import EstimationStrategy
from domain.interfaces.price_dataset_builder import PriceDataset
from domain.interfaces.price_statistics import PriceStatisticsResult
from domain.value_objects.typical_price import TypicalPriceParameters, select_typical_price
from infrastructure.estimators.default_market_price_estimator import (
    DefaultMarketPriceEstimator,
)


class TypicalMarketPriceEstimator(DefaultMarketPriceEstimator):
    """Typical price (mode with tolerance) with the default confidence."""

    def __init__(self, parameters: TypicalPriceParameters) -> None:
        super().__init__()
        if not isinstance(parameters, TypicalPriceParameters):
            raise TypeError("parameters must be TypicalPriceParameters")
        self.parameters = parameters
        self.strategy = EstimationStrategy.TYPICAL

    def _select_price(
        self,
        dataset: PriceDataset,
        statistics: PriceStatisticsResult,
    ) -> tuple[Decimal, int | None, bool | None]:
        del statistics
        selection = select_typical_price(
            [observation.price for observation in dataset.observations], self.parameters
        )
        return selection.price, selection.support_count, selection.supported
