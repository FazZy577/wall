"""7-1: the user's pricing rule ("undercut_cheapest"), pure domain.

User rule (review sheet 7-1, 2026-12-13): "miro el mas barato; si esta solo y por
debajo del resto es una ganga puntual y no me fio, miro el siguiente; me pongo a
ese precio, o 0,50 por debajo si hay 3 o mas a ese precio".

Anchor set: the clean comparables minus those that state a condition risk (no
box, cartridge only...). Anchor: the second cheapest price of that set (the
lowest P with at least 2 comparables at <= P), so a cheapest price that is alone
is ignored. n_anchor: comparables within the tie tolerance of the anchor.
hypothesis is not installed: the property uses a seeded pseudo-random generator.
"""

import random
from decimal import Decimal

import pytest

from domain.value_objects.undercut_price import (
    DEFAULT_UNDERCUT_PRICE_PARAMETERS,
    SMALL_SAMPLE_CONFIDENCE_CAP,
    UNDERCUT_MIN_SAMPLE,
    AnchorCandidate,
    UndercutDecision,
    UndercutPriceParameters,
    select_undercut_price,
    states_condition_risk,
    undercut_confidence,
)

pytestmark = pytest.mark.unit

D = Decimal
K3 = UndercutPriceParameters(
    low_junk_ratio=D("0.50"), many_listings=3, undercut_step=D("0.50"), tie_tolerance=D("0.10")
)
FLOOR = D("0.01")


def _select(
    *prices: str,
    excluded: tuple[str, ...] = (),
    floor: Decimal = FLOOR,
    parameters: UndercutPriceParameters = K3,
):
    candidates = [AnchorCandidate(D(price)) for price in prices]
    candidates += [AnchorCandidate(D(price), excluded=True) for price in excluded]
    return select_undercut_price(candidates, floor, parameters)


# --- the rule ------------------------------------------------------------------


def test_cheapest_shared_with_few_listings_is_matched() -> None:
    selection = _select("10", "10", "12", "15")
    assert selection.anchor == D("10")
    assert selection.anchor_count == 2
    assert selection.decision is UndercutDecision.MATCH
    assert selection.price == D("10.00")
    assert selection.cheapest_ignored is False


def test_three_listings_at_the_anchor_price_undercut_by_the_step() -> None:
    selection = _select("15", "15", "15", "18", "20")
    assert selection.anchor_count == 3
    assert selection.decision is UndercutDecision.UNDERCUT
    assert selection.price == D("14.50")


def test_a_cheapest_price_that_is_alone_is_ignored() -> None:
    # GTA V PS4 in P-2: 1 at 10, 2 at 12 -> the user ignores the 10.
    selection = _select("10", "12", "12", "13", "14", "15")
    assert selection.cheapest == D("10")
    assert selection.cheapest_ignored is True
    assert selection.anchor == D("12")
    assert selection.anchor_count == 2
    assert selection.price == D("12.00")


def test_tie_tolerance_counts_29_99_and_30_as_the_same_price() -> None:
    selection = _select("29.99", "30", "30", "34")
    assert selection.anchor == D("30")
    assert selection.cheapest_ignored is False  # 29.99 is within 0.10 of 30
    assert selection.anchor_count == 3
    assert selection.price == D("29.50")


def test_tie_tolerance_zero_counts_only_the_exact_price() -> None:
    exact = UndercutPriceParameters(
        low_junk_ratio=D("0.50"), many_listings=3, undercut_step=D("0.50"), tie_tolerance=D("0")
    )
    selection = _select("29.99", "30", "30", "34", parameters=exact)
    assert selection.anchor_count == 2
    assert selection.cheapest_ignored is True
    assert selection.price == D("30.00")


def test_anchor_count_does_not_include_the_ignored_cheapest() -> None:
    selection = _select("10", "12", "12", "12.50")
    assert selection.anchor_count == 2  # "a ese precio": only listings at the anchor price
    assert selection.price == D("12.00")


def test_many_listings_threshold_is_configurable() -> None:
    k2 = UndercutPriceParameters(
        low_junk_ratio=D("0.50"), many_listings=2, undercut_step=D("0.50"), tie_tolerance=D("0.10")
    )
    assert _select("10", "10", "12", parameters=k2).price == D("9.50")
    assert _select("10", "10", "12").price == D("10.00")


def test_undercut_step_is_configurable() -> None:
    step = UndercutPriceParameters(
        low_junk_ratio=D("0.50"), many_listings=3, undercut_step=D("1.00"), tie_tolerance=D("0.10")
    )
    assert _select("5", "5", "5", parameters=step).price == D("4.00")


def test_input_order_does_not_matter() -> None:
    assert _select("15", "12", "10", "12").price == _select("10", "12", "12", "15").price


# --- condition risk: out of the anchor set ----------------------------------------


def test_comparables_stating_no_box_are_left_out_of_the_anchor_set() -> None:
    # Pokemon Sword in P-2: 20 (with box), 20 (cartridge without case), 22.50, ...
    selection = _select("20", "22.50", "24", "24.90", excluded=("20",))
    assert selection.excluded_count == 1
    assert selection.anchor_set_size == 4
    assert selection.cheapest_ignored is True
    assert selection.anchor == D("22.50")
    assert selection.price == D("22.50")


def test_all_candidates_excluded_falls_back_to_every_candidate() -> None:
    selection = _select(excluded=("8", "9", "9", "9"))
    assert selection.fallback is True
    assert selection.small_sample is True
    assert selection.anchor == D("9")
    assert selection.price == D("8.50")


# --- small samples ------------------------------------------------------------------


def test_a_single_comparable_is_used_with_a_fallback_flag() -> None:
    selection = _select("20")
    assert selection.fallback is True
    assert selection.small_sample is True
    assert selection.anchor == D("20")
    assert selection.anchor_count == 1
    assert selection.price == D("20.00")


def test_fewer_than_the_minimum_sample_is_small_without_fallback() -> None:
    assert UNDERCUT_MIN_SAMPLE == 4
    three = _select("10", "11", "12")
    assert three.small_sample is True
    assert three.fallback is False
    four = _select("10", "11", "12", "13")
    assert four.small_sample is False


def test_empty_candidates_are_rejected() -> None:
    with pytest.raises(ValueError, match="at least one"):
        select_undercut_price([], FLOOR, K3)


# --- floor ---------------------------------------------------------------------------


def test_undercut_never_goes_below_the_floor() -> None:
    selection = _select("3", "3", "3", "5", floor=D("2.75"))
    assert selection.decision is UndercutDecision.UNDERCUT
    assert selection.price == D("2.75")


def test_undercut_never_goes_below_one_cent() -> None:
    assert _select("0.20", "0.20", "0.20").price == D("0.01")


def test_a_floor_above_the_anchor_never_raises_the_price() -> None:
    assert _select("3", "3", "3", floor=D("4")).price == D("3.00")


# --- parameters ----------------------------------------------------------------


def test_default_parameters_are_the_user_rule() -> None:
    assert (
        UndercutPriceParameters(
            low_junk_ratio=D("0.50"),
            many_listings=3,
            undercut_step=D("0.50"),
            tie_tolerance=D("0.10"),
        )
        == DEFAULT_UNDERCUT_PRICE_PARAMETERS
    )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("many_listings", 1, "many_listings"),
        ("many_listings", True, "many_listings"),
        ("undercut_step", D("0"), "undercut_step"),
        ("undercut_step", D("-0.50"), "undercut_step"),
        ("undercut_step", 0.5, "undercut_step"),
        ("tie_tolerance", D("-0.01"), "tie_tolerance"),
        ("tie_tolerance", D("NaN"), "tie_tolerance"),
        ("low_junk_ratio", D("1"), "low_junk_ratio"),
        ("low_junk_ratio", D("0"), "low_junk_ratio"),
    ],
)
def test_invalid_parameters_are_rejected(field: str, value: object, message: str) -> None:
    values: dict[str, object] = {
        "low_junk_ratio": D("0.50"),
        "many_listings": 3,
        "undercut_step": D("0.50"),
        "tie_tolerance": D("0.10"),
    }
    values[field] = value
    with pytest.raises((TypeError, ValueError), match=message):
        UndercutPriceParameters(**values)  # type: ignore[arg-type]


def test_floor_must_be_a_finite_non_negative_decimal() -> None:
    with pytest.raises((TypeError, ValueError), match="floor"):
        select_undercut_price([AnchorCandidate(D("5"))], D("-1"), K3)
    with pytest.raises((TypeError, ValueError), match="floor"):
        select_undercut_price([AnchorCandidate(D("5"))], 1.0, K3)  # type: ignore[arg-type]


# --- property: never above the anchor, never above the second cheapest ------------


def test_property_price_never_exceeds_the_second_cheapest_of_the_anchor_set() -> None:
    rng = random.Random(71)
    for _ in range(3000):
        size = rng.randint(1, 12)
        prices = [
            D(
                rng.choice(
                    [
                        "0.50",
                        "1",
                        "2.99",
                        "3",
                        "5",
                        "9.99",
                        "10",
                        "10.05",
                        "12",
                        "15",
                        "29.99",
                        "30",
                        "45",
                    ]
                )
            )
            for _ in range(size)
        ]
        excluded = [rng.random() < 0.2 for _ in prices]
        candidates = [AnchorCandidate(p, x) for p, x in zip(prices, excluded, strict=True)]
        floor = D(rng.choice(["0", "0.01", "1", "2.50", "8"]))
        parameters = UndercutPriceParameters(
            low_junk_ratio=D("0.50"),
            many_listings=rng.randint(2, 5),
            undercut_step=D(rng.choice(["0.10", "0.50", "1"])),
            tie_tolerance=D(rng.choice(["0", "0.01", "0.10"])),
        )
        selection = select_undercut_price(candidates, floor, parameters)
        pool = sorted(c.price for c in candidates if not c.excluded) or sorted(prices)
        second_cheapest = pool[1] if len(pool) >= 2 else pool[0]
        assert selection.price <= selection.anchor <= second_cheapest
        assert selection.price >= min(selection.anchor, max(floor, D("0.01")))
        assert selection.price == selection.price.quantize(D("0.01"))
        if selection.decision is UndercutDecision.MATCH:
            assert selection.price == selection.anchor.quantize(D("0.01"))


# --- confidence --------------------------------------------------------------------


def test_confidence_drops_with_the_distance_between_anchor_and_median() -> None:
    selection = _select("12", "12", "13", "14", "15", "15", "15")
    assert undercut_confidence(0.80, selection, D("15")) == pytest.approx(0.64)  # 0.80 x (1 - 0.2)
    assert undercut_confidence(0.80, selection, D("12")) == pytest.approx(0.80)


def test_confidence_is_capped_for_a_small_sample() -> None:
    assert SMALL_SAMPLE_CONFIDENCE_CAP < 0.30  # below LOW: VERY_LOW
    small = _select("10", "10", "11")
    assert undercut_confidence(0.90, small, D("10")) == SMALL_SAMPLE_CONFIDENCE_CAP
    fallback = _select("10")
    assert undercut_confidence(0.95, fallback, D("10")) == SMALL_SAMPLE_CONFIDENCE_CAP
    assert undercut_confidence(0.10, small, D("10")) == pytest.approx(0.10)


def test_confidence_with_an_anchor_above_the_median_is_not_raised() -> None:
    selection = _select("10", "20", "30", "40")
    assert undercut_confidence(0.50, selection, D("15")) == pytest.approx(0.50)


# --- condition risk text (domain, same lexicon as the comparable filter) ----------


@pytest.mark.parametrize(
    ("title", "description"),
    [
        ("Nintendo Switch Pokemon Espada", "Cartucho sin carcasa"),
        ("Pokemon Sword", "Funciona perfecto, no tiene caja."),
        ("Juego Switch", "Solo el cartucho"),
        ("Juego PS4", "Sin caja ni manual"),
        ("Juego PS4", "No incluye la caja"),
        ("Juego", "El disco esta rayado"),
        ("Mario Kart", "Sin estuche, solo cartucho"),
    ],
)
def test_condition_risk_is_stated(title: str, description: str) -> None:
    assert states_condition_risk(title, description) is True


@pytest.mark.parametrize(
    ("title", "description"),
    [
        ("Splatoon 3 (Nintendo Switch)", "Formato fisico con su caja original."),
        ("FIFA 21 Legacy Edition", "Formato tarjeta de juego ENVIO EN 24H-48H O EN MANO!"),
        ("Minecraft", "Cartucho original con etiqueta nuevo."),
        ("Juego", "Sin usar, sin estrenar"),
        ("Juego", "Caja y cartucho en excelente estado"),
        ("", ""),
    ],
)
def test_no_condition_risk(title: str, description: str) -> None:
    assert states_condition_risk(title, description) is False
