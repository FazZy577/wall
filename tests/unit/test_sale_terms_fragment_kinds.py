"""Typed classification of the fragments that describe a sale's contents."""

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import NamedTuple

import pytest

from domain.entities.candidate_classification import CandidateDisposition
from domain.entities.candidate_listing import CandidateListing
from domain.entities.game_valuation import GameValuation
from domain.entities.resale_economics import ResaleEconomicPolicy
from domain.entities.sale_terms import (
    BLOCKING_FRAGMENT_KINDS,
    PriceBasis,
    SaleFragment,
    SaleFragmentKind,
    SaleTerms,
    assess_sale_terms,
)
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

pytestmark = pytest.mark.unit

K = SaleFragmentKind
KNOWN_LIST = "GTA V\nRDR2"


class Case(NamedTuple):
    title: str
    description: str
    probe: str
    kind: SaleFragmentKind
    resolved: bool
    quantities: tuple[int, ...] | None = None
    declared_count: int | None = None
    unknown_extra_count: int = 0


def lot(probe: str, *, title: str = "Lote PS4", known: str = KNOWN_LIST) -> tuple[str, str, str]:
    return title, f"{known}\n{probe}", probe


CASES: dict[str, Case] = {
    # Noise: commercial, courtesy, delivery, location and neutral/positive condition.
    "noise-all-working-es": Case(*lot("Todos funcionan perfectamente"), K.NOISE, True),
    "noise-tested": Case(*lot("Probados"), K.NOISE, True),
    "noise-hand-delivery-location": Case(*lot("Entrega en mano en Madrid"), K.NOISE, True),
    "noise-wallapop-shipping": Case(*lot("Envío por Wallapop"), K.NOISE, True),
    "noise-perfect-condition": Case(*lot("Perfecto estado"), K.NOISE, True),
    "noise-like-new": Case(*lot("Como nuevo"), K.NOISE, True),
    "noise-repeated-gift": Case(*lot("Regalo de cumpleaños repetido"), K.NOISE, True),
    "noise-english-all-working": Case(*lot("all working"), K.NOISE, True),
    "noise-english-pick-up-only": Case(*lot("pick up only"), K.NOISE, True),
    "noise-uppercase-no-accents": Case(*lot("ENVIO POR WALLAPOP!!"), K.NOISE, True),
    # Declared counts.
    "count-two-videogames-matches": Case(
        *lot("Dos videojuegos completos"), K.COUNT_CLAIM, True, declared_count=2
    ),
    "count-lot-of-three-matches": Case(
        "Lote de 3 juegos PS4",
        "GTA V\nRDR2\nThe Last of Us Part II",
        "Lote de 3 juegos PS4",
        K.COUNT_CLAIM,
        True,
        declared_count=3,
    ),
    "count-five-declared-three-detected": Case(
        "Lote 5 juegos PS4",
        "GTA V\nRDR2\nThe Last of Us Part II",
        "Lote 5 juegos PS4",
        K.UNKNOWN_EXTRA,
        False,
        declared_count=5,
        unknown_extra_count=2,
    ),
    "count-three-declared-five-detected": Case(
        *lot("3 juegos", known="GTA V\nRDR2\nThe Last of Us Part II\nUncharted 4\nGod of War"),
        K.COUNT_CONFLICT,
        False,
        declared_count=3,
    ),
    # Unknown extra content (0 EUR in 1B-2; unresolved in 1B-1).
    "extra-and-others": Case(
        "Lote PS4",
        "GTA V, RDR2 y otros",
        "GTA V, RDR2 y otros",
        K.UNKNOWN_EXTRA,
        False,
        unknown_extra_count=1,
    ),
    "extra-etc": Case(*lot("etc"), K.UNKNOWN_EXTRA, False, unknown_extra_count=1),
    "extra-more-games": Case(*lot("Más juegos"), K.UNKNOWN_EXTRA, False, unknown_extra_count=1),
    "extra-uncatalogued-fifa": Case(*lot("FIFA 19"), K.UNKNOWN_EXTRA, False, unknown_extra_count=1),
    "extra-offline-listing": Case(
        *lot("offline game listing"), K.UNKNOWN_EXTRA, False, unknown_extra_count=1
    ),
    # A sequel that is not detected cannot borrow a known identity: it is extra content.
    "extra-undetected-sequel": Case(
        *lot("Red Dead Redemption 3", known="GTA V"), K.UNKNOWN_EXTRA, False, unknown_extra_count=1
    ),
    # Identity conflicts: residual text attached to a known name.
    "identity-numeral-after-name": Case(
        *lot("Elden Ring 2", title="Lote PS5", known="Astro Bot"), K.IDENTITY_CONFLICT, False
    ),
    "identity-premium-edition": Case(
        *lot("GTA V Premium Edition", known="RDR2"), K.IDENTITY_CONFLICT, False
    ),
    "identity-alias-is-not-conflict": Case(
        *lot("GTA 5", known="RDR2"), K.KNOWN_ITEM, True, quantities=(1, 1)
    ),
    # Exclusions touching the lot block; unrelated context is typed but harmless.
    "exclusion-of-included-game": Case(
        "Lote GTA V y RDR2 PS4", "No incluye el GTA", "No incluye el GTA", K.EXCLUSION, False
    ),
    "context-wanted-other-game": Case(*lot("Busco Zelda"), K.CONTEXT_REFERENCE, True),
    "context-trade": Case(*lot("Cambio por Mario Kart"), K.CONTEXT_REFERENCE, True),
    "context-also-selling": Case(*lot("También vendo mandos"), K.CONTEXT_REFERENCE, True),
    # Review regressions: partial references, '+'-only lots, product words, suffixes.
    "exclusion-abbreviation": Case(
        "Lote GTA V y RDR2 PS4", "No incluye el RDR", "No incluye el RDR", K.EXCLUSION, False
    ),
    "exclusion-suffix-abbreviation": Case(
        "Lote PS4",
        "GTA V y RDR2 (no incluye RDR)",
        "GTA V y RDR2 (no incluye RDR)",
        K.EXCLUSION,
        False,
    ),
    "exclusion-in-plus-only-lot": Case(
        "GTA V + RDR2 PS4", "No incluye el GTA", "No incluye el GTA", K.EXCLUSION, False
    ),
    "context-platform-word-is-not-a-reference": Case(
        *lot("Busco Zelda PS5", title="Lote PS5", known="Astro Bot\nElden Ring"),
        K.CONTEXT_REFERENCE,
        True,
    ),
    "identity-collection-word": Case(
        *lot("GTA V Collection", known="RDR2"), K.IDENTITY_CONFLICT, False
    ),
    "noise-other-product-in-suffix": Case(
        *lot("GTA V - también vendo mando roto", known="RDR2"), K.KNOWN_ITEM, True, (1, 1)
    ),
    # Condition risks.
    "risk-one-broken": Case(*lot("Uno no funciona"), K.CONDITION_RISK, False),
    "risk-no-disc": Case(*lot("Sin disco"), K.CONDITION_RISK, False),
    "risk-empty-box": Case(*lot("Caja vacía"), K.CONDITION_RISK, False),
    "risk-box-only": Case(*lot("Solo la caja"), K.CONDITION_RISK, False),
    "risk-scratched-known-game": Case(*lot("El GTA está rayado"), K.CONDITION_RISK, False),
    # Quantities.
    "quantity-x2": Case("Lote PS4", "GTA V x2\nRDR2", "GTA V x2", K.KNOWN_ITEM, True, (2, 1)),
    "quantity-two-copies": Case(
        "Lote PS4", "2 copias de GTA V\nRDR2", "2 copias de GTA V", K.KNOWN_ITEM, True, (2, 1)
    ),
    "quantity-two-copies-words": Case(
        "Lote PS4", "Dos copias de GTA V\nRDR2", "Dos copias de GTA V", K.KNOWN_ITEM, True, (2, 1)
    ),
    # Formats.
    "format-bullets": Case("Lote PS4", "• GTA V\n• RDR2", "• GTA V", K.KNOWN_ITEM, True, (1, 1)),
    "format-numbered": Case(
        "Lote PS4", "1. GTA V\n2. RDR2", "1. GTA V", K.KNOWN_ITEM, True, (1, 1)
    ),
    "format-plus": Case("Lote PS4", "GTA V + RDR2", "GTA V + RDR2", K.KNOWN_ITEM, True, (1, 1)),
    "format-comma": Case("Lote PS4", "GTA V, RDR2", "GTA V, RDR2", K.KNOWN_ITEM, True, (1, 1)),
    "format-slash": Case("Lote PS4", "GTA V / RDR2", "GTA V / RDR2", K.KNOWN_ITEM, True, (1, 1)),
    "format-heading": Case("PS4", "Lote PS4:\nGTA V\nRDR2", "Lote PS4:", K.NOISE, True, (1, 1)),
    "format-empty-description": Case(
        "Lote GTA V y RDR2 PS4", "", "Lote GTA V y RDR2 PS4", K.KNOWN_ITEM, True, (1, 1)
    ),
    # Regression fixtures from the integration suite (diagnosis 1A).
    "fixture-a-count-phrase": Case(
        "Lote GTA V y RDR2 PS4",
        "Dos videojuegos completos",
        "Dos videojuegos completos",
        K.COUNT_CLAIM,
        True,
        (1, 1),
        declared_count=2,
    ),
    "fixture-b-unknown-line": Case(
        "Lote GTA V RDR2 PS4",
        "offline game listing",
        "offline game listing",
        K.UNKNOWN_EXTRA,
        False,
        unknown_extra_count=1,
    ),
}


@pytest.fixture(scope="module")
def detector() -> FuzzyGameDetector:
    return FuzzyGameDetector(PackagedGameCatalog())


def assess(detector: FuzzyGameDetector, title: str, description: str, price: str = "30"):
    listing = CandidateListing("lot", title, description, Decimal(price), "EUR", "")
    games = tuple(detector.detect_games(ListingText(title, description)))
    return assess_sale_terms(listing, games)


def fragment_for(terms: SaleTerms, text: str) -> SaleFragment:
    matches = [fragment for fragment in terms.fragments if fragment.text == text]
    assert len(matches) == 1, [(fragment.text, fragment.kind) for fragment in terms.fragments]
    return matches[0]


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_fragment_kind_and_resolution(detector, case):
    terms = assess(detector, case.title, case.description)
    fragment = fragment_for(terms, case.probe)
    assert fragment.kind is case.kind
    assert terms.resolved is case.resolved
    assert terms.price_basis is PriceBasis.TOTAL
    if case.quantities is not None:
        assert terms.quantities == case.quantities
    assert fragment.declared_count == case.declared_count
    assert terms.unknown_extra_count == case.unknown_extra_count


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_resolution_is_derived_from_fragments(detector, case):
    terms = assess(detector, case.title, case.description)
    blocking = tuple(
        fragment for fragment in terms.fragments if fragment.kind in BLOCKING_FRAGMENT_KINDS
    )
    assert terms.blocking_fragments == blocking
    assert terms.unresolved_items == tuple(fragment.text for fragment in blocking)
    if blocking:
        assert not terms.content_resolved and not terms.resolved
    if terms.resolved:
        assert all(fragment.kind not in BLOCKING_FRAGMENT_KINDS for fragment in terms.fragments)


def test_blocking_kinds_are_exactly_the_unsafe_ones():
    unsafe = frozenset(
        {
            K.UNKNOWN_EXTRA,
            K.COUNT_CONFLICT,
            K.IDENTITY_CONFLICT,
            K.CONDITION_RISK,
            K.EXCLUSION,
        }
    )
    assert unsafe == BLOCKING_FRAGMENT_KINDS
    assert set(K) - BLOCKING_FRAGMENT_KINDS == {
        K.KNOWN_ITEM,
        K.NOISE,
        K.COUNT_CLAIM,
        K.CONTEXT_REFERENCE,
    }


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_assessment_is_deterministic(detector, case):
    first = assess(detector, case.title, case.description)
    assert all(assess(detector, case.title, case.description) == first for _ in range(3))


def test_known_fragment_references_its_games(detector):
    terms = assess(detector, "Lote PS4", "GTA V + RDR2")
    fragment = fragment_for(terms, "GTA V + RDR2")
    assert [game.canonical_name for game in fragment.games] == [
        "Grand Theft Auto V",
        "Red Dead Redemption 2",
    ]


def test_fragments_are_immutable_and_validated(detector):
    terms = assess(detector, "Lote PS4", KNOWN_LIST)
    with pytest.raises(FrozenInstanceError):
        terms.fragments[0].kind = K.NOISE
    with pytest.raises(ValueError):
        SaleFragment(" ", K.NOISE)
    with pytest.raises(ValueError):
        SaleTerms((1,), PriceBasis.TOTAL, True, (), [SaleFragment("GTA V", K.KNOWN_ITEM)])
    blocking = SaleFragment("Zyxqv", K.UNKNOWN_EXTRA, unknown_extra_count=1)
    derived = SaleTerms((1,), PriceBasis.TOTAL, True, (), (blocking,))
    assert derived.unresolved_items == ("Zyxqv",) and not derived.resolved
    with pytest.raises(ValueError):
        SaleTerms((1,), PriceBasis.TOTAL, True, ("Other text",), (blocking,))


def test_unit_price_and_amount_rules_are_unchanged(detector):
    per_unit = assess(detector, "Lote PS4", "GTA V\nRDR2\n15 euros cada uno")
    assert per_unit.price_basis is not PriceBasis.TOTAL and not per_unit.resolved
    mismatch = assess(detector, "Lote PS4", "GTA V + RDR2 por 25 euros")
    assert mismatch.price_basis is PriceBasis.UNRESOLVED and not mismatch.resolved
    free = assess(detector, "Lote PS4", KNOWN_LIST, price="0")
    assert free.price_basis is PriceBasis.UNRESOLVED and not free.resolved


def test_repeated_mentions_never_add_copies(detector):
    terms = assess(detector, "Lote PS4", "GTA V\nGTA V\nRDR2")
    assert terms.quantities == (1, 1) and terms.resolved


def _generous_valuation(game, quantity: int) -> GameValuation:
    estimate = MarketPriceEstimate(
        Decimal("100"),
        "EUR",
        0.9,
        ConfidenceLevel.HIGH,
        EstimationStrategy.MEDIAN,
        ReasonCode.NORMAL,
        20,
        0,
        0.0,
        Decimal("100"),
        Decimal("100"),
        Decimal("0"),
        Decimal("0"),
        0.0,
        game,
        datetime.now(UTC),
    )
    valuation = GameValuation.from_market_estimate(game, estimate)
    return valuation if quantity == 1 else replace(valuation, quantity=quantity)


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_pending_content_never_reaches_buy(detector, case):
    """Invariant of 1B-1: unresolved content cannot become a BUY, even with generous prices."""
    listing = CandidateListing("lot", case.title, case.description, Decimal("30"), "EUR", "")
    games = tuple(detector.detect_games(ListingText(case.title, case.description)))
    terms = assess_sale_terms(listing, games)
    disposition = RuleBasedCandidateEligibilityPolicy().classify(listing, games).disposition
    valuations = [
        _generous_valuation(game, quantity)
        for game, quantity in zip(games, terms.quantities, strict=True)
    ]
    analyzer = DefaultLotOpportunityAnalyzer(ResaleEconomicPolicy.neutral())
    recommendation = analyzer.analyze(listing, valuations, len(games)).recommendation
    if terms.resolved:
        assert recommendation is Recommendation.BUY
    else:
        assert recommendation is not Recommendation.BUY
        if terms.only_unknown_extras_pending:
            # 1B-2: only unidentified extras are pending: an eligible lot capped at MAYBE.
            assert disposition is CandidateDisposition.ELIGIBLE_LOT
            assert recommendation is Recommendation.MAYBE
        else:
            assert disposition not in {
                CandidateDisposition.ELIGIBLE_INDIVIDUAL,
                CandidateDisposition.ELIGIBLE_LOT,
            }
