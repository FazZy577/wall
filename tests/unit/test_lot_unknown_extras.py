"""1B-2: unknown extra content in a lot is worth 0 EUR and caps the decision at MAYBE."""

import inspect
from dataclasses import fields, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final
from unittest.mock import AsyncMock, Mock

import pytest

import domain.entities.lot_opportunity as lot_opportunity_module
from application.interfaces.detected_candidate import DetectedCandidate
from application.use_cases.default_lot_opportunity_scanner import DefaultLotOpportunityScanner
from domain.entities.candidate_classification import (
    CandidateClassification,
    CandidateClassificationReason,
    CandidateDisposition,
)
from domain.entities.candidate_listing import CandidateListing
from domain.entities.game_valuation import GameValuation
from domain.entities.lot_opportunity import (
    UNKNOWN_CONTENT_RECOMMENDATION_CAP,
    LotReasonCode,
)
from domain.entities.resale_economics import ResaleAbsoluteCosts, ResaleEconomicPolicy
from domain.entities.sale_terms import assess_sale_terms
from domain.interfaces.arbitrage_opportunity_detector import Recommendation
from domain.interfaces.game_detector import ListingText
from domain.interfaces.market_price_estimator import (
    ConfidenceLevel,
    EstimationStrategy,
    MarketPriceEstimate,
    ReasonCode,
)
from infrastructure.analyzers.default_lot_opportunity_analyzer import (
    DefaultLotOpportunityAnalyzer,
)
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from presentation.cli.config import EconomicsConfig

pytestmark = pytest.mark.unit

KNOWN = "GTA V\nRDR2"
LOTS = {
    "no-extras": ("Lote PS4", KNOWN),
    "listed-extras": ("Lote PS4", f"{KNOWN}\nFIFA 19"),
    "declared-count-extras": ("Lote 4 juegos PS4", KNOWN),
}
# Per-game market value with a 30 EUR lot and neutral costs.
PROFIT_LEVELS = {"above-buy": "100", "between-maybe-and-buy": "18", "not-profitable": "10"}
EXPECTED = {
    ("no-extras", "above-buy"): (Recommendation.BUY, LotReasonCode.UNDERVALUED_LOT, False),
    ("no-extras", "between-maybe-and-buy"): (
        Recommendation.MAYBE,
        LotReasonCode.FAIR_VALUE_LOT,
        False,
    ),
    ("no-extras", "not-profitable"): (Recommendation.SKIP, LotReasonCode.OVERPRICED_LOT, False),
}
for _extras in ("listed-extras", "declared-count-extras"):
    EXPECTED[(_extras, "above-buy")] = (
        Recommendation.MAYBE,
        LotReasonCode.UNKNOWN_CONTENT_CAPPED,
        True,
    )
    EXPECTED[(_extras, "between-maybe-and-buy")] = (
        Recommendation.MAYBE,
        LotReasonCode.UNKNOWN_CONTENT_CAPPED,
        False,
    )
    EXPECTED[(_extras, "not-profitable")] = (
        Recommendation.SKIP,
        LotReasonCode.OVERPRICED_LOT,
        False,
    )


@pytest.fixture(scope="module")
def detector() -> FuzzyGameDetector:
    return FuzzyGameDetector(PackagedGameCatalog())


def listing(title: str, description: str, price: str = "30") -> CandidateListing:
    return CandidateListing("lot", title, description, Decimal(price), "EUR", "")


def valuation(game, value: str, quantity: int = 1) -> GameValuation:
    amount = Decimal(value)
    estimate = MarketPriceEstimate(
        amount,
        "EUR",
        0.9,
        ConfidenceLevel.HIGH,
        EstimationStrategy.MEDIAN,
        ReasonCode.NORMAL,
        20,
        0,
        0.0,
        amount,
        amount,
        Decimal("0"),
        Decimal("0"),
        0.0,
        game,
        datetime.now(UTC),
    )
    result = GameValuation.from_market_estimate(game, estimate)
    return result if quantity == 1 else replace(result, quantity=quantity)


def classify(detector, item: CandidateListing) -> CandidateClassification:
    games = tuple(detector.detect_games(ListingText(item.title, item.description)))
    return RuleBasedCandidateEligibilityPolicy().classify(item, games)


def analyze(item, classification, value, policy=None):
    analyzer = DefaultLotOpportunityAnalyzer(policy or ResaleEconomicPolicy.neutral())
    valuations = [
        valuation(game, value, quantity)
        for game, quantity in zip(
            classification.included_games, classification.quantities, strict=True
        )
    ]
    return analyzer.analyze(item, valuations, len(classification.included_games))


@pytest.mark.parametrize("lot_id", LOTS)
@pytest.mark.parametrize("level", PROFIT_LEVELS)
def test_decision_matrix(detector, lot_id, level):
    item = listing(*LOTS[lot_id])
    classification = classify(detector, item)
    assert classification.disposition is CandidateDisposition.ELIGIBLE_LOT
    assert [game.canonical_name for game in classification.included_games] == [
        "Grand Theft Auto V",
        "Red Dead Redemption 2",
    ]
    opportunity = analyze(item, classification, PROFIT_LEVELS[level])
    recommendation, reason, buy_blocked = EXPECTED[(lot_id, level)]
    assert opportunity.recommendation is recommendation
    assert opportunity.reason is reason
    assert opportunity.buy_blocked_by_unknown_content is buy_blocked
    assert (opportunity.unknown_extra_count > 0) is (lot_id != "no-extras")


def test_policy_keeps_extras_separate_from_blocking_items(detector):
    listed = classify(detector, listing(*LOTS["listed-extras"]))
    assert listed.unresolved_items == ()
    assert listed.unknown_extras == ("FIFA 19",)
    assert listed.unknown_extra_count == 1
    declared = classify(detector, listing(*LOTS["declared-count-extras"]))
    assert declared.unknown_extras == ("Lote 4 juegos PS4",)
    assert declared.unknown_extra_count == 2
    clean = classify(detector, listing(*LOTS["no-extras"]))
    assert clean.unknown_extras == () and clean.unknown_extra_count == 0


@pytest.mark.parametrize("extras", [1, 2, 3, 5])
@pytest.mark.parametrize("style", ["listed", "declared"])
def test_huge_values_never_reach_buy_with_extras(detector, extras, style):
    if style == "listed":
        names = "\n".join(f"Zyxqv Quorlak {index}" for index in range(1, extras + 1))
        item = listing("Lote PS4", f"{KNOWN}\n{names}")
    else:
        item = listing(f"Lote {2 + extras} juegos PS4", KNOWN)
    classification = classify(detector, item)
    assert classification.disposition is CandidateDisposition.ELIGIBLE_LOT
    assert classification.unknown_extra_count == extras
    opportunity = analyze(item, classification, "1000")
    assert opportunity.recommendation is not Recommendation.BUY
    assert opportunity.recommendation is UNKNOWN_CONTENT_RECOMMENDATION_CAP
    assert opportunity.buy_blocked_by_unknown_content


def test_extras_add_no_revenue_and_no_selling_costs(detector):
    policy = ResaleEconomicPolicy(
        {"EUR": ResaleAbsoluteCosts(Decimal("1.50"), Decimal("0.75"), Decimal("2.00"))},
        Decimal("0.10"),
        Decimal("0.05"),
    )
    item = listing(*LOTS["listed-extras"])
    classification = classify(detector, item)
    analyzer = DefaultLotOpportunityAnalyzer(policy)
    gta, rdr2 = classification.included_games
    opportunity = analyzer.analyze(item, [valuation(gta, "20"), valuation(rdr2, "25")], 2)
    breakdown = opportunity.economic_breakdown
    assert breakdown.item_count == 2
    assert breakdown.reference_market_value == Decimal("45")
    assert breakdown.expected_sale_revenue == Decimal("42.00")
    assert breakdown.selling_fees == Decimal("4.2000")
    assert breakdown.fixed_selling_costs == Decimal("1.50")
    assert breakdown.safety_buffer == Decimal("2.1000")
    assert breakdown.total_acquisition_cost == Decimal("32.00")
    assert breakdown.net_profit == Decimal("2.2000")


@pytest.mark.asyncio
async def test_extras_do_not_trigger_the_incomplete_lot_route(detector):
    item = listing(*LOTS["listed-extras"])
    classification = classify(detector, item)
    scanner = DefaultLotOpportunityScanner(
        detector,
        Mock(),
        Mock(),
        Mock(),
        Mock(),
        Mock(),
        DefaultLotOpportunityAnalyzer(ResaleEconomicPolicy.neutral()),
    )
    scanner._value_game = AsyncMock(side_effect=lambda game, *_: (valuation(game, "100"), None))
    result = await scanner.scan_detected_lot(
        DetectedCandidate(item, classification.included_games, classification.quantities)
    )
    assert result.failures == [] and result.analysis_failure is None
    assert result.total_detected_games == 2 and result.successfully_valued_games == 2
    assert result.valuation_complete
    assert result.unresolved_items == ()
    assert result.unknown_extras == ("FIFA 19",) and result.unknown_extra_count == 1
    assert result.opportunity is not None
    assert result.opportunity.reason is LotReasonCode.UNKNOWN_CONTENT_CAPPED
    assert result.opportunity.reason is not LotReasonCode.INCOMPLETE_VALUATION
    assert scanner._value_game.await_count == 2


BLOCKING = {
    "exclusion": ("Lote GTA V y RDR2 PS4", "No incluye el GTA\nFIFA 19"),
    "condition-risk": ("Lote PS4", f"{KNOWN}\nFIFA 19\nUno no funciona"),
    "identity-conflict": ("Lote PS5", "Astro Bot\nElden Ring 2\nFIFA 19"),
    "count-conflict": ("Lote 1 juegos PS4", KNOWN),
    # Uncertain number of copies is a quantity conflict, not extra content.
    "uncertain-copies": ("Lote GTA V + RDR2 PS4", "Varias copias disponibles"),
}


@pytest.mark.parametrize("case", BLOCKING.values(), ids=BLOCKING.keys())
def test_other_blocking_kinds_stay_ambiguous(detector, case):
    classification = classify(detector, listing(*case))
    assert classification.disposition is CandidateDisposition.AMBIGUOUS
    assert classification.reason is CandidateClassificationReason.UNRESOLVED_SALE_TERMS
    assert classification.unknown_extras == ()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", BLOCKING.values(), ids=BLOCKING.keys())
async def test_other_blocking_kinds_never_reach_valuation(detector, case):
    collector = AsyncMock()
    analyzer = Mock()
    scanner = DefaultLotOpportunityScanner(
        detector, collector, Mock(), Mock(), Mock(), Mock(), analyzer
    )
    result = await scanner.scan_lot(listing(*case))
    assert result.opportunity is None and result.game_valuations == []
    collector.collect_comparables.assert_not_called()
    analyzer.analyze.assert_not_called()


def test_single_known_game_with_extras_is_unchanged(detector):
    item = listing("Lote PS4", "GTA V\nFIFA 19")
    classification = classify(detector, item)
    assert classification.disposition is CandidateDisposition.AMBIGUOUS
    assert classification.reason is CandidateClassificationReason.UNRESOLVED_SALE_TERMS
    assert classification.unresolved_items == ("FIFA 19",)
    assert classification.unknown_extras == ()


def test_classification_contract_for_extras(detector):
    games = classify(detector, listing(*LOTS["no-extras"])).included_games
    lot = (CandidateDisposition.ELIGIBLE_LOT, CandidateClassificationReason.ELIGIBLE_MULTI_GAME_LOT)
    accepted = CandidateClassification(
        *lot, games, unknown_extras=("FIFA 19",), unknown_extra_count=1
    )
    assert accepted.unknown_extras == ("FIFA 19",)
    with pytest.raises(ValueError, match="Eligible classifications"):
        CandidateClassification(*lot, games, unresolved_items=("FIFA 19",))
    with pytest.raises(ValueError, match="unknown extras"):
        CandidateClassification(
            CandidateDisposition.ELIGIBLE_INDIVIDUAL,
            CandidateClassificationReason.ELIGIBLE_SINGLE_GAME,
            games[:1],
            unknown_extras=("FIFA 19",),
            unknown_extra_count=1,
        )
    with pytest.raises(ValueError, match="unknown extras"):
        CandidateClassification(*lot, games, unknown_extras=("FIFA 19",), unknown_extra_count=0)
    with pytest.raises(ValueError, match="unknown extras"):
        CandidateClassification(*lot, games, unknown_extras=["FIFA 19"], unknown_extra_count=1)


def test_lot_opportunity_rejects_buy_with_extras_by_any_path(detector):
    item = listing(*LOTS["listed-extras"])
    classification = classify(detector, item)
    opportunity = analyze(item, classification, "100")
    assert opportunity.recommendation is Recommendation.MAYBE
    with pytest.raises(ValueError, match="unknown content"):
        replace(opportunity, recommendation=Recommendation.BUY)
    with pytest.raises(ValueError, match="unknown content"):
        opportunity.recommendation = Recommendation.BUY
    with pytest.raises(ValueError, match="unknown content"):
        replace(opportunity, unknown_extra_count=0)  # capped reason without extras
    clean = analyze(
        listing(*LOTS["no-extras"]), classify(detector, listing(*LOTS["no-extras"])), "100"
    )
    with pytest.raises(ValueError, match="unknown content"):
        replace(clean, unknown_extras=("FIFA 19",), unknown_extra_count=1)  # BUY with extras


def test_analyzer_reads_extras_from_the_listing_itself(detector):
    """A caller cannot hide extras: the analyzer derives them from the listing text."""
    item = listing(*LOTS["listed-extras"])
    gta, rdr2 = classify(detector, listing(*LOTS["no-extras"])).included_games
    opportunity = DefaultLotOpportunityAnalyzer(ResaleEconomicPolicy.neutral()).analyze(
        item,
        [valuation(gta, "100"), valuation(rdr2, "100")],
        2,
    )
    assert opportunity.recommendation is Recommendation.MAYBE
    assert opportunity.unknown_extras == ("FIFA 19",)


def test_cap_is_fixed_in_code_and_not_configurable():
    # The cap is a Final domain constant; no constructor option can reach it.
    assert UNKNOWN_CONTENT_RECOMMENDATION_CAP is Recommendation.MAYBE
    assert inspect.get_annotations(lot_opportunity_module)[
        "UNKNOWN_CONTENT_RECOMMENDATION_CAP"
    ] is Final
    parameters = set(inspect.signature(DefaultLotOpportunityAnalyzer).parameters)
    assert not {
        name for name in parameters if "cap" in name or "unknown" in name or "extra" in name
    }
    config_fields = (
        {field.name for field in fields(EconomicsConfig)}
        if hasattr(EconomicsConfig, "__dataclass_fields__")
        else set(EconomicsConfig.model_fields)
    )
    assert not {name for name in config_fields if "unknown" in name or "cap" in name}


def test_sale_terms_expose_only_unknown_extras_pending(detector):
    item = listing(*LOTS["listed-extras"])
    games = tuple(detector.detect_games(ListingText(item.title, item.description)))
    terms = assess_sale_terms(item, games)
    assert not terms.resolved
    assert terms.only_unknown_extras_pending
    assert terms.unknown_extras == ("FIFA 19",)
    blocked = listing(*BLOCKING["condition-risk"])
    blocked_games = tuple(detector.detect_games(ListingText(blocked.title, blocked.description)))
    assert not assess_sale_terms(blocked, blocked_games).only_unknown_extras_pending


def test_incomplete_valuation_is_unchanged_and_never_reads_as_extras(detector):
    """Out of scope in 1B-2: a known game without comparables keeps the old route."""
    item = listing("Lote PS4", "GTA V\nRDR2\nThe Last of Us Part II")
    classification = classify(detector, item)
    gta, rdr2, _tlou = classification.included_games
    opportunity = DefaultLotOpportunityAnalyzer(ResaleEconomicPolicy.neutral()).analyze(
        item, [valuation(gta, "100"), valuation(rdr2, "100")], 3
    )
    assert opportunity.recommendation is Recommendation.SKIP
    assert opportunity.reason is LotReasonCode.UNRESOLVED_SALE_TERMS
    assert opportunity.unknown_extras == () and opportunity.unknown_extra_count == 0
