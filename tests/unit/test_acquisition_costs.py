"""2B: real Wallapop acquisition costs (Protection + lot shipping) in the economics."""

import inspect
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

import pytest

from domain.entities.candidate_listing import CandidateListing
from domain.entities.game_valuation import GameValuation
from domain.entities.lot_opportunity import LotReasonCode
from domain.entities.resale_economics import (
    PROTECTION_CURRENCY,
    AcquisitionCostModel,
    AcquisitionMode,
    EconomicBreakdown,
    ResaleAbsoluteCosts,
    ResaleEconomicPolicy,
)
from domain.interfaces.arbitrage_opportunity_detector import ReasonCode, Recommendation
from domain.interfaces.game_detector import DetectedGame, DetectionMethod, Platform
from domain.interfaces.market_price_estimator import (
    ConfidenceLevel,
    EstimationStrategy,
    MarketPriceEstimate,
)
from domain.interfaces.market_price_estimator import ReasonCode as EstimateReasonCode
from domain.value_objects.buyer_protection import (
    WALLAPOP_BUYER_PROTECTION_2026_12,
    ProtectionUnavailableError,
)
from infrastructure.analyzers.default_lot_opportunity_analyzer import (
    DefaultLotOpportunityAnalyzer,
)
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.detectors.default_arbitrage_opportunity_detector import (
    DefaultArbitrageOpportunityDetector,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from tests.unit.test_lot_unknown_extras import analyze as analyze_extras
from tests.unit.test_lot_unknown_extras import classify, listing

pytestmark = pytest.mark.unit

D = Decimal
CENT = D("0.01")
EUR_LOT_PROFIT = {"EUR": D("15.00")}
SHIPPING_WITH_PROTECTION = AcquisitionCostModel(
    mode=AcquisitionMode.SHIPPING, protection=WALLAPOP_BUYER_PROTECTION_2026_12
)

# Real values decided with the user (2B): no seller fee, 0.50 envelope per game,
# calibrated Protection, 2.75 lot shipping, no extra overhead.
REAL_COSTS = ResaleAbsoluteCosts(D("1.50"), D("0.50"), D("0.00"), D("2.75"))
REAL_POLICY = ResaleEconomicPolicy(
    {"EUR": REAL_COSTS}, D("0.00"), D("0.05"), acquisition=SHIPPING_WITH_PROTECTION
)
# Values in the example TOMLs before 2B.
OLD_COSTS = {"EUR": ResaleAbsoluteCosts(D("1.50"), D("0.75"), D("2.00"))}
OLD_POLICY = ResaleEconomicPolicy(OLD_COSTS, D("0.10"), D("0.05"))


def _game(name: str) -> DetectedGame:
    return DetectedGame(
        canonical_name=name,
        matched_text=name.lower(),
        platform=Platform.PS4,
        confidence=1.0,
        detection_method=DetectionMethod.EXACT_MATCH,
    )


def _estimate(
    game: DetectedGame, price: str, confidence: float = 0.90, currency: str = "EUR"
) -> MarketPriceEstimate:
    amount = D(price)
    return MarketPriceEstimate(
        amount,
        currency,
        confidence,
        ConfidenceLevel.HIGH,
        EstimationStrategy.MEDIAN,
        EstimateReasonCode.NORMAL,
        25,
        0,
        0.0,
        amount,
        amount,
        D("0"),
        D("0"),
        0.0,
        game,
        datetime.now(UTC),
    )


def _valuations(*prices: str) -> list[GameValuation]:
    games = [_game(f"Game {index}") for index in range(len(prices))]
    return [
        GameValuation.from_market_estimate(game, _estimate(game, price))
        for game, price in zip(games, prices, strict=True)
    ]


def _lot(price: str) -> CandidateListing:
    return CandidateListing("lot", "Lot", "", D(price), "EUR", "https://test/lot")


def _analyze_lot(policy: ResaleEconomicPolicy, price: str, *values: str, **thresholds):
    analyzer = DefaultLotOpportunityAnalyzer(policy, EUR_LOT_PROFIT, **thresholds)
    valuations = _valuations(*values)
    return analyzer.analyze(_lot(price), valuations, len(valuations))


def _detect(policy: ResaleEconomicPolicy, price: str, market: str, confidence: float = 0.90):
    game = _game("Grand Theft Auto V")
    item = CandidateListing("single", "GTA V PS4", "", D(price), "EUR", "https://test/single")
    return DefaultArbitrageOpportunityDetector(policy).detect(
        item, _estimate(game, market, confidence)
    )


def _pct(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Oracles calculated by hand (2B prompt)
# ---------------------------------------------------------------------------


def test_oracle_with_real_costs_is_exact_and_buy() -> None:
    opportunity = _analyze_lot(REAL_POLICY, "30.00", "20", "25", "15")
    breakdown = opportunity.economic_breakdown

    assert breakdown.expected_sale_revenue == D("55.50")
    assert breakdown.selling_fees == D("0")
    assert breakdown.fixed_selling_costs == D("1.50")
    assert breakdown.safety_buffer == D("2.775")
    assert breakdown.protection_fee == D("2.94")
    assert breakdown.acquisition_shipping_cost == D("2.75")
    assert breakdown.acquisition_overhead == D("0.00")
    assert breakdown.total_acquisition_cost == D("35.69")
    assert breakdown.net_profit == D("15.535")
    assert breakdown.protection_available is True
    assert _pct(breakdown.net_profit_margin_percentage) == D("27.99")
    assert _pct(breakdown.net_roi_percentage) == D("43.53")
    assert (opportunity.recommendation, opportunity.reason) == (
        Recommendation.BUY,
        LotReasonCode.UNDERVALUED_LOT,
    )


def test_oracle_with_old_costs_is_exact_and_maybe() -> None:
    opportunity = _analyze_lot(OLD_POLICY, "30.00", "20", "25", "15")
    breakdown = opportunity.economic_breakdown

    assert breakdown.selling_fees == D("5.55")
    assert breakdown.fixed_selling_costs == D("2.25")
    assert breakdown.total_acquisition_cost == D("32.00")
    assert breakdown.protection_fee == D("0")
    assert breakdown.acquisition_shipping_cost == D("0")
    assert breakdown.net_profit == D("12.925")
    assert _pct(breakdown.net_profit_margin_percentage) == D("23.29")
    assert (opportunity.recommendation, opportunity.reason) == (
        Recommendation.MAYBE,
        LotReasonCode.FAIR_VALUE_LOT,
    )


def test_break_even_still_zeroes_the_profit_with_the_new_acquisition_cost() -> None:
    breakdown = REAL_POLICY.calculate([D("20"), D("25"), D("15")], D("30.00"), "EUR")
    revenue = breakdown.break_even_sale_revenue
    # Revenue that pays buffer, fixed selling costs and the full purchase (with Protection).
    assert revenue == (D("35.69") + D("1.50")) / (1 - D("0.05"))
    assert revenue * (1 - D("0.05")) - D("1.50") - breakdown.total_acquisition_cost == 0


# ---------------------------------------------------------------------------
# Neutral defaults: no acquisition model means exactly today's numbers
# ---------------------------------------------------------------------------

NEUTRALITY_CASES = [
    ("12.0", ["30"]),
    ("40.0", ["15.0", "20.0", "10.0"]),
    ("1", ["0.5", "0.75"]),
    ("2600", ["5000", "10"]),
    ("0", ["10", "20"]),
    ("33.333", ["12.345", "50"]),
]
NEUTRAL_VARIANTS = [
    ResaleEconomicPolicy(OLD_COSTS, D("0.10"), D("0.05"), acquisition=AcquisitionCostModel()),
    ResaleEconomicPolicy(
        OLD_COSTS,
        D("0.10"),
        D("0.05"),
        acquisition=AcquisitionCostModel(mode=AcquisitionMode.IN_PERSON),
    ),
    ResaleEconomicPolicy(
        {"EUR": ResaleAbsoluteCosts(D("1.50"), D("0.75"), D("2.00"), D("0"))},
        D("0.10"),
        D("0.05"),
    ),
]


@pytest.mark.parametrize(
    ("price", "values"), NEUTRALITY_CASES, ids=[c[0] for c in NEUTRALITY_CASES]
)
def test_default_policy_breakdown_is_identical_to_before(price: str, values: list[str]) -> None:
    before = OLD_POLICY.calculate([D(v) for v in values], D(price), "EUR")
    for policy in NEUTRAL_VARIANTS:
        after = policy.calculate([D(v) for v in values], D(price), "EUR")
        assert after == before
        # Same Decimal representation, not only the same value (reports print it).
        assert str(after.total_acquisition_cost) == str(before.total_acquisition_cost)
        assert (after.protection_fee, after.acquisition_shipping_cost) == (D("0"), D("0"))
        assert after.protection_available is True


@pytest.mark.parametrize(
    "values", [["20", "25", "15"], ["100", "100"], ["5", "5", "5"], ["1", "2"]]
)
def test_default_lot_and_individual_decisions_are_identical_to_before(values: list[str]) -> None:
    for policy in NEUTRAL_VARIANTS:
        lots = [_analyze_lot(p, "30.00", *values) for p in (OLD_POLICY, policy)]
        assert lots[0].economic_breakdown == lots[1].economic_breakdown
        assert (lots[0].recommendation, lots[0].reason, lots[0].opportunity_score) == (
            lots[1].recommendation,
            lots[1].reason,
            lots[1].opportunity_score,
        )
        singles = [_detect(p, "12.00", values[0]) for p in (OLD_POLICY, policy)]
        assert singles[0].economic_breakdown == singles[1].economic_breakdown
        assert (singles[0].recommendation, singles[0].reason, singles[0].opportunity_score) == (
            singles[1].recommendation,
            singles[1].reason,
            singles[1].opportunity_score,
        )


def test_breakdown_new_fields_are_additive_with_neutral_defaults() -> None:
    names = list(inspect.signature(EconomicBreakdown).parameters)
    assert names[:15] == [
        "reference_market_value",
        "expected_item_sale_prices",
        "expected_sale_revenue",
        "quick_sale_discount_total",
        "selling_fees",
        "fixed_selling_costs",
        "safety_buffer",
        "acquisition_price",
        "acquisition_overhead",
        "total_acquisition_cost",
        "net_expected_proceeds",
        "net_profit",
        "break_even_sale_revenue",
        "item_count",
        "currency",
    ]
    assert names[15:] == ["protection_fee", "acquisition_shipping_cost", "protection_available"]
    cost_names = list(inspect.signature(ResaleAbsoluteCosts).parameters)
    assert cost_names == [
        "quick_sale_discount_per_item",
        "fixed_selling_cost_per_item",
        "acquisition_overhead",
        "acquisition_shipping_cost",
    ]


def test_default_lot_thresholds_are_the_previous_constants() -> None:
    analyzer = DefaultLotOpportunityAnalyzer(ResaleEconomicPolicy.neutral())
    assert analyzer.min_net_profit_margin_percent == D("25.0")
    assert analyzer.min_aggregate_confidence_score == 0.50


# ---------------------------------------------------------------------------
# Same acquisition model for the individual and the lot route
# ---------------------------------------------------------------------------

PROTECTION_PRICES = [
    ("13.00", "1.69"),
    ("13.01", "1.66"),
    ("657.01", "50.00"),
    ("30.005", "2.94"),
]


@pytest.mark.parametrize(("price", "fee"), PROTECTION_PRICES, ids=[p for p, _ in PROTECTION_PRICES])
def test_protection_tiers_reach_the_individual_route(price: str, fee: str) -> None:
    breakdown = _detect(REAL_POLICY, price, "900").economic_breakdown
    assert breakdown.protection_fee == D(fee)
    assert breakdown.acquisition_shipping_cost == D("2.75")
    assert breakdown.total_acquisition_cost == D(price) + D(fee) + D("2.75")


@pytest.mark.parametrize(("price", "fee"), PROTECTION_PRICES, ids=[p for p, _ in PROTECTION_PRICES])
def test_protection_tiers_reach_the_lot_route(price: str, fee: str) -> None:
    breakdown = _analyze_lot(REAL_POLICY, price, "900", "900").economic_breakdown
    assert breakdown.protection_fee == D(fee)
    assert breakdown.total_acquisition_cost == D(price) + D(fee) + D("2.75")


def test_in_person_mode_has_neither_protection_nor_shipping() -> None:
    in_person = ResaleEconomicPolicy(
        {"EUR": REAL_COSTS},
        D("0.00"),
        D("0.05"),
        acquisition=AcquisitionCostModel(mode=AcquisitionMode.IN_PERSON),
    )
    breakdown = in_person.calculate([D("20"), D("25"), D("15")], D("30.00"), "EUR")
    assert (breakdown.protection_fee, breakdown.acquisition_shipping_cost) == (D("0"), D("0"))
    assert breakdown.total_acquisition_cost == D("30.00")


def test_protection_is_only_charged_in_eur() -> None:
    assert PROTECTION_CURRENCY == "EUR"
    policy = ResaleEconomicPolicy(
        {"EUR": REAL_COSTS, "USD": REAL_COSTS},
        D("0.00"),
        D("0.05"),
        acquisition=SHIPPING_WITH_PROTECTION,
    )
    usd = policy.calculate([D("20"), D("25"), D("15")], D("30.00"), "USD")
    assert usd.protection_fee == D("0")
    assert usd.acquisition_shipping_cost == D("2.75")  # shipping is per currency, like overhead
    assert usd.total_acquisition_cost == D("32.75")
    # A USD price above the EUR tariff limit is never "unavailable": no tariff applies.
    assert policy.calculate([D("5000")], D("3000"), "USD").protection_available is True


def test_policy_raises_protection_unavailable_above_the_last_tier() -> None:
    with pytest.raises(ProtectionUnavailableError):
        REAL_POLICY.calculate([D("5000")], D("2500.01"), "EUR")
    assert REAL_POLICY.calculate([D("5000")], D("2500.00"), "EUR").protection_fee == D("50.00")


def test_informative_breakdown_without_protection_is_flagged() -> None:
    breakdown = REAL_POLICY.calculate_without_protection([D("5000")], D("2600"), "EUR")
    assert breakdown.protection_available is False
    assert breakdown.protection_fee == D("0")
    assert breakdown.acquisition_shipping_cost == D("2.75")
    assert breakdown.total_acquisition_cost == D("2602.75")


def test_individual_above_last_tier_is_skip_with_new_reason_without_raising() -> None:
    opportunity = _detect(REAL_POLICY, "2600", "9000")
    assert opportunity.recommendation is Recommendation.SKIP
    assert opportunity.reason is ReasonCode.PROTECTION_UNAVAILABLE
    assert opportunity.opportunity_score == 0.0
    assert opportunity.economic_breakdown.protection_available is False
    assert opportunity.economic_breakdown.protection_fee == D("0")


def test_lot_above_last_tier_is_skip_with_new_reason_without_raising() -> None:
    opportunity = _analyze_lot(REAL_POLICY, "2500.01", "3000", "3000")
    assert opportunity.recommendation is Recommendation.SKIP
    assert opportunity.reason is LotReasonCode.PROTECTION_UNAVAILABLE
    assert opportunity.opportunity_score == 0.0
    assert opportunity.economic_breakdown.protection_available is False
    assert opportunity.economic_breakdown.protection_fee == D("0")


def test_zero_price_listing_has_no_protection_and_keeps_its_invalid_price_reason() -> None:
    opportunity = _analyze_lot(REAL_POLICY, "0", "20", "25")
    assert opportunity.economic_breakdown.protection_fee == D("0")
    assert opportunity.economic_breakdown.protection_available is True
    assert opportunity.reason is LotReasonCode.INVALID_LOT_PRICE
    assert _detect(REAL_POLICY, "0", "20").reason is ReasonCode.INVALID_LISTING_PRICE


# ---------------------------------------------------------------------------
# Configurable lot thresholds (the MAYBE cap is not one of them)
# ---------------------------------------------------------------------------


def test_lot_margin_threshold_is_applied() -> None:
    stricter = _analyze_lot(
        REAL_POLICY, "30.00", "20", "25", "15", min_net_profit_margin_percent=D("30")
    )
    assert (stricter.recommendation, stricter.reason) == (
        Recommendation.MAYBE,
        LotReasonCode.FAIR_VALUE_LOT,
    )


def test_lot_confidence_threshold_is_applied() -> None:
    stricter = _analyze_lot(
        REAL_POLICY, "30.00", "20", "25", "15", min_aggregate_confidence_score=0.95
    )
    assert (stricter.recommendation, stricter.reason) == (
        Recommendation.SKIP,
        LotReasonCode.LOW_AGGREGATE_CONFIDENCE,
    )


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"min_net_profit_margin_percent": 25.0}, TypeError),
        ({"min_net_profit_margin_percent": D("-1")}, ValueError),
        ({"min_aggregate_confidence_score": 1.5}, ValueError),
        ({"min_aggregate_confidence_score": True}, TypeError),
        ({"min_aggregate_confidence_score": "0.5"}, TypeError),
    ],
    ids=[
        "float-margin",
        "negative-margin",
        "confidence-above-one",
        "bool-confidence",
        "str-confidence",
    ],
)
def test_lot_thresholds_are_validated(arguments: dict[str, object], error: type[Exception]) -> None:
    with pytest.raises(error):
        DefaultLotOpportunityAnalyzer(ResaleEconomicPolicy.neutral(), **arguments)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Edge cases (edge-case-generator)
# ---------------------------------------------------------------------------


def test_one_euro_lot_pays_more_protection_than_its_price() -> None:
    opportunity = _analyze_lot(REAL_POLICY, "1.00", "5", "5")
    breakdown = opportunity.economic_breakdown
    assert breakdown.protection_fee == D("1.69")
    assert breakdown.total_acquisition_cost == D("5.44")
    assert breakdown.net_profit == D("0.21")
    assert (opportunity.recommendation, opportunity.reason) == (
        Recommendation.MAYBE,
        LotReasonCode.FAIR_VALUE_LOT,
    )


def test_price_with_three_decimals_keeps_full_precision_in_the_purchase_cost() -> None:
    breakdown = _analyze_lot(REAL_POLICY, "30.005", "20", "25", "15").economic_breakdown
    assert breakdown.protection_fee == D("2.94")
    assert breakdown.total_acquisition_cost == D("35.695")


def test_protection_larger_than_the_profit_turns_the_lot_into_skip() -> None:
    shipping_only = ResaleEconomicPolicy(
        {"EUR": REAL_COSTS}, D("0.00"), D("0.05"), acquisition=AcquisitionCostModel()
    )
    before = _analyze_lot(shipping_only, "100.00", "40", "40", "40")
    after = _analyze_lot(REAL_POLICY, "100.00", "40", "40", "40")
    assert before.economic_breakdown.net_profit == D("5.475")
    assert after.economic_breakdown.protection_fee == D("8.19")
    assert after.economic_breakdown.net_profit == D("-2.715")
    assert (after.recommendation, after.reason) == (
        Recommendation.SKIP,
        LotReasonCode.OVERPRICED_LOT,
    )


def test_zero_expected_revenue_after_discount_does_not_divide_by_zero() -> None:
    opportunity = _analyze_lot(REAL_POLICY, "5.00", "1", "1", "1")
    breakdown = opportunity.economic_breakdown
    assert breakdown.expected_sale_revenue == D("0")
    assert breakdown.net_profit_margin_percentage == D("0")
    assert breakdown.total_acquisition_cost == D("9.44")
    assert breakdown.net_profit == D("-10.94")
    assert (opportunity.recommendation, opportunity.reason) == (
        Recommendation.SKIP,
        LotReasonCode.OVERPRICED_LOT,
    )


@pytest.fixture(scope="module")
def game_detector() -> FuzzyGameDetector:
    return FuzzyGameDetector(PackagedGameCatalog())


def test_unknown_extras_cap_still_applies_with_real_costs(game_detector: FuzzyGameDetector) -> None:
    item = listing("Lote PS4", "GTA V\nRDR2\nFIFA 19", price="30")
    opportunity = analyze_extras(item, classify(game_detector, item), "100", REAL_POLICY)
    assert opportunity.recommendation is Recommendation.MAYBE
    assert opportunity.reason is LotReasonCode.UNKNOWN_CONTENT_CAPPED
    assert opportunity.buy_blocked_by_unknown_content is True
    assert opportunity.economic_breakdown.protection_fee == D("2.94")
    assert opportunity.economic_breakdown.acquisition_shipping_cost == D("2.75")


def test_unknown_extras_above_last_tier_is_skip_and_not_buy_blocked(
    game_detector: FuzzyGameDetector,
) -> None:
    item = listing("Lote PS4", "GTA V\nRDR2\nFIFA 19", price="2600")
    opportunity = analyze_extras(item, classify(game_detector, item), "5000", REAL_POLICY)
    assert opportunity.recommendation is Recommendation.SKIP
    assert opportunity.reason is LotReasonCode.PROTECTION_UNAVAILABLE
    assert opportunity.buy_blocked_by_unknown_content is False
    assert opportunity.opportunity_score == 0.0


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"protection": "table"}, TypeError),
        ({"mode": "shipping"}, TypeError),
        (
            {"mode": AcquisitionMode.IN_PERSON, "protection": WALLAPOP_BUYER_PROTECTION_2026_12},
            ValueError,
        ),
    ],
    ids=["protection-not-a-table", "mode-not-enum", "in-person-with-protection"],
)
def test_acquisition_cost_model_is_validated(
    arguments: dict[str, object], error: type[Exception]
) -> None:
    with pytest.raises(error):
        AcquisitionCostModel(**arguments)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("shipping", "error"),
    [(2.75, TypeError), (D("-1"), ValueError), (D("NaN"), ValueError)],
    ids=["float", "negative", "nan"],
)
def test_per_currency_shipping_cost_is_validated(shipping: object, error: type[Exception]) -> None:
    with pytest.raises(error):
        ResaleAbsoluteCosts(D("1"), D("1"), D("1"), shipping)  # type: ignore[arg-type]


def test_policy_rejects_a_non_model_acquisition() -> None:
    with pytest.raises(TypeError):
        ResaleEconomicPolicy(OLD_COSTS, D("0"), D("0"), acquisition=object())  # type: ignore[arg-type]
