"""C3.1: unresolved candidate subtitles cannot borrow an older game's prices."""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from application.interfaces.candidate_search import SearchQuery
from application.interfaces.game_metadata import (
    GameMetadata,
    IGameMetadataProvider,
    MetadataUnavailable,
)
from application.interfaces.search_orchestrator import SearchPlan
from domain.entities.candidate_classification import CandidateClassificationReason
from domain.entities.detected_game import Platform
from domain.interfaces.arbitrage_opportunity_detector import Recommendation
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from infrastructure.matching.platform_lexical_matcher import PlatformLexicalMatcher
from presentation.cli.composition import build_operational_runtime
from presentation.cli.config import MetadataConfig, PersistenceConfig
from tests.integration.test_cli_composition_pipeline import (
    _config,
    _OfflineMarketplaceSearch,
    _raw_listing,
)
from tests.integration.test_observation_persistence import rows

pytestmark = pytest.mark.integration


def runtime_for(tmp_path, monkeypatch, title, description, comparable_title, enabled, provider, price="5"):
    config = _config().model_copy(update={
        "metadata": MetadataConfig(enabled=enabled),
        "persistence": PersistenceConfig(enabled=True, database_path=tmp_path / "identity.sqlite3"),
    })
    monkeypatch.setattr("presentation.cli.composition.IgdbMetadataProvider", lambda *args: provider)
    candidate = {**_raw_listing("candidate", title, price), "description": description}
    comparables = [_raw_listing(f"physical-{index}", comparable_title, price)
                   for index, price in enumerate(("35", "36", "37", "38", "39") * 4)]
    market = _OfflineMarketplaceSearch({("candidates", 10): [candidate], (comparable_title, 100): comparables})
    runtime = build_operational_runtime(config, market)
    scanner = runtime.search_orchestrator.opportunity_scanner
    spy = AsyncMock(wraps=scanner.scan_detected_multiple)
    monkeypatch.setattr(scanner, "scan_detected_multiple", spy)
    return runtime.search_orchestrator, market, spy, config.persistence.database_path


async def execute(orchestrator):
    return await orchestrator.execute(SearchPlan((SearchQuery("candidates", 40.4, -3.7, 10),)))


@pytest.mark.asyncio
@pytest.mark.parametrize("name,original,platform", [
    ("Elden Ring Nightreign", "Elden Ring", Platform.PS5),
    ("Grand Theft Auto V: Zyxqv IX", "Grand Theft Auto V", Platform.PS4),
])
@pytest.mark.parametrize("outcome", ["disabled", "confirmed", "not_found", "ambiguous", "error", "shorter"])
async def test_partial_name_requires_its_own_confirmed_identity(tmp_path, monkeypatch, name, original, platform, outcome):
    title = f"{name} {platform.value}"
    provider = AsyncMock(spec=IGameMetadataProvider)
    metadata = GameMetadata("igdb", "new-release-9001", name, (platform,), content_type="main game")
    provider.search.return_value = {
        "confirmed": (metadata,), "ambiguous": (metadata, replace(metadata, external_id="other")),
        "shorter": (replace(metadata, name=original),),
    }.get(outcome, ())
    if outcome == "error":
        provider.search.side_effect = MetadataUnavailable("offline provider failure")
    orchestrator, market, spy, path = runtime_for(
        tmp_path, monkeypatch, title, "Juego fisico completo", title, outcome != "disabled", provider,
    )
    before = orchestrator.game_detector.detect_games(ListingText(title, "Juego fisico completo"))
    assert len(before) == 1
    assert before[0].canonical_name == original
    old_identity = before[0].release_identity
    assert all(entry.canonical_name != name for entry in SqliteGameRegistry(path).list_games())
    result = await execute(orchestrator)
    if outcome == "disabled":
        provider.search.assert_not_awaited()
    else:
        provider.search.assert_awaited_once_with(PlatformLexicalMatcher.normalize_text(name))
    if outcome == "confirmed":
        spy.assert_awaited_once()
        assert [(call.keywords, call.max_results) for call in market.calls] == [("candidates", 10), (title, 100)]
        opportunity = result.individual_result.opportunities[0]
        assert opportunity.recommendation is Recommendation.BUY
        identity = opportunity.game.release_identity
        assert identity.game_id != old_identity.game_id
        assert identity.release_id != old_identity.release_id
        assert opportunity.game.canonical_name == name
        assert rows(path, "SELECT game_id FROM external_game_references WHERE external_id='new-release-9001'") == [(identity.game_id,)]
        assert rows(path, "SELECT release_id FROM metadata_resolutions WHERE status='confirmed'") == [(identity.release_id,)]
        scanned = spy.await_args.args[0][0].detected_games[0]
        assert scanned.release_identity == identity
    else:
        spy.assert_not_awaited()
        assert [(call.keywords, call.max_results) for call in market.calls] == [("candidates", 10)]
        assert result.individual_result is None
        assert result.individual_candidates == result.lot_candidates == 0
        assert result.ambiguous_candidates[0].reason is CandidateClassificationReason.UNCONFIRMED_IDENTITY
    assert bool(result.routing_failures) is (outcome == "error")


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("title,description,query", [
    ("Elden Ring PS5", "Juego fisico completo", "Elden Ring PS5"),
    ("GTA 5 PS4", "Juego fisico completo", "Grand Theft Auto V PS4"),
    ("Vendo Elden Ring PS5 precintado", "Juego fisico completo", "Elden Ring PS5"),
    ("GTA V PS4 juego individual", "Juego fisico completo", "Grand Theft Auto V PS4"),
    # 3P-1: the alias in brackets is the same game, not an unconfirmed subtitle.
    ("Grand Theft Auto V (GTA V) PS4", "Juego fisico completo", "Grand Theft Auto V PS4"),
    ("Juego PS5", "Elden Ring. Juego fisico completo", "Elden Ring PS5"),
    ("Elden Ring PS5", "Busco Elden Ring Nightreign PS5", "Elden Ring PS5"),
    ("Elden Ring PS5. Busco God of War Ragnarok PS5", "", "Elden Ring PS5"),
])
async def test_complete_local_names_remain_valuable(tmp_path, monkeypatch, enabled, title, description, query):
    provider = AsyncMock(spec=IGameMetadataProvider)
    provider.search.side_effect = AssertionError("A complete local identity needs no provider")
    orchestrator, market, spy, _ = runtime_for(tmp_path, monkeypatch, title, description, query, enabled, provider)
    expected = orchestrator.game_detector.detect_games(ListingText(query, ""))[0].release_identity
    result = await execute(orchestrator)
    provider.search.assert_not_awaited()
    spy.assert_awaited_once()
    assert result.individual_result.opportunities[0].recommendation is Recommendation.BUY
    assert result.individual_result.opportunities[0].game.release_identity == expected
    assert [(call.keywords, call.max_results) for call in market.calls] == [("candidates", 10), (query, 100)]


@pytest.mark.asyncio
async def test_resolution_success_cannot_restore_an_unchanged_partial_match(tmp_path, monkeypatch):
    provider = AsyncMock(spec=IGameMetadataProvider)
    orchestrator, market, spy, _ = runtime_for(
        tmp_path, monkeypatch, "Elden Ring Nightreign PS5", "Juego fisico completo",
        "Elden Ring PS5", True, provider,
    )
    monkeypatch.setattr(orchestrator.unknown_game_resolver, "resolve", AsyncMock(return_value=True))
    result = await execute(orchestrator)
    spy.assert_not_awaited()
    provider.search.assert_not_awaited()
    assert len(market.calls) == 1
    assert result.ambiguous_candidates[0].reason is CandidateClassificationReason.UNCONFIRMED_IDENTITY


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["disabled", "not_found", "shorter"])
async def test_description_assertion_blocks_short_title(tmp_path, monkeypatch, outcome):
    provider = AsyncMock(spec=IGameMetadataProvider)
    provider.search.return_value = (GameMetadata(
        "igdb", "short-title", "Elden Ring", (Platform.PS5,), content_type="main game",
    ),) if outcome == "shorter" else ()
    orchestrator, market, spy, _ = runtime_for(
        tmp_path, monkeypatch, "Elden Ring PS5",
        "Vendo Elden Ring Nightreign PS5. Juego fisico completo",
        "Elden Ring PS5", outcome != "disabled", provider,
    )
    result = await execute(orchestrator)
    if outcome == "disabled":
        provider.search.assert_not_awaited()
    else:
        provider.search.assert_awaited_once_with("elden ring")
    spy.assert_not_awaited()
    assert result.individual_result is None
    assert [(call.keywords, call.max_results) for call in market.calls] == [("candidates", 10)]
    assert result.ambiguous_candidates[0].reason is CandidateClassificationReason.UNCONFIRMED_IDENTITY


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("suffix,price", [("20€", "20"), ("edición estándar", "5")])
async def test_commercial_details_preserve_local_identity(tmp_path, monkeypatch, enabled, suffix, price):
    provider = AsyncMock(spec=IGameMetadataProvider)
    orchestrator, market, spy, _ = runtime_for(
        tmp_path, monkeypatch, f"Elden Ring PS5 {suffix}", "Juego fisico completo",
        "Elden Ring PS5", enabled, provider, price=price,
    )
    expected = orchestrator.game_detector.detect_games(ListingText("Elden Ring PS5", ""))[0].release_identity
    result = await execute(orchestrator)
    provider.search.assert_not_awaited()
    spy.assert_awaited_once()
    assert result.individual_result.opportunities[0].game.release_identity == expected
    assert [(call.keywords, call.max_results) for call in market.calls] == [
        ("candidates", 10), ("Elden Ring PS5", 100),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("suffix", ["2", "edición deluxe"])
async def test_numeral_and_incompatible_edition_remain_blocked(tmp_path, monkeypatch, enabled, suffix):
    provider = AsyncMock(spec=IGameMetadataProvider)
    provider.search.return_value = ()
    orchestrator, market, spy, _ = runtime_for(
        tmp_path, monkeypatch, f"Elden Ring PS5 {suffix}", "Juego fisico completo",
        "Elden Ring PS5", enabled, provider,
    )
    result = await execute(orchestrator)
    spy.assert_not_awaited()
    assert result.individual_result is None
    assert [(call.keywords, call.max_results) for call in market.calls] == [("candidates", 10)]
    if suffix == "2":
        assert result.ambiguous_candidates[0].reason is CandidateClassificationReason.UNCONFIRMED_IDENTITY
    else:
        assert result.ambiguous_candidates[0].reason is CandidateClassificationReason.UNSUPPORTED_EDITION


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
async def test_description_only_partial_product_is_not_valued(tmp_path, monkeypatch, enabled):
    provider = AsyncMock(spec=IGameMetadataProvider)
    orchestrator, market, spy, _ = runtime_for(
        tmp_path, monkeypatch, "PS5", "Elden Ring Nightreign. Juego fisico completo",
        "Elden Ring PS5", enabled, provider,
    )
    result = await execute(orchestrator)
    spy.assert_not_awaited()
    provider.search.assert_not_awaited()
    assert len(market.calls) == 1
    assert result.ambiguous_candidates[0].reason is CandidateClassificationReason.UNCONFIRMED_IDENTITY


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["disabled", "not_found", "shorter"])
@pytest.mark.parametrize("description", [
    "Elden Ring Nightreign PS5. Juego fisico completo",
    "Vendo Elden Ring Nightreign PS5. Juego fisico completo",
    "El juego es Zyxqv Odyssey IX PS5. Juego fisico completo",
])
async def test_description_product_cannot_borrow_title_identity(tmp_path, monkeypatch, outcome, description):
    provider = AsyncMock(spec=IGameMetadataProvider)
    provider.search.return_value = (GameMetadata(
        "igdb", "short-title", "Elden Ring", (Platform.PS5,), content_type="main game",
    ),) if outcome == "shorter" else ()
    orchestrator, market, spy, _ = runtime_for(
        tmp_path, monkeypatch, "Elden Ring PS5", description,
        "Elden Ring PS5", outcome != "disabled", provider,
    )
    result = await execute(orchestrator)
    if outcome == "disabled":
        provider.search.assert_not_awaited()
    else:
        provider.search.assert_awaited_once_with("elden ring")
    spy.assert_not_awaited()
    assert result.individual_result is None
    assert result.individual_candidates == result.lot_candidates == 0
    assert result.ambiguous_candidates[0].reason is CandidateClassificationReason.UNCONFIRMED_IDENTITY
    assert [(call.keywords, call.max_results) for call in market.calls] == [("candidates", 10)]


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("description", [
    "Busco Elden Ring Nightreign PS5",
    "Vendo juego físico completo",
    "Elden Ring PS5. Juego fisico completo",
    "El juego es Elden Ring PS5. Juego fisico completo",
])
async def test_description_controls_preserve_title_identity(tmp_path, monkeypatch, enabled, description):
    provider = AsyncMock(spec=IGameMetadataProvider)
    orchestrator, market, spy, _ = runtime_for(
        tmp_path, monkeypatch, "Elden Ring PS5", description, "Elden Ring PS5", enabled, provider,
    )
    expected = orchestrator.game_detector.detect_games(ListingText("Elden Ring PS5", ""))[0].release_identity
    result = await execute(orchestrator)
    provider.search.assert_not_awaited()
    spy.assert_awaited_once()
    opportunity = result.individual_result.opportunities[0]
    assert opportunity.game.release_identity == expected
    assert opportunity.recommendation is Recommendation.BUY
    assert [(call.keywords, call.max_results) for call in market.calls] == [
        ("candidates", 10), ("Elden Ring PS5", 100),
    ]
