"""C4.1: preserve unresolved list entries before any lot valuation."""

from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest

from application.interfaces.candidate_search import SearchQuery
from application.interfaces.detected_candidate import DetectedCandidate
from application.interfaces.game_metadata import IGameMetadataProvider
from application.interfaces.search_orchestrator import CandidateRoutingRecord, SearchPlan
from application.use_cases.default_lot_opportunity_scanner import DefaultLotOpportunityScanner
from domain.entities.candidate_classification import (
    CandidateClassification,
    CandidateClassificationReason,
    CandidateDisposition,
)
from domain.entities.candidate_listing import CandidateListing
from domain.entities.lot_opportunity import LotReasonCode
from domain.entities.sale_terms import PriceBasis, SaleTerms, assess_sale_terms
from domain.interfaces.arbitrage_opportunity_detector import Recommendation
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from presentation.cli.composition import build_operational_runtime
from presentation.cli.config import MetadataConfig, PersistenceConfig
from tests.integration.test_cli_composition_pipeline import (
    _config,
    _OfflineMarketplaceSearch,
    _raw_listing,
)

pytestmark = pytest.mark.integration

REVIEW_CASES = (
    ("Lote Zyxqv Odyssey IX PS5", "Astro Bot\nElden Ring", "Lote Zyxqv Odyssey IX PS5"),
    ("Lote PS5", "Astro Bot\nElden Ring\nZyxqv Odyssey IX - no incluye caja",
     "Zyxqv Odyssey IX - no incluye caja"),
    ("Lote PS5", "Astro Bot\nElden Ring 2", "Elden Ring 2"),
)
# 1B-2: pending entries that still block (identity conflicts). The rest of the
# pending entries above are unidentified extras, valued at 0 EUR and capped at MAYBE.
BLOCKING_PENDING = frozenset({"Elden Ring 2"})


@pytest.fixture(scope="module")
def detector():
    return FuzzyGameDetector(PackagedGameCatalog())


def candidate(description, title="Lote PS5"):
    return CandidateListing("lot", title, description, Decimal("5"), "EUR", "")


@pytest.mark.parametrize("position", [0, 1, 2])
@pytest.mark.parametrize("style", ["plain", "bullet", "numbered"])
@pytest.mark.parametrize("heading", [False, True])
def test_unknown_list_entry_is_preserved(detector, position, style, heading):
    lines = ["Astro Bot", "Elden Ring"]
    lines.insert(position, "Zyxqv Odyssey IX")
    if style == "bullet":
        lines = [f"• {line}" for line in lines]
    elif style == "numbered":
        lines = [f"{index}. {line}" for index, line in enumerate(lines, 1)]
    original = lines[position]
    item = candidate("\n".join((["Lote PS5:"] if heading else []) + lines), "PS5" if heading else "Lote PS5")
    games = tuple(detector.detect_games(ListingText(item.title, item.description)))
    assert {game.canonical_name for game in games} == {"Astro Bot", "Elden Ring"}
    terms = assess_sale_terms(item, games)
    assert terms.unresolved_items == (original,)
    assert not terms.content_resolved and not terms.resolved
    classification = RuleBasedCandidateEligibilityPolicy().classify(item, games)
    # 1B-2: an unidentified entry next to two known games is an extra (0 EUR,
    # capped at MAYBE), still preserved verbatim, never blocking content.
    assert classification.disposition is CandidateDisposition.ELIGIBLE_LOT
    assert classification.reason is CandidateClassificationReason.ELIGIBLE_MULTI_GAME_LOT
    assert classification.unresolved_items == ()
    assert classification.unknown_extras == (original,)
    assert classification.unknown_extra_count == 1


@pytest.mark.parametrize("description", [
    "Astro Bot\nElden Ring Nightreign",
    "Astro Bot + Elden Ring + Zyxqv Odyssey IX",
])
def test_partial_names_and_plus_lists_keep_original_evidence(detector, description):
    item = candidate(description)
    games = tuple(detector.detect_games(ListingText(item.title, item.description)))
    terms = assess_sale_terms(item, games)
    assert not terms.resolved
    assert terms.unresolved_items == (description.splitlines()[-1],)


@pytest.mark.parametrize("extra", [
    "", "Busco Zyxqv Odyssey IX", "No incluye Zyxqv Odyssey IX",
    "También vendo Zyxqv Odyssey IX", "Compatible con Zyxqv Odyssey IX",
    "En buen estado\nEnvío incluido",
])
def test_known_list_ignores_context_and_commercial_lines(detector, extra):
    item = candidate(f"Astro Bot\nElden Ring\n{extra}")
    games = tuple(detector.detect_games(ListingText(item.title, item.description)))
    terms = assess_sale_terms(item, games)
    assert terms.unresolved_items == ()
    assert terms.resolved and terms.quantities == (1, 1)
    assert RuleBasedCandidateEligibilityPolicy().classify(item, games).disposition is CandidateDisposition.ELIGIBLE_LOT


def test_aliases_counts_and_repeated_mentions(detector):
    item = candidate("2 copias de GTA V\nRDR2\nGTA V", "Lote PS4")
    games = tuple(detector.detect_games(ListingText(item.title, item.description)))
    terms = assess_sale_terms(item, games)
    assert terms.resolved and terms.unresolved_items == ()
    assert dict(zip((game.canonical_name for game in games), terms.quantities, strict=True)) == {
        "Grand Theft Auto V": 2, "Red Dead Redemption 2": 1,
    }


def test_evidence_contract_is_immutable_and_backwards_compatible():
    assert SaleTerms((1,), PriceBasis.TOTAL, True).resolved
    terms = SaleTerms((1,), PriceBasis.TOTAL, True, ("Original Text IX",))
    assert not terms.content_resolved and not terms.resolved
    with pytest.raises(FrozenInstanceError):
        terms.unresolved_items = ()
    with pytest.raises(ValueError):
        SaleTerms((1,), PriceBasis.TOTAL, True, ["mutable"])


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("case", [
    ("Lote PS5", "Astro Bot\nElden Ring", None),
    ("Lote PS5", "Astro Bot\nElden Ring\nZyxqv Odyssey IX", "Zyxqv Odyssey IX"),
    *REVIEW_CASES,
])
async def test_runtime_blocks_unknown_content_before_valuation(tmp_path, monkeypatch, enabled, case):
    config = _config().model_copy(update={
        "metadata": MetadataConfig(enabled=enabled),
        "persistence": PersistenceConfig(enabled=True, database_path=tmp_path / "lot.sqlite3"),
    })
    provider = AsyncMock(spec=IGameMetadataProvider)
    monkeypatch.setattr("presentation.cli.composition.IgdbMetadataProvider", lambda *args: provider)
    title, description, pending = case
    item = candidate(description, title)
    responses = {("lots", 10): [{**_raw_listing("lot", item.title, "5"), "description": item.description}]}
    for title in ("Astro Bot PS5", "Elden Ring PS5"):
        responses[(title, 100)] = [_raw_listing(f"{title}-{index}", title, str(35 + index % 5)) for index in range(20)]
    market = _OfflineMarketplaceSearch(responses)
    orchestrator = build_operational_runtime(config, market).search_orchestrator
    scanner = orchestrator.lot_opportunity_scanner
    spy = AsyncMock(wraps=scanner.scan_detected_lot)
    monkeypatch.setattr(scanner, "scan_detected_lot", spy)
    games = tuple(orchestrator.game_detector.detect_games(ListingText(item.title, item.description)))
    terms = assess_sale_terms(item, games)
    assert terms.unresolved_items == ((pending,) if pending else ())
    assert terms.content_resolved is (pending is None)
    assert terms.resolved is (pending is None)
    classification = RuleBasedCandidateEligibilityPolicy().classify(item, games)
    blocking = pending in BLOCKING_PENDING
    if blocking:
        assert classification.disposition is CandidateDisposition.AMBIGUOUS
        assert classification.reason is CandidateClassificationReason.UNRESOLVED_SALE_TERMS
        assert classification.unresolved_items == (pending,)
    elif pending:
        # 1B-2: unidentified extras next to two known games no longer block.
        assert classification.disposition is CandidateDisposition.ELIGIBLE_LOT
        assert classification.unresolved_items == ()
        assert classification.unknown_extras == (pending,)
    result = await orchestrator.execute(SearchPlan((SearchQuery("lots", 40.4, -3.7, 10),)))
    # 3A-3a: three unbulleted list lines in a lot are an item list, so with metadata
    # on, the unknown line is LOOKED UP as a title candidate. The mocked answer is
    # unusable, so nothing is learned and the lot keeps the reading asserted below.
    if enabled and description == "Astro Bot\nElden Ring\nZyxqv Odyssey IX":
        assert [call.args[0] for call in provider.search.await_args_list] == ["zyxqv odyssey ix"]
    else:
        provider.search.assert_not_awaited()
    assert result.individual_result is None
    if blocking:
        spy.assert_not_awaited()
        assert result.lot_results == ()
        assert result.ambiguous_candidates[0].reason is CandidateClassificationReason.UNRESOLVED_SALE_TERMS
        assert result.ambiguous_candidates[0].unresolved_items == (pending,)
        assert [(call.keywords, call.max_results) for call in market.calls] == [("lots", 10)]
    elif pending:
        # Known games are valued; the extra is worth 0 EUR and caps the lot at MAYBE.
        spy.assert_awaited_once()
        lot = result.lot_results[0]
        assert lot.opportunity.recommendation is Recommendation.MAYBE
        assert lot.opportunity.reason is LotReasonCode.UNKNOWN_CONTENT_CAPPED
        assert lot.opportunity.buy_blocked_by_unknown_content
        assert lot.unresolved_items == () and lot.unknown_extras == (pending,)
        assert not lot.content_resolved and lot.valuation_complete and not lot.is_complete
        assert lot.total_detected_games == 2
        assert {call.keywords for call in market.calls[1:]} == {"Astro Bot PS5", "Elden Ring PS5"}
    else:
        spy.assert_awaited_once()
        assert result.lot_results[0].opportunity.recommendation is Recommendation.BUY
        assert result.lot_results[0].content_resolved
        assert result.lot_results[0].valuation_complete
        assert result.lot_results[0].is_complete
        assert result.lot_results[0].total_detected_games == 2
        assert result.lot_results[0].unresolved_items == ()
        assert {call.keywords for call in market.calls[1:]} == {"Astro Bot PS5", "Elden Ring PS5"}


@pytest.mark.asyncio
@pytest.mark.parametrize("snapshot", [False, True])
@pytest.mark.parametrize("case", [
    ("Lote PS5", "Astro Bot\nElden Ring\nZyxqv Odyssey IX", "Zyxqv Odyssey IX"),
    *REVIEW_CASES,
])
async def test_direct_scanner_cannot_bypass_pending_content(detector, snapshot, case):
    title, description, pending = case
    item = candidate(description, title)
    collector = AsyncMock()
    analyzer = Mock()
    scanner = DefaultLotOpportunityScanner(detector, collector, Mock(), Mock(), Mock(), Mock(), analyzer)
    if snapshot:
        games = tuple(detector.detect_games(ListingText(item.title, item.description)))
        result = await scanner.scan_detected_lot(DetectedCandidate(item, games, (1, 1)))
    else:
        result = await scanner.scan_lot(item)
    assert result.game_valuations == []
    assert not result.content_resolved and not result.valuation_complete and not result.is_complete
    assert result.total_detected_games == 2
    covered = replace(result, successfully_valued_games=2)
    assert covered.valuation_complete and not covered.is_complete
    with pytest.raises(ValueError, match="complete lot"):
        replace(covered, is_complete=True)
    if pending in BLOCKING_PENDING:
        assert result.opportunity is None
        assert result.unresolved_items == (pending,)
        assert result.analysis_failure is None and result.failures == []
        collector.collect_comparables.assert_not_called()
        analyzer.analyze.assert_not_called()
    else:
        # 1B-2: an extra reaches valuation of the known games only; it is never
        # counted as an unvalued game (the mock collector finds no comparables).
        assert result.unresolved_items == ()
        assert result.unknown_extras == (pending,) and result.unknown_extra_count == 1
        assert collector.collect_comparables.await_count == 2
        assert {failure.game.canonical_name for failure in result.failures} == {
            "Astro Bot", "Elden Ring",
        }


@pytest.mark.parametrize("entry", ["2 copias de GTA V", "GTA V x2", "2x GTA V"])
def test_explicit_quantity_syntax_remains_resolved(detector, entry):
    item = candidate(f"{entry}\nRDR2", "Lote PS4")
    games = tuple(detector.detect_games(ListingText(item.title, item.description)))
    terms = assess_sale_terms(item, games)
    assert terms.resolved and terms.unresolved_items == ()
    assert dict(zip((game.canonical_name for game in games), terms.quantities, strict=True)) == {
        "Grand Theft Auto V": 2, "Red Dead Redemption 2": 1,
    }


def test_feature_negation_does_not_change_known_item_identity(detector):
    item = candidate("Astro Bot\nElden Ring - no incluye caja")
    games = tuple(detector.detect_games(ListingText(item.title, item.description)))
    terms = assess_sale_terms(item, games)
    assert terms.resolved and terms.unresolved_items == ()


def test_pending_classification_and_routing_contracts(detector):
    item = candidate("Astro Bot\nElden Ring")
    games = tuple(detector.detect_games(ListingText(item.title, item.description)))
    pending = ("Original fragment IX",)
    for disposition, reason, included in (
        (CandidateDisposition.ELIGIBLE_INDIVIDUAL, CandidateClassificationReason.ELIGIBLE_SINGLE_GAME, games[:1]),
        (CandidateDisposition.ELIGIBLE_LOT, CandidateClassificationReason.ELIGIBLE_MULTI_GAME_LOT, games),
    ):
        with pytest.raises(ValueError, match="Eligible classifications"):
            CandidateClassification(disposition, reason, included, unresolved_items=pending)
    classification = CandidateClassification(
        CandidateDisposition.AMBIGUOUS, CandidateClassificationReason.UNRESOLVED_SALE_TERMS,
        (), unresolved_items=pending,
    )
    record = CandidateRoutingRecord(item.listing_id, item.title, classification.disposition,
                                    classification.reason, classification.unresolved_items)
    assert record.unresolved_items is classification.unresolved_items is pending
    for value in (classification, record):
        with pytest.raises(FrozenInstanceError):
            value.unresolved_items = ()
        with pytest.raises(ValueError):
            replace(value, unresolved_items=["mutable"])


@pytest.mark.asyncio
async def test_valuation_failure_is_distinct_from_unresolved_content(detector):
    item = candidate("Astro Bot\nElden Ring")
    collector = AsyncMock()
    collector.collect_comparables.side_effect = RuntimeError("offline valuation failure")
    analyzer = Mock()
    analyzer.analyze.return_value = None
    scanner = DefaultLotOpportunityScanner(detector, collector, Mock(), Mock(), Mock(), Mock(), analyzer)
    result = await scanner.scan_lot(item)
    assert result.content_resolved and result.unresolved_items == ()
    assert not result.valuation_complete and not result.is_complete
    assert result.total_detected_games == result.failed_games == 2
    assert len(result.failures) == 2 and result.successfully_valued_games == 0
    with pytest.raises(ValueError, match="complete lot"):
        replace(result, is_complete=True)
