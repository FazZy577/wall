"""2A: Wallapop buyer protection fee as a pure, calibrated domain value object."""

from dataclasses import FrozenInstanceError
from decimal import ROUND_HALF_UP, ROUND_UP, Decimal, localcontext

import pytest

from domain.value_objects.buyer_protection import (
    WALLAPOP_BUYER_PROTECTION_2026_12,
    BuyerProtectionFeeTable,
    ProtectionTier,
    ProtectionUnavailableError,
)

pytestmark = pytest.mark.unit

TABLE = WALLAPOP_BUYER_PROTECTION_2026_12
CENT = Decimal("0.01")


def _fixed(bound: str, fee: str) -> ProtectionTier:
    return ProtectionTier(upper_bound=Decimal(bound), fixed_fee=Decimal(fee))


def _linear(bound: str, base: str, rate: str) -> ProtectionTier:
    return ProtectionTier(upper_bound=Decimal(bound), base_fee=Decimal(base), rate=Decimal(rate))


# Readings from the app's payment summary, taken by the user on 2026-12-04.
REAL_READINGS = [
    ("10.00", "1.69"),
    ("15.00", "1.81"),
    ("35.00", "3.31"),
    ("60.00", "5.19"),
    ("150.00", "11.94"),
]


@pytest.mark.parametrize(
    ("price", "expected"), REAL_READINGS, ids=[f"app-reading-{p}" for p, _ in REAL_READINGS]
)
def test_real_app_readings_are_reproduced_exactly(price: str, expected: str) -> None:
    assert TABLE.fee_for(Decimal(price)) == Decimal(expected)


BOUNDARIES = [
    ("0.01", "1.69", "smallest-price-fixed-tier"),
    ("13.00", "1.69", "fixed-tier-upper-bound-inclusive"),
    ("13.01", "1.66", "linear-tier-starts-below-fixed-fee"),
    ("657.00", "49.96", "linear-tier-upper-bound-inclusive"),
    ("657.01", "50.00", "cap-tier-starts"),
    ("2500.00", "50.00", "cap-tier-upper-bound-inclusive"),
]


@pytest.mark.parametrize(
    ("price", "expected"),
    [(price, expected) for price, expected, _ in BOUNDARIES],
    ids=[case_id for _, _, case_id in BOUNDARIES],
)
def test_tier_boundaries(price: str, expected: str) -> None:
    assert TABLE.fee_for(Decimal(price)) == Decimal(expected)


@pytest.mark.parametrize("price", ["2500.01", "3000", "1000000"], ids=["just-above", "3000", "1e6"])
def test_above_last_bound_protection_is_unavailable(price: str) -> None:
    with pytest.raises(ProtectionUnavailableError) as raised:
        TABLE.fee_for(Decimal(price))
    assert raised.value.price == Decimal(price)
    assert raised.value.maximum_price == Decimal("2500.00")


def test_unavailable_is_a_domain_outcome_not_an_input_error() -> None:
    assert not issubclass(ProtectionUnavailableError, ValueError)
    assert TABLE.maximum_price == Decimal("2500.00")


ROUNDING = [
    ("15.00", "1.81", "raw-1.815-truncated"),
    ("35.00", "3.31", "raw-3.315-truncated"),
    ("13.01", "1.66", "raw-1.66575-truncated"),
    ("15.999", "1.88", "three-decimal-price-raw-1.889925"),
    ("40.00", "3.69", "raw-3.69-already-exact"),
    ("60.00", "5.19", "raw-5.19-already-exact"),
]


@pytest.mark.parametrize(
    ("price", "expected"),
    [(price, expected) for price, expected, _ in ROUNDING],
    ids=[case_id for _, _, case_id in ROUNDING],
)
def test_linear_fee_is_rounded_down_to_cents(price: str, expected: str) -> None:
    assert TABLE.fee_for(Decimal(price)) == Decimal(expected)


def test_fee_does_not_depend_on_the_ambient_decimal_context() -> None:
    with localcontext() as context:
        context.prec = 3
        context.rounding = ROUND_UP
        assert TABLE.fee_for(Decimal("150.00")) == Decimal("11.94")
        assert TABLE.fee_for(Decimal("15.00")) == Decimal("1.81")


def test_tier_fee_is_only_computed_through_the_table() -> None:
    assert not hasattr(TABLE.tiers[0], "raw_fee")


def test_rounding_mode_is_part_of_the_table() -> None:
    half_up = BuyerProtectionFeeTable(tiers=TABLE.tiers, rounding=ROUND_HALF_UP)
    assert half_up.fee_for(Decimal("15.00")) == Decimal("1.82")
    assert TABLE.fee_for(Decimal("15.00")) == Decimal("1.81")


def test_discontinuity_after_the_fixed_tier_is_real_and_documented() -> None:
    # The fixed 1.69 tier ends at 13.00; the formula only reaches 1.69 again at 13.34.
    assert TABLE.fee_for(Decimal("13.00")) == Decimal("1.69")
    assert TABLE.fee_for(Decimal("13.01")) == Decimal("1.66")
    assert TABLE.fee_for(Decimal("13.33")) == Decimal("1.68")
    assert TABLE.fee_for(Decimal("13.34")) == Decimal("1.69")
    assert TABLE.fee_for(Decimal("13.01")) < TABLE.fee_for(Decimal("13.00"))


def _cents(start: str, end: str) -> list[Decimal]:
    first, last = int(Decimal(start) * 100), int(Decimal(end) * 100)
    return [Decimal(cents) / 100 for cents in range(first, last + 1)]


TIER_RANGES = [("0.01", "13.00"), ("13.01", "657.00"), ("657.01", "2500.00")]


@pytest.mark.parametrize(("start", "end"), TIER_RANGES, ids=["fixed-1.69", "linear", "fixed-50"])
def test_fee_is_monotonic_within_each_tier_for_every_cent(start: str, end: str) -> None:
    fees = [TABLE.fee_for(price) for price in _cents(start, end)]
    assert all(left <= right for left, right in zip(fees, fees[1:], strict=False))


@pytest.mark.parametrize(
    "price",
    [Decimal("0"), Decimal("-0.01"), Decimal("-10"), Decimal("NaN"), Decimal("Infinity")],
    ids=["zero", "minus-one-cent", "negative", "nan", "infinity"],
)
def test_invalid_decimal_prices_are_rejected(price: Decimal) -> None:
    with pytest.raises(ValueError, match="price"):
        TABLE.fee_for(price)


@pytest.mark.parametrize(
    "price", [10.0, None, 10, "10.00", True], ids=["float", "none", "int", "str", "bool"]
)
def test_non_decimal_prices_are_rejected(price: object) -> None:
    with pytest.raises(ValueError, match="price must be Decimal"):
        TABLE.fee_for(price)  # type: ignore[arg-type]


INVALID_TIERS = [
    (
        {"upper_bound": 13.0, "fixed_fee": Decimal("1")},
        "upper_bound must be Decimal",
        "float-bound",
    ),
    (
        {"upper_bound": Decimal("0"), "fixed_fee": Decimal("1")},
        "upper_bound must be > 0",
        "zero-bound",
    ),
    (
        {"upper_bound": Decimal("-5"), "fixed_fee": Decimal("1")},
        "upper_bound must be > 0",
        "neg-bound",
    ),
    (
        {"upper_bound": Decimal("NaN"), "fixed_fee": Decimal("1")},
        "upper_bound must be finite",
        "nan-bound",
    ),
    ({"upper_bound": Decimal("13")}, "exactly one", "no-fee-form"),
    (
        {
            "upper_bound": Decimal("13"),
            "fixed_fee": Decimal("1"),
            "base_fee": Decimal("1"),
            "rate": Decimal("0.1"),
        },
        "exactly one",
        "fixed-and-linear-mixed",
    ),
    (
        {"upper_bound": Decimal("13"), "fixed_fee": Decimal("1"), "rate": Decimal("0.1")},
        "exactly one",
        "fixed-and-rate-mixed",
    ),
    (
        {"upper_bound": Decimal("13"), "base_fee": Decimal("1")},
        "base_fee and rate",
        "base-without-rate",
    ),
    (
        {"upper_bound": Decimal("13"), "rate": Decimal("0.1")},
        "base_fee and rate",
        "rate-without-base",
    ),
    (
        {"upper_bound": Decimal("13"), "fixed_fee": Decimal("-1")},
        "fixed_fee must be non-negative",
        "neg-fixed",
    ),
    (
        {"upper_bound": Decimal("13"), "base_fee": Decimal("-1"), "rate": Decimal("0.1")},
        "base_fee must be non-negative",
        "neg-base",
    ),
    (
        {"upper_bound": Decimal("13"), "base_fee": Decimal("1"), "rate": Decimal("-0.1")},
        "rate must be non-negative",
        "neg-rate",
    ),
    (
        {"upper_bound": Decimal("13"), "base_fee": Decimal("1"), "rate": Decimal("1")},
        "rate must be < 1",
        "rate-one",
    ),
    (
        {"upper_bound": Decimal("13"), "base_fee": Decimal("1"), "rate": Decimal("1.5")},
        "rate must be < 1",
        "rate-above-one",
    ),
    ({"upper_bound": Decimal("13"), "fixed_fee": 1.69}, "fixed_fee must be Decimal", "float-fixed"),
    (
        {"upper_bound": Decimal("13"), "base_fee": 0.69, "rate": Decimal("0.075")},
        "base_fee must be Decimal",
        "float-base",
    ),
    (
        {"upper_bound": Decimal("13"), "base_fee": Decimal("0.69"), "rate": 0.075},
        "rate must be Decimal",
        "float-rate",
    ),
]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [(arguments, message) for arguments, message, _ in INVALID_TIERS],
    ids=[case_id for _, _, case_id in INVALID_TIERS],
)
def test_invalid_tiers_are_rejected(arguments: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ProtectionTier(**arguments)  # type: ignore[arg-type]


INVALID_TABLES = [
    ({"tiers": ()}, "at least one tier", "empty"),
    ({"tiers": [_fixed("13", "1.69")]}, "tiers must be a tuple", "list-not-tuple"),
    ({"tiers": ("13",)}, "ProtectionTier", "not-a-tier"),
    (
        {"tiers": (_fixed("657", "50"), _linear("13", "0.69", "0.075"))},
        "strictly increasing",
        "unordered",
    ),
    (
        {"tiers": (_fixed("13", "1.69"), _linear("13", "0.69", "0.075"))},
        "strictly increasing",
        "repeated-bound",
    ),
    (
        {"tiers": (_fixed("13", "1.69"),), "quantum": 0.01},
        "quantum must be Decimal",
        "float-quantum",
    ),
    (
        {"tiers": (_fixed("13", "1.69"),), "quantum": Decimal("0")},
        "quantum must be > 0",
        "zero-quantum",
    ),
    (
        {"tiers": (_fixed("13", "1.69"),), "quantum": Decimal("-0.01")},
        "quantum must be > 0",
        "neg-quantum",
    ),
    (
        {"tiers": (_fixed("13", "1.69"),), "rounding": "ROUND_SIDEWAYS"},
        "rounding",
        "unknown-rounding",
    ),
    (
        {"tiers": (_fixed("13", "1.69"),), "quantum": Decimal("0.05")},
        "power of ten",
        "five-cent-quantum",
    ),
]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [(arguments, message) for arguments, message, _ in INVALID_TABLES],
    ids=[case_id for _, _, case_id in INVALID_TABLES],
)
def test_invalid_tables_are_rejected(arguments: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        BuyerProtectionFeeTable(**arguments)  # type: ignore[arg-type]


def test_table_and_tiers_are_immutable() -> None:
    tier = TABLE.tiers[0]
    with pytest.raises(FrozenInstanceError):
        TABLE.tiers = ()  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        TABLE.rounding = ROUND_HALF_UP  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        tier.fixed_fee = Decimal("0")  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        tier.upper_bound = Decimal("99")  # type: ignore[misc]
    assert isinstance(TABLE.tiers, tuple)
    with pytest.raises(AttributeError):
        TABLE.tiers.append(tier)  # type: ignore[attr-defined]


def test_calibrated_table_shape() -> None:
    assert [tier.upper_bound for tier in TABLE.tiers] == [
        Decimal("13.00"),
        Decimal("657.00"),
        Decimal("2500.00"),
    ]
    first, linear, cap = TABLE.tiers
    assert (first.fixed_fee, first.base_fee, first.rate) == (Decimal("1.69"), None, None)
    assert (linear.fixed_fee, linear.base_fee, linear.rate) == (
        None,
        Decimal("0.69"),
        Decimal("0.075"),
    )
    assert (cap.fixed_fee, cap.base_fee, cap.rate) == (Decimal("50.00"), None, None)


SAMPLE_PRICES = ["0.01", "1", "13", "13.01", "15", "99.99", "657", "657.01", "1000", "2500"]


@pytest.mark.parametrize("price", SAMPLE_PRICES)
def test_result_is_always_a_decimal_with_two_decimals_and_deterministic(price: str) -> None:
    first = TABLE.fee_for(Decimal(price))
    assert type(first) is Decimal
    assert first.as_tuple().exponent == -2
    assert all(TABLE.fee_for(Decimal(price)) == first for _ in range(3))


def test_fixed_fee_without_cents_is_still_quantized() -> None:
    table = BuyerProtectionFeeTable(tiers=(_fixed("10", "2"),))
    fee = table.fee_for(Decimal("5"))
    assert fee == Decimal("2.00")
    assert fee.as_tuple().exponent == -2
