"""Cost assumptions shown in the reports (2C): a read-only view of the economics config.

Presentation only: it describes the configuration and adds up the purchase line
shown to the user. It never decides anything.
"""

from dataclasses import dataclass
from decimal import Decimal

from domain.entities.resale_economics import PROTECTION_CURRENCY, EconomicBreakdown
from domain.value_objects.buyer_protection import WALLAPOP_BUYER_PROTECTION_2026_12
from domain.value_objects.typical_price import TypicalPriceParameters
from domain.value_objects.undercut_price import UndercutPriceParameters
from presentation.cli.config import EconomicsConfig, PricingConfig

CALIBRATED_PROTECTION_LABEL = "Wallapop 2026-12 (calibrated 2026-12-04)"
CUSTOM_PROTECTION_LABEL = "custom (from TOML)"


@dataclass(frozen=True)
class PriceMethodAssumption:
    """How market prices were estimated: "median", "typical" or "undercut_cheapest".

    parameters: the typical price's; undercut: the user's rule's (7-1).
    """

    method: str
    parameters: TypicalPriceParameters | None = None
    undercut: UndercutPriceParameters | None = None

    @classmethod
    def from_pricing(cls, pricing: PricingConfig | None) -> "PriceMethodAssumption":
        if pricing is None or pricing.method == "median":
            return cls("median")
        if pricing.method == "undercut_cheapest":
            return cls(pricing.method, undercut=pricing.undercut_parameters())
        return cls(pricing.method, pricing.typical_parameters())


MEDIAN_PRICE_METHOD = PriceMethodAssumption("median")


@dataclass(frozen=True)
class ProtectionAssumption:
    table: str  # "wallapop_2026_12" or "custom"
    label: str
    currency: str
    rounding: str
    maximum_price: Decimal


@dataclass(frozen=True)
class CurrencyCostAssumptions:
    currency: str
    quick_sale_discount_per_item: Decimal
    fixed_selling_cost_per_item: Decimal
    acquisition_overhead: Decimal
    acquisition_shipping_cost: Decimal
    individual_min_net_profit: Decimal
    lot_min_net_profit: Decimal


@dataclass(frozen=True)
class CostAssumptions:
    """What the economics of one run assumed, as configured."""

    acquisition_mode: str | None  # None: no [economics.acquisition] section
    protection: ProtectionAssumption | None
    selling_fee_rate: Decimal
    safety_buffer_rate: Decimal
    individual_min_net_profit_margin_percent: Decimal
    individual_min_confidence_score: float
    lot_min_net_profit_margin_percent: Decimal
    lot_min_aggregate_confidence_score: float
    currencies: tuple[CurrencyCostAssumptions, ...]
    # The pre-2B setup: no acquisition section and no lot shipping anywhere.
    neutral_acquisition_costs: bool
    # 3P-2: without [pricing] (or with an old caller) the median, as before.
    price_method: PriceMethodAssumption = MEDIAN_PRICE_METHOD

    @classmethod
    def from_economics(
        cls, economics: EconomicsConfig, pricing: PricingConfig | None = None
    ) -> "CostAssumptions":
        acquisition = economics.acquisition
        protection = None
        if acquisition is not None:
            table = acquisition.protection_table()
            if table is not None:
                calibrated = table is WALLAPOP_BUYER_PROTECTION_2026_12
                protection = ProtectionAssumption(
                    table="wallapop_2026_12" if calibrated else "custom",
                    label=CALIBRATED_PROTECTION_LABEL if calibrated else CUSTOM_PROTECTION_LABEL,
                    currency=PROTECTION_CURRENCY,
                    rounding=table.rounding,
                    maximum_price=table.maximum_price,
                )
        currencies = tuple(
            CurrencyCostAssumptions(
                currency=entry.currency,
                quick_sale_discount_per_item=entry.quick_sale_discount_per_item,
                fixed_selling_cost_per_item=entry.fixed_selling_cost_per_item,
                acquisition_overhead=entry.acquisition_overhead,
                acquisition_shipping_cost=entry.acquisition_shipping_cost,
                individual_min_net_profit=entry.individual_min_net_profit,
                lot_min_net_profit=entry.lot_min_net_profit,
            )
            for entry in economics.currencies
        )
        return cls(
            acquisition_mode=None if acquisition is None else acquisition.mode,
            protection=protection,
            selling_fee_rate=economics.selling_fee_rate,
            safety_buffer_rate=economics.safety_buffer_rate,
            individual_min_net_profit_margin_percent=(
                economics.individual_min_net_profit_margin_percent
            ),
            individual_min_confidence_score=economics.individual_min_confidence_score,
            lot_min_net_profit_margin_percent=economics.lot_min_net_profit_margin_percent,
            lot_min_aggregate_confidence_score=economics.lot_min_aggregate_confidence_score,
            currencies=currencies,
            neutral_acquisition_costs=acquisition is None
            and all(entry.acquisition_shipping_cost == 0 for entry in currencies),
            price_method=PriceMethodAssumption.from_pricing(pricing),
        )

    def for_currency(self, currency: str) -> CurrencyCostAssumptions | None:
        return next((entry for entry in self.currencies if entry.currency == currency), None)


def purchase_total(breakdown: EconomicBreakdown) -> Decimal:
    """The sum shown on the Purchase line; equals the domain total_acquisition_cost."""
    return (
        breakdown.acquisition_price
        + breakdown.protection_fee
        + breakdown.acquisition_shipping_cost
        + breakdown.acquisition_overhead
    )
