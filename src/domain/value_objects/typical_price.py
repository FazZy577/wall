"""The reseller's typical price: the mode of asking prices, with a tolerance (3P-2).

The user's rule: "I sell 1 EUR, at most 2, below the price most listings ask".
The quick-sale discount already exists elsewhere; this module only finds the
price "most listings ask": for each price p, its support is the number of
prices within [p - t(p), p + t(p)], t(p) = max(window_pct * p, window_min).
The group is named by the best supported price (group_selection "largest",
the cheapest on a tie) or by the cheapest price with enough support
("cheapest_supported"; which one to use is a pending user decision), and the
typical price is the median of that group, quantized to cents. Without a
clear group (support below min_support) the median of all prices is used and
flagged as unsupported.

Pure domain: Decimal only, no I/O. The parameters were fixed before looking at
real data (calibration of 2026-12-05 against readings from the app).
"""

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

CENT = Decimal("0.01")


def _require_finite_decimal(name: str, value: object) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal")
    if not value.is_finite():
        raise ValueError(f"{name} must be finite")
    return value


class GroupSelection(StrEnum):
    """Which supported group names the typical price (user decision pending)."""

    LARGEST = "largest"  # most support; on a tie, the cheapest
    CHEAPEST_SUPPORTED = "cheapest_supported"  # cheapest price with support >= minimum


@dataclass(frozen=True)
class TypicalPriceParameters:
    """Tolerances of the typical price; validated, Decimal for every amount or ratio."""

    low_junk_ratio: Decimal  # prices below ratio * median are junk
    window_pct: Decimal  # relative half-width of the window around a price
    window_min: Decimal  # minimum half-width, in the dataset currency
    min_support: int  # prices a group needs to be a clear group
    group_selection: GroupSelection = GroupSelection.LARGEST

    def __post_init__(self) -> None:
        ratio = _require_finite_decimal("low_junk_ratio", self.low_junk_ratio)
        pct = _require_finite_decimal("window_pct", self.window_pct)
        minimum = _require_finite_decimal("window_min", self.window_min)
        if not Decimal("0") < ratio <= Decimal("1"):
            raise ValueError("low_junk_ratio must be greater than 0 and at most 1")
        if not Decimal("0") <= pct < Decimal("1"):
            raise ValueError("window_pct must be at least 0 and less than 1")
        if minimum < 0:
            raise ValueError("window_min must be non-negative")
        if type(self.min_support) is not int:
            raise TypeError("min_support must be an integer")
        if self.min_support < 1:
            raise ValueError("min_support must be at least 1")
        if not isinstance(self.group_selection, GroupSelection):
            raise TypeError("group_selection must be a GroupSelection")


DEFAULT_TYPICAL_PRICE_PARAMETERS = TypicalPriceParameters(
    low_junk_ratio=Decimal("0.50"),
    window_pct=Decimal("0.05"),
    window_min=Decimal("0.50"),
    min_support=3,
)


@dataclass(frozen=True)
class TypicalPriceSelection:
    """The typical price, how many prices back it and whether that is a clear group."""

    price: Decimal
    support_count: int
    supported: bool


def window_tolerance(price: Decimal, parameters: TypicalPriceParameters) -> Decimal:
    """Half-width of the window around one price: max(pct * price, minimum)."""
    return max(parameters.window_pct * price, parameters.window_min)


def low_junk_threshold(median: Decimal, parameters: TypicalPriceParameters) -> Decimal:
    """Prices strictly below this value are junk (step 1)."""
    return parameters.low_junk_ratio * median


def _window(
    price: Decimal, prices: Sequence[Decimal], parameters: TypicalPriceParameters
) -> list[Decimal]:
    tolerance = window_tolerance(price, parameters)
    return [other for other in prices if price - tolerance <= other <= price + tolerance]


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def select_typical_price(
    prices: Sequence[Decimal], parameters: TypicalPriceParameters
) -> TypicalPriceSelection:
    """Steps 3-6 over already clean prices (junk and expensive outliers removed)."""
    if not prices:
        raise ValueError("typical price needs at least one price")
    for price in prices:
        _require_finite_decimal("price", price)
    ordered = sorted(prices)
    windows = [_window(price, ordered, parameters) for price in ordered]  # cheapest first
    chosen = _choose(windows, parameters)
    if chosen is None:
        largest = max(len(window) for window in windows)
        return TypicalPriceSelection(_cents(statistics.median(ordered)), largest, False)
    return TypicalPriceSelection(_cents(statistics.median(chosen)), len(chosen), True)


def _choose(
    windows: Sequence[list[Decimal]], parameters: TypicalPriceParameters
) -> list[Decimal] | None:
    """The window that names the group, or None without a clear group.

    windows are in price order, cheapest first.
    """
    supported = [window for window in windows if len(window) >= parameters.min_support]
    if not supported:
        return None
    if parameters.group_selection is GroupSelection.CHEAPEST_SUPPORTED:
        return supported[0]
    # max() keeps the first maximum: on a tie, the cheapest price.
    return max(supported, key=len)
