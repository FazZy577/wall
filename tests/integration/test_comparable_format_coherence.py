"""C2.2: candidates and collected comparables share format interpretation."""

from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from domain.entities.candidate_classification import (
    CandidateClassificationReason,
    CandidateDisposition,
)
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, DetectionMethod, Platform
from domain.interfaces.comparable_filter import ComparableFilterInput
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.collectors.wallapop_price_collector import WallapopPriceCollector
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from infrastructure.filters.rule_based_comparable_filter import RuleBasedComparableFilter

pytestmark = pytest.mark.integration

PHYSICAL = (
    "El juego cuenta con caja y manual",
    "No incluye cuenta PSN",
    "Sin codigo de descarga",
    "Juego fisico completo",
    "No es un juego digital",
    "Juego fisico completo, sin codigos digitales",
    "Juego fisico completo. No vendo juegos digitales",
    "Ten en cuenta que está precintado",
    "Pago por transferencia a mi cuenta bancaria",
    "También vendo una cuenta PSN por separado",
    "No incluye código de activación",
    "Sin código de activación",
    "No activation code included",
    "Activation code not included",
    "Payment by transfer to my bank account",
    "No PSN account included",
    "Without an activation code",
    "PSN account sold separately",
    "Looking for a PSN account",
    "Tengo un codigo de seguimiento del envio",
    "Tracking code for shipping",
    "Download the manual from the publisher",
    "Compatible con PSN y Xbox Live",
    "No PSN code included",
)
DIGITAL = (
    "Juego digital, codigo de descarga",
    "Vendo código de descarga",
    "Download code",
    "Cuenta PSN",
    "Cuenta principal",
    "Cuenta secundaria",
    "Acceso al juego mediante una cuenta",
    "Sin códigos digitales, pero el juego es digital",
    "El juego cuenta con un código de descarga",
    "PSN account",
    "Account with the game",
    "Codigo de activacion PSN",
    "Activation code",
    "Download only",
    "Xbox Live account",
    "Steam account",
    "Solo descarga",
    "Digital code",
    "PSN code",
    "Codigo PSN",
    "Xbox Live key",
    "Activation code not included, but PSN account with the game",
    "No activation code included. Download only",
    "Sin código de activación, pero el juego es digital",
)


@pytest.fixture(scope="module")
def detector():
    return FuzzyGameDetector(PackagedGameCatalog())


@pytest.mark.parametrize("description,expected,in_title", [
    *((text, True, False) for text in PHYSICAL),
    *((text, False, False) for text in DIGITAL),
    *((text, False, True) for text in (
        "PSN account", "Account with the game", "Codigo de activacion PSN",
        "Activation code", "Download only",
    )),
])
def test_format_agrees_with_candidate_policy(detector, description, expected, in_title):
    target = detector.detect_games(ListingText("Elden Ring PS5", ""))[0]
    title = f"Elden Ring PS5. {description}" if in_title else "Elden Ring PS5"
    description = "" if in_title else description
    games = tuple(detector.detect_games(ListingText(title, description)))
    assert len(games) == 1
    assert games[0].release_identity == target.release_identity
    candidate = CandidateListing("format", title, description, Decimal("20"), "EUR", "")
    classification = RuleBasedCandidateEligibilityPolicy().classify(candidate, games)
    assert (classification.disposition is CandidateDisposition.ELIGIBLE_INDIVIDUAL) is expected
    if not expected:
        assert classification.reason is CandidateClassificationReason.UNSUPPORTED_FORMAT
    listing = ComparableFilterInput(title, description, Decimal("20"), detected_games=games)
    assert RuleBasedComparableFilter(detector).is_valid_comparable(target, listing) is expected


@pytest.mark.parametrize("title", [
    "Grand Theft Auto V PS4 (cuenta)", "GTA V PS4 (cuenta)", "Elden Ring PS5 (cuenta)",
])
def test_account_title_cannot_be_comparable(detector, title):
    target = detector.detect_games(ListingText(title.removesuffix(" (cuenta)"), ""))[0]
    assert not RuleBasedComparableFilter(detector).is_valid_comparable(
        target, ComparableFilterInput(title, price=Decimal("20")),
    )


def test_confirmed_code_vein_name_remains_physical():
    title = "Code Vein PS4"
    target = DetectedGame("Code Vein", "Code Vein", Platform.PS4, 1.0, DetectionMethod.EXACT_MATCH)
    assert RuleBasedComparableFilter().is_valid_comparable(
        target, ComparableFilterInput(
            title, "Juego físico completo", Decimal("20"), detected_games=(target,),
        ),
    )


@pytest.mark.asyncio
async def test_collector_keeps_physical_controls_and_discards_digital_products(detector):
    title = "Elden Ring PS5"
    target = detector.detect_games(ListingText(title, ""))[0]
    market = AsyncMock()
    market.search_listings.return_value = [
        {"id": str(index), "title": title, "description": description,
         "price": "20", "currency": "EUR"}
        for index, description in enumerate(PHYSICAL + DIGITAL)
    ]
    collector = WallapopPriceCollector(market, detector, RuleBasedComparableFilter(detector))
    result = await collector.collect_comparables(target, 40.4, -3.7)
    assert [item.description for item in result] == list(PHYSICAL)
    market.search_listings.assert_awaited_once_with(
        keywords=title, latitude=40.4, longitude=-3.7, max_results=100,
    )
