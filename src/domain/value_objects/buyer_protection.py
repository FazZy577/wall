"""Wallapop buyer protection fee ("Proteccion Wallapop") as a pure value object.

The buyer, not the seller, pays this fee when buying with shipping, so for the
user it is an acquisition cost of a lot. Wallapop does not publish the formula:
the calibrated table below was deduced from real readings of the app.
"""

from dataclasses import dataclass
from decimal import (
    ROUND_05UP,
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_DOWN,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    ROUND_UP,
    Context,
    Decimal,
    localcontext,
)

from domain._decimal import require_decimal

ZERO = Decimal("0")
ONE = Decimal("1")
CENT = Decimal("0.01")
# Fixed arithmetic context so the fee never depends on the caller's decimal context.
FEE_CONTEXT = Context(prec=28, rounding=ROUND_HALF_EVEN)
ROUNDING_MODES = frozenset(
    {
        ROUND_05UP,
        ROUND_CEILING,
        ROUND_DOWN,
        ROUND_FLOOR,
        ROUND_HALF_DOWN,
        ROUND_HALF_EVEN,
        ROUND_HALF_UP,
        ROUND_UP,
    }
)


class ProtectionUnavailableError(Exception):
    """Above the last tier Wallapop offers no protection: no purchase with shipping."""

    def __init__(self, price: Decimal, maximum_price: Decimal) -> None:
        super().__init__(
            f"Buyer protection is unavailable for price {price}; maximum is {maximum_price}"
        )
        self.price = price
        self.maximum_price = maximum_price


def _require_decimal(name: str, value: object, *, non_negative: bool = False) -> None:
    """Domain Decimal check, reporting a wrong type as ValueError like other rules here."""
    try:
        require_decimal(name, value, non_negative=non_negative)  # type: ignore[arg-type]
    except TypeError as error:
        raise ValueError(str(error)) from error


def _require_positive(name: str, value: object) -> None:
    _require_decimal(name, value)
    if value <= ZERO:  # type: ignore[operator]
        raise ValueError(f"{name} must be > 0")


@dataclass(frozen=True)
class ProtectionTier:
    """Prices up to upper_bound (inclusive) pay a fixed fee or base_fee + rate x price."""

    upper_bound: Decimal
    fixed_fee: Decimal | None = None
    base_fee: Decimal | None = None
    rate: Decimal | None = None

    def __post_init__(self) -> None:
        _require_positive("upper_bound", self.upper_bound)
        has_fixed = self.fixed_fee is not None
        has_linear = self.base_fee is not None or self.rate is not None
        if has_fixed == has_linear:
            raise ValueError("A tier needs exactly one form: fixed_fee, or base_fee and rate")
        if has_fixed:
            _require_decimal("fixed_fee", self.fixed_fee, non_negative=True)
            return
        if self.base_fee is None or self.rate is None:
            raise ValueError("A linear tier needs both base_fee and rate")
        _require_decimal("base_fee", self.base_fee, non_negative=True)
        _require_decimal("rate", self.rate, non_negative=True)
        if self.rate >= ONE:
            raise ValueError("rate must be < 1")

    def _raw_fee(self, price: Decimal) -> Decimal:
        """Unrounded fee for a price that belongs to this tier."""
        if self.fixed_fee is not None:
            return self.fixed_fee
        assert self.base_fee is not None and self.rate is not None  # guaranteed by validation
        return self.base_fee + self.rate * price


@dataclass(frozen=True)
class BuyerProtectionFeeTable:
    """Contiguous tiers: the first covers (0, bound_1], each next (bound_n-1, bound_n]."""

    tiers: tuple[ProtectionTier, ...]
    quantum: Decimal = CENT
    rounding: str = ROUND_DOWN

    def __post_init__(self) -> None:
        if not isinstance(self.tiers, tuple):
            raise ValueError("tiers must be a tuple of ProtectionTier")
        if not self.tiers:
            raise ValueError("A protection table needs at least one tier")
        if not all(isinstance(tier, ProtectionTier) for tier in self.tiers):
            raise ValueError("Every tier must be a ProtectionTier")
        bounds = [tier.upper_bound for tier in self.tiers]
        if any(lower >= upper for lower, upper in zip(bounds, bounds[1:], strict=False)):
            raise ValueError("Tier upper bounds must be strictly increasing")
        _require_positive("quantum", self.quantum)
        if self.quantum.normalize().as_tuple().digits != (1,):
            # quantize() honors only the exponent, so 0.05 would silently mean 0.01.
            raise ValueError("quantum must be a power of ten, such as 0.01")
        if self.rounding not in ROUNDING_MODES:
            raise ValueError(f"Unknown decimal rounding mode: {self.rounding!r}")

    @property
    def maximum_price(self) -> Decimal:
        """Highest price that still has protection (last tier bound, inclusive)."""
        return self.tiers[-1].upper_bound

    def fee_for(self, price: Decimal) -> Decimal:
        """Protection fee for one purchase price, quantized with the table rounding."""
        _require_positive("price", price)
        for tier in self.tiers:
            if price <= tier.upper_bound:
                with localcontext(FEE_CONTEXT):
                    raw = tier._raw_fee(price)
                    return raw.quantize(self.quantum, rounding=self.rounding)
        raise ProtectionUnavailableError(price, self.maximum_price)


WALLAPOP_BUYER_PROTECTION_2026_12 = BuyerProtectionFeeTable(
    tiers=(
        ProtectionTier(upper_bound=Decimal("13.00"), fixed_fee=Decimal("1.69")),
        ProtectionTier(
            upper_bound=Decimal("657.00"), base_fee=Decimal("0.69"), rate=Decimal("0.075")
        ),
        ProtectionTier(upper_bound=Decimal("2500.00"), fixed_fee=Decimal("50.00")),
    ),
    quantum=CENT,
    rounding=ROUND_DOWN,
)
"""Wallapop buyer protection, calibrated on 2026-12-04.

Source: the app's payment summary, read by the user on 2026-12-04 (price -> fee):
10.00 -> 1.69, 15.00 -> 1.81, 35.00 -> 3.31, 60.00 -> 5.19, 150.00 -> 11.94.

- price <= 13.00: fixed 1.69 (secondary sources; the 10.00 reading confirms it).
- 13.00 < price <= 657.00: 0.69 + 0.075 x price, truncated to cents (ROUND_DOWN);
  reproduces the 15, 35, 60 and 150 readings exactly.
- 657.00 < price <= 2500.00: fixed 50.00 cap (secondary sources; the 150.00
  reading only confirms the linear part keeps growing up to it).
- price > 2500.00: no protection, so no purchase with shipping
  (ProtectionUnavailableError).

Known discontinuity, real under this model and intentionally kept: from 13.01 to
13.33 the formula gives less than 1.69 (13.01 -> 1.66); it reaches 1.69 again at
13.34. Wallapop can change these values without notice, which is why block 2B
will make the table configurable from the TOML.
"""
