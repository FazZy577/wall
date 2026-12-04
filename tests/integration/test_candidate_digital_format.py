"""C2.1: seller format evidence precedes valuation of locally known games."""

from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from application.interfaces.candidate_search import SearchQuery
from application.interfaces.game_metadata import IGameMetadataProvider
from application.interfaces.search_orchestrator import SearchPlan
from domain.entities.candidate_classification import (
    CandidateClassificationReason,
    CandidateDisposition,
)
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, DetectionMethod, Platform
from domain.entities.game_record import MediaFormat
from domain.interfaces.arbitrage_opportunity_detector import Recommendation
from domain.interfaces.game_detector import ListingText
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from presentation.cli.composition import build_operational_runtime
from presentation.cli.config import MetadataConfig, PersistenceConfig
from tests.integration.test_cli_composition_pipeline import (
    _config,
    _OfflineMarketplaceSearch,
    _raw_listing,
)

pytestmark = pytest.mark.integration


def classify(title, description="", name="Elden Ring", platform=Platform.PS5):
    game = DetectedGame(name, name, platform, 1.0, DetectionMethod.EXACT_MATCH)
    listing = CandidateListing("format", title, description, Decimal("5"), "EUR", "")
    return RuleBasedCandidateEligibilityPolicy().classify(listing, (game,))


@pytest.mark.parametrize("signal", [
    "Juego digital", "Versión digital", "Código de descarga", "Clave de descarga",
    "Download code", "Cuenta de Elden Ring", "Cuenta PSN", "Cuenta principal",
    "Cuenta secundaria", "Vendo una cuenta", "Acceso mediante una cuenta",
    "Cuenta que permite acceder al juego",
    "Cuenta compartida", "Acceso al juego mediante una cuenta",
])
@pytest.mark.parametrize("in_title", [True, False])
def test_digital_product_signals_are_excluded_in_both_fields(signal, in_title):
    result = classify(f"Elden Ring PS5. {signal}" if in_title else "Elden Ring PS5",
                      "" if in_title else signal)
    assert result.disposition is CandidateDisposition.IGNORED
    assert result.reason is CandidateClassificationReason.UNSUPPORTED_FORMAT
    assert result.included_games == ()


@pytest.mark.parametrize("description", [
    "", "Juego físico completo", "Juego físico, no es digital", "No es un juego digital",
    "No incluye código de descarga", "Sin código de descarga", "Código de descarga no incluido",
    "No incluye cuenta PSN", "Busco otro juego digital", "Busco: otro juego digital",
    "También vendo otro juego digital por separado", "Cambio por otro juego digital",
    "Tengo un código de seguimiento del envío", "Ten en cuenta que está precintado",
    "Pago por transferencia a mi cuenta bancaria",
    "Acepto pago digital", "También vendo una cuenta PSN por separado",
    "Juego fisico completo, sin codigos digitales",
    "Juego fisico completo. No vendo juegos digitales",
    "El juego cuenta con caja y manual",
])
@pytest.mark.parametrize("in_title", [True, False])
def test_negated_or_contextual_format_does_not_exclude_physical_game(description, in_title):
    result = classify(f"Elden Ring PS5. {description}" if in_title else "Elden Ring PS5",
                      "" if in_title else description)
    assert result.disposition is CandidateDisposition.ELIGIBLE_INDIVIDUAL


@pytest.mark.parametrize("description", ["Incluye factura digital", "Otro juego digital no incluido"])
@pytest.mark.parametrize("in_title", [True, False])
def test_contextual_format_preserves_existing_unresolved_sale_terms(description, in_title):
    result = classify(f"Elden Ring PS5. {description}" if in_title else "Elden Ring PS5",
                      "" if in_title else description)
    assert result.disposition is CandidateDisposition.AMBIGUOUS
    assert result.reason is CandidateClassificationReason.UNRESOLVED_SALE_TERMS


@pytest.mark.parametrize("name,platform", [("Code Vein", Platform.PS4), ("Digital Devil Saga", Platform.PS2)])
def test_confirmed_name_is_not_format_evidence(name, platform):
    assert classify(f"{name} {platform.value}", name=name, platform=platform).disposition is CandidateDisposition.ELIGIBLE_INDIVIDUAL


@pytest.mark.parametrize("description", [
    "No es digital. Solo caja", "No es digital. Edición coleccionista",
    "No es digital. Incluye mando", "No es digital. Incluye consola",
])
def test_digital_negation_does_not_override_other_product_exclusions(description):
    assert classify("Elden Ring PS5", description).disposition not in {
        CandidateDisposition.ELIGIBLE_INDIVIDUAL, CandidateDisposition.ELIGIBLE_LOT,
    }


@pytest.mark.parametrize("description", [
    "No es digital. Incluye código de descarga", "No incluye cuenta PSN. Juego digital",
    "Juego físico y código de descarga", "No incluye código de descarga pero es digital",
    "Sin códigos digitales, pero el juego es digital",
    "El juego cuenta con un código de descarga",
])
def test_positive_format_evidence_is_not_erased_by_a_separate_negation(description):
    assert classify("Elden Ring PS5", description).reason is CandidateClassificationReason.UNSUPPORTED_FORMAT


@pytest.mark.asyncio
@pytest.mark.parametrize("metadata_enabled", [False, True])
@pytest.mark.parametrize("game_title,physical_title", [
    ("Elden Ring PS5", "Elden Ring PS5"),
    ("Grand Theft Auto V PS4", "Grand Theft Auto V PS4"),
    ("GTA V PS4", "Grand Theft Auto V PS4"),
    ("eldenring PS4", "Elden Ring PS4"),
])
@pytest.mark.parametrize("suffix,description,is_digital", [
    ("", "Juego digital, codigo de descarga", True),
    (" (cuenta)", "", True),
    ("", "Juego físico completo", False),
    ("", "Juego físico, no es digital", False),
    ("", "El juego cuenta con caja y manual", False),
    ("", "El juego cuenta con un código de descarga", True),
])
async def test_known_digital_candidate_never_reaches_valuation(tmp_path, monkeypatch, metadata_enabled, game_title, physical_title, suffix, description, is_digital):
    config = _config().model_copy(update={
        "metadata": MetadataConfig(enabled=metadata_enabled),
        "persistence": PersistenceConfig(enabled=True, database_path=tmp_path / "observations.sqlite3"),
    })
    provider = AsyncMock(spec=IGameMetadataProvider)
    provider.search.side_effect = AssertionError("A locally known game's format needs no IGDB request")
    monkeypatch.setattr("presentation.cli.composition.IgdbMetadataProvider", lambda *args: provider)
    title = game_title + suffix
    candidate = {**_raw_listing("candidate", title, "5"), "description": description}
    comparables = [_raw_listing(f"physical-{index}", physical_title, price)
                   for index, price in enumerate(("35", "36", "37", "38", "39") * 4)]
    market = _OfflineMarketplaceSearch({(title, 10): [candidate], (physical_title, 100): comparables})
    runtime = build_operational_runtime(config, market)
    orchestrator = runtime.search_orchestrator
    games = orchestrator.game_detector.detect_games(ListingText(title, description))
    assert len(games) == 1
    assert games[0].release_identity.media_format is MediaFormat.PHYSICAL
    scanner = orchestrator.opportunity_scanner
    spy = AsyncMock(wraps=scanner.scan_detected_multiple)
    monkeypatch.setattr(scanner, "scan_detected_multiple", spy)
    result = await orchestrator.execute(SearchPlan((SearchQuery(title, 40.4, -3.7, 10),)))
    provider.search.assert_not_awaited()
    assert result.routing_failures == result.query_failures == ()
    assert result.lot_results == ()
    if is_digital:
        spy.assert_not_awaited()
        assert result.individual_candidates == result.lot_candidates == 0
        assert result.individual_result is None
        assert result.ignored_candidates[0].reason is CandidateClassificationReason.UNSUPPORTED_FORMAT
        assert len(market.calls) == 1  # Candidate search only; no comparable queries.
    else:
        spy.assert_awaited_once()
        assert len(market.calls) == 2
        assert result.individual_result.successful == 1
        assert len(result.individual_result.opportunities) == 1
        assert result.individual_result.opportunities[0].recommendation is Recommendation.BUY
