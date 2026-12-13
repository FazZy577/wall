"""3B-3: the lot title resolver inside the composed pipeline, offline.

Real composition root, real detector, policy, registry (seeded SQLite) and scheduled
provider; only IGDB is a fake (synthetic answers) and Wallapop an offline double.
"""

import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from application.interfaces.search_orchestrator import SearchOrchestrationResult, SearchPlan
from application.interfaces.search_plan_generator import (
    GameSearchTarget,
    SearchPlanGenerationRequest,
    SearchPlanGenerationResult,
)
from application.interfaces.title_resolver import TitleResolutionStatus
from domain.entities.detected_game import Platform
from domain.interfaces.arbitrage_opportunity_detector import Recommendation
from infrastructure.metadata.title_resolver import MetadataTitleResolver
from presentation.cli.composition import build_operational_runtime
from presentation.cli.config import MetadataConfig, PersistenceConfig
from presentation.cli.json_report import build_json_report
from presentation.cli.terminal_report import render_terminal_report
from tests.integration.test_cli_composition_pipeline import (
    _config,
    _OfflineMarketplaceSearch,
    _raw_listing,
)
from tests.integration.test_lot_title_resolver import FakeProvider, game

pytestmark = pytest.mark.integration

S = TitleResolutionStatus
NOTICE = "IGDB no disponible: sin credenciales; los juegos desconocidos no se aprenden"
CLIENT_ID = "client-id-value-7731"
CLIENT_SECRET = "client-secret-value-9917"
LOT_DESCRIPTION = "Vendo lote de 3 juegos de PS4:\n- GTA V\n- Rayman Legends\n- Zyxqv Saga"


def responses() -> dict[tuple[str, int], list[dict[str, Any]]]:
    lot = {**_raw_listing("lot-1", "Lote 3 juegos PS4", "30.00"), "description": LOT_DESCRIPTION}
    single = _raw_listing("single-1", "GTA V PS4 juego individual", "5.00")

    def comparables(title: str) -> list[dict[str, Any]]:
        return [
            _raw_listing(f"{title}-{index}", f"{title} PS4 juego", price)
            for index, price in enumerate(("18", "19", "20", "21", "22") * 4)
        ]

    return {
        ("Grand Theft Auto V PS4", 10): [lot, single],
        ("grand theft auto v ps4", 100): comparables("GTA V"),
        ("rayman legends ps4", 100): comparables("Rayman Legends"),
    }


class Pipeline:
    def __init__(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        provider: FakeProvider,
        *,
        credentials: tuple[str | None, str | None] = (CLIENT_ID, CLIENT_SECRET),
        **metadata: Any,
    ) -> None:
        for name, value in zip(("IGDB_CLIENT_ID", "IGDB_CLIENT_SECRET"), credentials, strict=True):
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
        self.provider = provider
        self.built_with: list[tuple[object, ...]] = []

        def provider_factory(*args: object) -> FakeProvider:
            self.built_with.append(args)
            return provider

        monkeypatch.setattr("presentation.cli.composition.IgdbMetadataProvider", provider_factory)
        self.config = _config().model_copy(
            update={
                "metadata": MetadataConfig(enabled=True, **metadata),
                "persistence": PersistenceConfig(
                    enabled=True, database_path=tmp_path / "registry.sqlite3"
                ),
            }
        )
        self.runtime = build_operational_runtime(
            self.config, _OfflineMarketplaceSearch(responses())
        )

    async def run(self) -> tuple[SearchPlanGenerationResult, SearchOrchestrationResult]:
        generation = self.runtime.plan_generator.generate(
            SearchPlanGenerationRequest(
                targets=(GameSearchTarget("Grand Theft Auto V", Platform.PS4),),
                latitude=self.config.location.latitude,
                longitude=self.config.location.longitude,
                max_results=self.config.search.max_results_per_query,
                max_queries=self.config.search.max_queries,
            )
        )
        execution = await self.runtime.search_orchestrator.execute(
            SearchPlan(generation.plan.queries)
        )
        return generation, execution


def reports(
    generation: SearchPlanGenerationResult, execution: SearchOrchestrationResult
) -> tuple[str, str]:
    return (
        render_terminal_report(generation, execution),
        json.dumps(build_json_report(generation, execution), ensure_ascii=False),
    )


# The packaged seed has Rayman Legends on PS3 and Xbox 360 only: IGDB's platforms
# include them, so the PS4 lot LINKS the seed game instead of creating a second one.
RAYMAN = {
    "rayman legends": (
        game(
            "501",
            "Rayman Legends",
            (Platform.PS4, Platform.PS3, Platform.XBOX_360, Platform.XBOX_ONE),
        ),
    )
}


def rayman_games(path: Path) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute(
            "SELECT game_id, source FROM games WHERE canonical_name='Rayman Legends'"
        ).fetchall()


@pytest.mark.asyncio
async def test_a_learned_title_turns_the_lot_eligible_but_unknown_content_caps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = Pipeline(tmp_path, monkeypatch, FakeProvider(RAYMAN))
    seeded = rayman_games(pipeline.config.persistence.database_path)
    assert len(seeded) == 1
    generation, execution = await pipeline.run()
    assert pipeline.provider.calls == ["rayman legends", "zyxqv saga"]
    assert (
        rayman_games(pipeline.config.persistence.database_path) == seeded
    )  # linked, not duplicated
    (lot,) = execution.lot_results
    assert {g.canonical_name for g in lot.detected_games} == {
        "Grand Theft Auto V",
        "Rayman Legends",
    }
    assert lot.unknown_extras  # "- Zyxqv Saga" is still unknown
    assert lot.opportunity is not None
    assert lot.opportunity.recommendation is not Recommendation.BUY
    terminal, report = reports(generation, execution)
    assert "Aprendido: Rayman Legends (PS4) via IGDB" in terminal
    assert "Sin resolver: zyxqv saga - not_found (not_found)" in terminal
    assert (
        # ROB-3: the query budget shown is the new default per-run budget (150).
        "Titulos de lote (IGDB): consultas 2/150, aprendidos 0, enlazados con la semilla 1, aplazados 0"
        in terminal
    )
    data = json.loads(report)
    assert data["lot_results"][0]["lot_titles"] == {
        "learned": [
            {
                "title": "rayman legends",
                "game": "Rayman Legends",
                "platform": "PS4",
                "reason": "seed_link",
            }
        ],
        "unresolved": [{"title": "zyxqv saga", "status": "not_found", "reason": "not_found"}],
    }
    assert data["summary"]["lot_titles"] == {
        "queries_used": 2,
        "query_budget": 150,  # ROB-3: the new default per-run budget
        "learned": 0,
        "linked": 1,
        "deferred": 0,
        "notice": None,
    }


@pytest.mark.asyncio
async def test_an_ambiguous_lot_shows_why_it_is_still_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = Pipeline(tmp_path, monkeypatch, FakeProvider())
    generation, execution = await pipeline.run()
    assert [record.listing_id for record in execution.ambiguous_candidates] == ["lot-1"]
    terminal, report = reports(generation, execution)
    assert "Sin resolver: rayman legends - not_found (not_found)" in terminal
    data = json.loads(report)
    assert data["ambiguous_candidates"][0]["lot_titles"]["learned"] == []
    assert [u["title"] for u in data["ambiguous_candidates"][0]["lot_titles"]["unresolved"]] == [
        "rayman legends",
        "zyxqv saga",
    ]


@pytest.mark.asyncio
async def test_the_listing_budget_defers_what_does_not_fit_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = Pipeline(
        tmp_path, monkeypatch, FakeProvider(RAYMAN), lot_titles_per_run=5, lot_titles_per_listing=1
    )
    generation, execution = await pipeline.run()
    assert pipeline.provider.calls == ["rayman legends"]
    terminal, _ = reports(generation, execution)
    assert "Sin resolver: zyxqv saga - deferred (budget)" in terminal
    assert (
        "Titulos de lote (IGDB): consultas 1/5, aprendidos 0, enlazados con la semilla 1, aplazados 1"
        in terminal
    )


@pytest.mark.asyncio
async def test_a_new_game_is_learned_with_its_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider({"zyxqv saga": (game("777", "Zyxqv Saga", (Platform.PS4,)),)})
    pipeline = Pipeline(tmp_path, monkeypatch, provider)
    generation, execution = await pipeline.run()
    terminal, _ = reports(generation, execution)
    assert "Aprendido: Zyxqv Saga (PS4) via IGDB" in terminal
    assert "aprendidos 1, enlazados con la semilla 0" in terminal
    with closing(sqlite3.connect(pipeline.config.persistence.database_path)) as connection:
        assert connection.execute(
            "SELECT source FROM games WHERE canonical_name='Zyxqv Saga'"
        ).fetchall() == [("igdb",)]


@pytest.mark.asyncio
@pytest.mark.parametrize("credentials", [(None, None), (CLIENT_ID, None), (None, CLIENT_SECRET)])
async def test_without_credentials_one_notice_and_the_pipeline_as_today(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    credentials: tuple[str | None, str | None],
) -> None:
    pipeline = Pipeline(tmp_path, monkeypatch, FakeProvider(RAYMAN), credentials=credentials)
    with caplog.at_level(logging.DEBUG):
        generation, execution = await pipeline.run()
    assert pipeline.provider.calls == []  # no lot title query, and B09 had nothing to ask
    assert [record.listing_id for record in execution.ambiguous_candidates] == ["lot-1"]
    assert execution.routing_failures == ()
    terminal, report = reports(generation, execution)
    assert terminal.count(NOTICE) == 1
    assert json.loads(report)["summary"]["lot_titles"]["notice"] == NOTICE
    assert [r.getMessage() for r in caplog.records if NOTICE in r.getMessage()] == [NOTICE]
    for text in (terminal, report, caplog.text):
        assert CLIENT_ID not in text and CLIENT_SECRET not in text


def test_the_lot_title_settings_have_safe_defaults_and_are_validated() -> None:
    config = MetadataConfig()
    assert (
        config.lot_titles_per_run,
        config.lot_titles_per_listing,
        config.lot_title_ttl_seconds,
    ) == (
        150,  # ROB-3: realistic per-run budget (was 20)
        25,  # ROB-3: per-listing maximum (was 15)
        604800,
    )
    for invalid in (
        {"lot_titles_per_run": 0},
        {"lot_titles_per_listing": 0},
        {"lot_titles_per_run": 301},  # ROB-3: the ceiling moved from 200 to 300
        {"lot_title_ttl_seconds": 59},
        {"lot_titles_per_run": 5, "lot_titles_per_listing": 6},
        {"lot_titles_per_run": "20"},
    ):
        with pytest.raises(ValidationError):
            MetadataConfig(**invalid)


def test_the_composition_passes_the_budgets_and_the_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = Pipeline(
        tmp_path,
        monkeypatch,
        FakeProvider(),
        lot_titles_per_run=7,
        lot_titles_per_listing=3,
        lot_title_ttl_seconds=3600,
    )
    resolver = pipeline.runtime.search_orchestrator.title_resolver
    assert isinstance(resolver, MetadataTitleResolver)
    assert (resolver.budget.per_run, resolver.budget.per_listing) == (7, 3)
    assert resolver.title_ttl_seconds == 3600
    # It shares the scheduled provider and the registry of the single-game path.
    b09 = pipeline.runtime.search_orchestrator.unknown_game_resolver
    assert resolver.provider is b09.provider
    assert resolver.registry is b09.store


def test_metadata_off_builds_no_title_resolver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IGDB_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("IGDB_CLIENT_SECRET", CLIENT_SECRET)
    runtime = build_operational_runtime(_config(), _OfflineMarketplaceSearch(responses()))
    assert runtime.search_orchestrator.title_resolver is None
    assert runtime.search_orchestrator.title_resolution_notice is None
