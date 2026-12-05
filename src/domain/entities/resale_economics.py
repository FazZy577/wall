"""Explicit Decimal-based economic policy and auditable resale calculation."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from domain._decimal import require_decimal
from domain.currency import validate_currency_code
from domain.value_objects.buyer_protection import BuyerProtectionFeeTable

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
# The buyer Protection tariff is Wallapop Spain's: it is only charged on EUR purchases.
PROTECTION_CURRENCY: Final = "EUR"
_NON_DECIMAL_BREAKDOWN_FIELDS: Final = frozenset(
    {"expected_item_sale_prices", "item_count", "currency", "protection_available"}
)


@dataclass(frozen=True)
class EconomicBreakdown:
    """Complete result of applying a resale economic policy."""

    reference_market_value: Decimal
    expected_item_sale_prices: tuple[Decimal, ...]
    expected_sale_revenue: Decimal
    quick_sale_discount_total: Decimal
    selling_fees: Decimal
    fixed_selling_costs: Decimal
    safety_buffer: Decimal
    acquisition_price: Decimal
    acquisition_overhead: Decimal
    total_acquisition_cost: Decimal
    net_expected_proceeds: Decimal
    net_profit: Decimal
    break_even_sale_revenue: Decimal
    item_count: int
    currency: str
    # Additive acquisition detail (2B); zero/True keeps older constructions valid.
    protection_fee: Decimal = ZERO
    acquisition_shipping_cost: Decimal = ZERO
    # False only for the informative breakdown of a purchase without Protection.
    protection_available: bool = True

    def __post_init__(self) -> None:
        for breakdown_field in fields(self):
            if breakdown_field.name not in _NON_DECIMAL_BREAKDOWN_FIELDS:
                require_decimal(breakdown_field.name, getattr(self, breakdown_field.name))
        for price in self.expected_item_sale_prices:
            require_decimal("expected_item_sale_prices", price, non_negative=True)
        validate_currency_code(self.currency)
        if not isinstance(self.protection_available, bool):
            raise TypeError("protection_available must be bool")

    @property
    def net_profit_margin_percentage(self) -> Decimal:
        if self.expected_sale_revenue > ZERO:
            return self.net_profit / self.expected_sale_revenue * HUNDRED
        return ZERO

    @property
    def net_roi_percentage(self) -> Decimal:
        if self.total_acquisition_cost > ZERO:
            return self.net_profit / self.total_acquisition_cost * HUNDRED
        return ZERO

    @property
    def acquisition_discount_to_reference_market_percentage(self) -> Decimal:
        if self.reference_market_value > ZERO:
            return (
                (self.reference_market_value - self.acquisition_price)
                / self.reference_market_value
                * HUNDRED
            )
        return ZERO


@dataclass(frozen=True)
class ResaleAbsoluteCosts:
    """Absolute resale costs for one currency."""

    quick_sale_discount_per_item: Decimal
    fixed_selling_cost_per_item: Decimal
    acquisition_overhead: Decimal
    # Shipping the purchased item to the buyer (2B); charged only in SHIPPING mode.
    acquisition_shipping_cost: Decimal = ZERO

    def __post_init__(self) -> None:
        for cost_field in fields(self):
            require_decimal(cost_field.name, getattr(self, cost_field.name), non_negative=True)


class AcquisitionMode(StrEnum):
    """How the user buys: with Wallapop shipping or in person."""

    SHIPPING = "shipping"
    IN_PERSON = "in_person"


@dataclass(frozen=True)
class AcquisitionCostModel:
    """Purchase-side costs on top of the price.

    SHIPPING charges each currency's acquisition_shipping_cost and, for EUR only,
    the buyer Protection when a table is given. IN_PERSON charges neither. The
    default (SHIPPING, no table) adds nothing while shipping costs are zero.
    """

    mode: AcquisitionMode = AcquisitionMode.SHIPPING
    protection: BuyerProtectionFeeTable | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.mode, AcquisitionMode):
            raise TypeError("mode must be AcquisitionMode")
        if self.protection is not None and not isinstance(
            self.protection, BuyerProtectionFeeTable
        ):
            raise TypeError("protection must be a BuyerProtectionFeeTable or None")
        if self.mode is AcquisitionMode.IN_PERSON and self.protection is not None:
            raise ValueError("An in-person purchase has no buyer Protection")

    def protection_fee(self, price: Decimal, currency: str) -> Decimal:
        """Protection for one purchase; may raise ProtectionUnavailableError."""
        if (
            self.mode is not AcquisitionMode.SHIPPING
            or self.protection is None
            or currency != PROTECTION_CURRENCY
            or price <= ZERO  # a zero price is already an invalid listing upstream
        ):
            return ZERO
        return self.protection.fee_for(price)

    def shipping_cost(self, costs: ResaleAbsoluteCosts) -> Decimal:
        if self.mode is AcquisitionMode.SHIPPING:
            return costs.acquisition_shipping_cost
        return ZERO


@dataclass(frozen=True)
class ResaleEconomicPolicy:
    """Currency-aware absolute costs and global dimensionless rates."""

    absolute_costs_by_currency: Mapping[str, ResaleAbsoluteCosts]
    selling_fee_rate: Decimal
    safety_buffer_rate: Decimal
    acquisition: AcquisitionCostModel = field(default_factory=AcquisitionCostModel)

    def __post_init__(self) -> None:
        if not isinstance(self.acquisition, AcquisitionCostModel):
            raise TypeError("acquisition must be an AcquisitionCostModel")
        validated_costs: dict[str, ResaleAbsoluteCosts] = {}
        for currency, costs in self.absolute_costs_by_currency.items():
            validate_currency_code(currency, "absolute_costs_by_currency key")
            if not isinstance(costs, ResaleAbsoluteCosts):
                raise TypeError(
                    "absolute_costs_by_currency values must be ResaleAbsoluteCosts"
                )
            validated_costs[currency] = costs
        object.__setattr__(
            self,
            "absolute_costs_by_currency",
            MappingProxyType(validated_costs),
        )

        for name, value in {
            "selling_fee_rate": self.selling_fee_rate,
            "safety_buffer_rate": self.safety_buffer_rate,
        }.items():
            require_decimal(name, value, non_negative=True)
        if self.selling_fee_rate >= ONE:
            raise ValueError("selling_fee_rate must be less than 1")
        if self.safety_buffer_rate >= ONE:
            raise ValueError("safety_buffer_rate must be less than 1")
        if self.selling_fee_rate + self.safety_buffer_rate >= ONE:
            raise ValueError("selling_fee_rate + safety_buffer_rate must be less than 1")

    @classmethod
    def neutral(cls, currency: str = "EUR") -> "ResaleEconomicPolicy":
        validate_currency_code(currency)
        return cls(
            {currency: ResaleAbsoluteCosts(ZERO, ZERO, ZERO)},
            ZERO,
            ZERO,
        )

    def _absolute_costs_for_currency(
        self, currency: str
    ) -> ResaleAbsoluteCosts:
        try:
            return self.absolute_costs_by_currency[currency]
        except KeyError:
            raise ValueError(
                f"No resale absolute costs configured for currency {currency}"
            ) from None

    def calculate(
        self,
        reference_item_prices: Sequence[Decimal],
        acquisition_price: Decimal,
        currency: str,
    ) -> EconomicBreakdown:
        """Calculate an auditable economic breakdown without rounding.

        Raises ProtectionUnavailableError when the purchase is above the last
        Protection tier: it cannot be bought with shipping. The analyzers turn it
        into a SKIP decision.
        """
        return self._calculate(reference_item_prices, acquisition_price, currency, True)

    def calculate_without_protection(
        self,
        reference_item_prices: Sequence[Decimal],
        acquisition_price: Decimal,
        currency: str,
    ) -> EconomicBreakdown:
        """Informative breakdown for a purchase whose Protection is unavailable.

        Marked protection_available=False; it must never support a BUY.
        """
        return self._calculate(reference_item_prices, acquisition_price, currency, False)

    def _calculate(
        self,
        reference_item_prices: Sequence[Decimal],
        acquisition_price: Decimal,
        currency: str,
        protection_available: bool,
    ) -> EconomicBreakdown:
        prices = tuple(reference_item_prices)
        for price in prices:
            require_decimal("reference item prices", price, non_negative=True)
        require_decimal("acquisition_price", acquisition_price, non_negative=True)
        validate_currency_code(currency)
        absolute_costs = self._absolute_costs_for_currency(currency)

        expected_prices = tuple(
            max(ZERO, price - absolute_costs.quick_sale_discount_per_item)
            for price in prices
        )
        reference_market_value = sum(prices, ZERO)
        expected_sale_revenue = sum(expected_prices, ZERO)
        quick_sale_discount_total = reference_market_value - expected_sale_revenue
        selling_fees = expected_sale_revenue * self.selling_fee_rate
        fixed_selling_costs = (
            Decimal(len(prices)) * absolute_costs.fixed_selling_cost_per_item
        )
        safety_buffer = expected_sale_revenue * self.safety_buffer_rate
        protection_fee = (
            self.acquisition.protection_fee(acquisition_price, currency)
            if protection_available
            else ZERO
        )
        shipping_cost = self.acquisition.shipping_cost(absolute_costs)
        total_acquisition_cost = acquisition_price + absolute_costs.acquisition_overhead
        # Added only when non-zero, so neutral defaults keep today's exact Decimal.
        if protection_fee:
            total_acquisition_cost += protection_fee
        if shipping_cost:
            total_acquisition_cost += shipping_cost
        net_expected_proceeds = (
            expected_sale_revenue
            - selling_fees
            - fixed_selling_costs
            - safety_buffer
        )
        net_profit = net_expected_proceeds - total_acquisition_cost
        break_even_sale_revenue = (
            total_acquisition_cost + fixed_selling_costs
        ) / (ONE - self.selling_fee_rate - self.safety_buffer_rate)

        return EconomicBreakdown(
            reference_market_value,
            expected_prices,
            expected_sale_revenue,
            quick_sale_discount_total,
            selling_fees,
            fixed_selling_costs,
            safety_buffer,
            acquisition_price,
            absolute_costs.acquisition_overhead,
            total_acquisition_cost,
            net_expected_proceeds,
            net_profit,
            break_even_sale_revenue,
            len(prices),
            currency,
            protection_fee=protection_fee,
            acquisition_shipping_cost=shipping_cost,
            protection_available=protection_available,
        )
