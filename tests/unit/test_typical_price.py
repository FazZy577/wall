"""3P-2: the reseller's typical price (mode with tolerance), pure domain rules.

The parameters (0.50 junk ratio, 5 % window, 0.50 minimum window, support 3)
were fixed before looking at any real data.
"""

from decimal import Decimal

import pytest

from domain.value_objects.typical_price import (
    DEFAULT_TYPICAL_PRICE_PARAMETERS,
    GroupSelection,
    TypicalPriceParameters,
    low_junk_threshold,
    select_typical_price,
    window_tolerance,
)

pytestmark = pytest.mark.unit

D = Decimal
P = DEFAULT_TYPICAL_PRICE_PARAMETERS


def _prices(*values: str) -> list[Decimal]:
    return [D(value) for value in values]


def test_default_parameters_are_the_fixed_ones() -> None:
    expected = TypicalPriceParameters(
        low_junk_ratio=D("0.50"),
        window_pct=D("0.05"),
        window_min=D("0.50"),
        min_support=3,
    )
    assert expected == P


@pytest.mark.parametrize(
    ("price", "tolerance"),
    [("30", "1.50"), ("10", "0.50"), ("9.99", "0.50"), ("2", "0.50"), ("10.01", "0.5005")],
)
def test_window_is_five_percent_with_a_fifty_cent_floor(price: str, tolerance: str) -> None:
    assert window_tolerance(D(price), P) == D(tolerance)


def test_low_junk_threshold_is_half_the_median() -> None:
    assert low_junk_threshold(D("30"), P) == D("15.00")


def test_most_supported_price_wins_and_its_window_median_is_the_price() -> None:
    selection = select_typical_price(_prices("19", "19", "20", "20", "20", "20", "24", "24"), P)
    assert (selection.price, selection.support_count, selection.supported) == (D("20.00"), 6, True)


def test_tie_goes_to_the_cheapest_price() -> None:
    # 9.99 and 10 both see 9.99, 10, 10, 10 (support 4): the cheaper one wins.
    selection = select_typical_price(_prices("9.99", "10", "10", "10", "12"), P)
    assert selection.support_count == 4
    assert selection.price == D("10.00")


def test_tie_between_two_separate_groups_takes_the_cheaper_group() -> None:
    selection = select_typical_price(_prices("20", "20", "20", "30", "30", "30"), P)
    assert (selection.price, selection.support_count) == (D("20.00"), 3)


def test_window_median_is_quantized_to_cents_half_up() -> None:
    # Every price sees the other three; the window median is 10.005.
    selection = select_typical_price(_prices("10.00", "10.01", "10.01", "10.00"), P)
    assert selection.price == D("10.01")  # median 10.005 -> half up
    assert selection.price.as_tuple().exponent == -2


def test_cheap_games_use_the_fifty_cent_minimum_window() -> None:
    # 5 % of 2.50 is 0.125; with the 0.50 floor 2, 2.50 and 3 support each other.
    selection = select_typical_price(_prices("2", "2.50", "3", "6"), P)
    assert selection.supported is True
    assert selection.support_count == 3
    assert selection.price == D("2.50")


def test_support_below_three_falls_back_to_the_median_and_is_flagged() -> None:
    selection = select_typical_price(_prices("10", "20", "30", "40"), P)
    assert (selection.price, selection.support_count, selection.supported) == (
        D("25.00"),
        1,
        False,
    )


def test_all_prices_equal() -> None:
    selection = select_typical_price(_prices("15", "15", "15", "15", "15"), P)
    assert (selection.price, selection.support_count, selection.supported) == (D("15.00"), 5, True)


def test_single_price_is_unsupported() -> None:
    selection = select_typical_price(_prices("17.5"), P)
    assert (selection.price, selection.support_count, selection.supported) == (
        D("17.50"),
        1,
        False,
    )


def test_order_of_prices_does_not_matter() -> None:
    forward = select_typical_price(_prices("24", "19", "20", "24", "20", "19", "20", "20"), P)
    assert forward.price == D("20.00")


def test_empty_prices_are_rejected() -> None:
    with pytest.raises(ValueError, match="at least one price"):
        select_typical_price([], P)


def test_float_prices_are_rejected() -> None:
    with pytest.raises(TypeError):
        select_typical_price([20.0], P)  # type: ignore[list-item]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("low_junk_ratio", D("0")),
        ("low_junk_ratio", D("1.01")),
        ("window_pct", D("-0.01")),
        ("window_pct", D("1")),
        ("window_min", D("-0.01")),
        ("min_support", 0),
        ("low_junk_ratio", D("NaN")),
    ],
)
def test_invalid_parameters_are_rejected(field: str, value: object) -> None:
    values: dict[str, object] = {
        "low_junk_ratio": D("0.50"),
        "window_pct": D("0.05"),
        "window_min": D("0.50"),
        "min_support": 3,
    }
    values[field] = value
    with pytest.raises(ValueError):
        TypicalPriceParameters(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize("field", ["low_junk_ratio", "window_pct", "window_min"])
def test_float_parameters_are_rejected(field: str) -> None:
    values: dict[str, object] = {
        "low_junk_ratio": D("0.50"),
        "window_pct": D("0.05"),
        "window_min": D("0.50"),
        "min_support": 3,
    }
    values[field] = 0.5
    with pytest.raises(TypeError):
        TypicalPriceParameters(**values)  # type: ignore[arg-type]


def test_boolean_min_support_is_rejected() -> None:
    with pytest.raises(TypeError):
        TypicalPriceParameters(D("0.50"), D("0.05"), D("0.50"), True)


# --- group selection (3P-2: the examples use "cheapest_supported"; both stay) -----

CHEAPEST = TypicalPriceParameters(
    D("0.50"), D("0.05"), D("0.50"), 3, GroupSelection.CHEAPEST_SUPPORTED
)


def test_group_selection_defaults_to_largest() -> None:
    assert P.group_selection is GroupSelection.LARGEST
    assert TypicalPriceParameters(D("0.50"), D("0.05"), D("0.50"), 3) == P
    assert [member.value for member in GroupSelection] == ["largest", "cheapest_supported"]


def test_largest_and_cheapest_supported_disagree_on_two_groups() -> None:
    prices = _prices("10", "10", "10", "12", "12", "12", "12")
    largest = select_typical_price(prices, P)
    cheapest = select_typical_price(prices, CHEAPEST)
    assert (largest.price, largest.support_count) == (D("12.00"), 4)
    assert (cheapest.price, cheapest.support_count, cheapest.supported) == (D("10.00"), 3, True)


def test_cheapest_supported_skips_cheaper_prices_without_support() -> None:
    # 19 sees only the two 19s; 20 is the cheapest price with support >= 3.
    selection = select_typical_price(
        _prices("19", "19", "20", "20", "20", "20", "24", "24"), CHEAPEST
    )
    assert (selection.price, selection.support_count) == (D("20.00"), 6)


def test_cheapest_supported_takes_the_cheapest_window_even_if_smaller() -> None:
    selection = select_typical_price(
        _prices("20", "20", "20", "30", "30", "30", "30", "30"), CHEAPEST
    )
    assert (selection.price, selection.support_count) == (D("20.00"), 3)
    assert select_typical_price(
        _prices("20", "20", "20", "30", "30", "30", "30", "30"), P
    ).price == D("30.00")


def test_cheapest_supported_window_median_like_the_rule_example() -> None:
    selection = select_typical_price(_prices("9.99", "10", "10", "10", "12"), CHEAPEST)
    assert (selection.price, selection.support_count) == (D("10.00"), 4)


def test_cheapest_supported_without_any_group_falls_back_to_the_median() -> None:
    selection = select_typical_price(_prices("20", "30", "40", "50"), CHEAPEST)
    assert (selection.price, selection.support_count, selection.supported) == (
        D("35.00"),
        1,
        False,
    )


def test_cheapest_supported_with_a_single_price() -> None:
    selection = select_typical_price(_prices("17.5"), CHEAPEST)
    assert (selection.price, selection.supported) == (D("17.50"), False)


def test_unknown_group_selection_is_rejected() -> None:
    with pytest.raises(TypeError, match="group_selection"):
        TypicalPriceParameters(D("0.50"), D("0.05"), D("0.50"), 3, "largest")  # type: ignore[arg-type]
