"""5-1: free-text lot searches through the real plan, orchestrator, SQLite and reports."""

import json
import re
import sqlite3
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from application.interfaces.search_orchestrator import SearchOrchestrationResult
from application.interfaces.search_plan_generator import (
    LotSearchSpec,
    SearchPlanGenerationRequest,
    SearchPlanGenerationResult,
    SearchPlanGenerationStrategy,
    SearchPlanLimitExceededError,
)
from application.use_cases.default_search_plan_generator import DefaultSearchPlanGenerator
from domain.entities.detected_game import Platform
from domain.entities.request_run import RequestKind, RequestOutcome, RunStatus
from domain.entities.search_coverage import (
    MarketplaceCategory,
    MarketplaceSearchBatch,
    MarketplaceSearchFailure,
    SearchCoverage,
    SearchStopReason,
)
from domain.interfaces.game_catalog import IGameCatalog
from domain.interfaces.marketplace_search import IMarketplaceSearch
from infrastructure.marketplaces.request_pacer import RequestPacer
from infrastructure.metadata.igdb import IgdbMetadataProvider
from presentation.cli.composition import build_operational_runtime
from presentation.cli.config import AppConfig
from presentation.cli.config_loader import load_app_config
from presentation.cli.json_report import build_json_report
from presentation.cli.main import _request_from_config
from presentation.cli.terminal_report import render_terminal_report
from tests.unit.test_request_pacer_rob1 import FakeClock
from tests.unit.test_wallapop_playwright_client import (
    PlaywrightHarness,
    make_listing,
    make_payload,
    make_response,
)

pytestmark = pytest.mark.integration
CATEGORY = MarketplaceCategory.CONSOLES_AND_VIDEO_GAMES
EXAMPLE = Path(__file__).resolve().parents[2] / "config.discovery.example.toml"
EIGHT = (
    ("lote juegos ps3", "PS3"),
    ("lote juegos ps4", "PS4"),
    ("lote juegos ps5", "PS5"),
    ("lote juegos xbox 360", "Xbox 360"),
    ("lote juegos xbox one", "Xbox One"),
    ("lote juegos xbox series", "Xbox Series"),
    ("lote juegos switch", "Nintendo Switch"),
    ("lote juegos switch 2", "Nintendo Switch 2"),
)


def _item(listing_id: str, title: str, *, slug: str | None = "default") -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": listing_id,
        "title": title,
        "description": "",
        "price": "30",
        "currency": "EUR",
    }
    if slug is not None:
        item["web_slug"] = f"{listing_id}-1000000001" if slug == "default" else slug
    return item


class _Market(IMarketplaceSearch):
    """Paced like the real client; can answer a search with a block (403)."""

    def __init__(
        self, answers: dict[str, list[dict[str, Any]]], pacer: RequestPacer, block: str = ""
    ) -> None:
        self.answers = answers
        self.pacer = pacer
        self.block = block
        self.calls: list[tuple[str, MarketplaceCategory | None, int | None]] = []

    async def search_with_scope(
        self,
        keywords: str,
        latitude: float,
        longitude: float,
        max_results: int,
        *,
        category: MarketplaceCategory | None = None,
        max_pages: int | None = None,
    ) -> MarketplaceSearchBatch:
        del latitude, longitude
        await self.pacer.acquire(keywords, RequestKind.SEARCH)
        self.calls.append((keywords, category, max_pages))
        if keywords == self.block:
            self.pacer.record(RequestOutcome.BLOCKED_HTTP, keywords, "HTTP 403")
            raise MarketplaceSearchFailure("blocked")
        items = deepcopy(self.answers.get(keywords, []))[:max_results]
        self.pacer.record(RequestOutcome.OK, keywords)
        return MarketplaceSearchBatch(
            tuple(items), SearchCoverage(1, max_pages, len(items), SearchStopReason.EXHAUSTED)
        )

    async def search_listings(
        self, keywords: str, latitude: float, longitude: float, max_results: int
    ) -> list[dict[str, Any]]:
        del latitude, longitude, max_results
        await self.pacer.acquire(keywords, RequestKind.COMPARABLES)
        self.calls.append((keywords, None, None))
        self.pacer.record(RequestOutcome.OK, keywords)
        return []


def _config(
    tmp_path: Path,
    searches: tuple[tuple[str, str | None], ...] = EIGHT,
    *,
    metadata: bool = False,
) -> AppConfig:
    text = EXAMPLE.read_text(encoding="utf-8")
    tables = "".join(
        f'\n[[search.lot_searches]]\ntext = "{search}"\npages = 1\n'
        + (f'platform = "{label}"\n' if label else "")
        for search, label in searches
    )
    search = (
        '[search]\nstrategy = "discovery"\nmax_queries = 10\nmax_results_per_query = 20\n'
        + tables
        + "\n"
    )
    text = re.sub(r"\[search\].*?(?=\[economics\])", lambda _: search, text, flags=re.S)
    if metadata:
        text = text.replace("[metadata]\nenabled = false", "[metadata]\nenabled = true")
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return load_app_config(path)


async def _run(
    config: AppConfig, answers: dict[str, list[dict[str, Any]]], block: str = ""
) -> tuple[SearchPlanGenerationResult, SearchOrchestrationResult, _Market]:
    clock = FakeClock()
    pacer = RequestPacer(4.0, 0.0, 60, clock=clock, sleeper=clock.sleep)
    market = _Market(answers, pacer, block)
    runtime = build_operational_runtime(config, market, pacer)
    generation = runtime.plan_generator.generate(_request_from_config(config))
    execution = await runtime.search_orchestrator.execute(generation.plan)
    return generation, execution, market


def _request(**overrides: Any) -> SearchPlanGenerationRequest:
    values: dict[str, Any] = {
        "targets": (),
        "latitude": 40.4,
        "longitude": -3.7,
        "max_results": 20,
        "max_queries": 10,
        "strategy": SearchPlanGenerationStrategy.DISCOVERY,
    }
    values.update(overrides)
    return SearchPlanGenerationRequest(**values)


# --- plan -------------------------------------------------------------------------


def test_lot_searches_go_first_with_the_discovery_category_and_their_pages() -> None:
    catalog = Mock(spec=IGameCatalog)
    catalog.list_games.side_effect = AssertionError("discovery never reads game names")
    result = DefaultSearchPlanGenerator(catalog).generate(
        _request(
            discovery_platforms=(Platform.PS5,),
            lot_searches=(
                LotSearchSpec("lote juegos ps4", 2, Platform.PS4),
                LotSearchSpec("lote juegos switch", 1, None),
            ),
        )
    )
    queries = result.plan.queries
    assert [query.keywords for query in queries] == [
        "lote juegos ps4",
        "lote juegos switch",
        "PS5",
    ]
    assert all(query.category is CATEGORY for query in queries)
    assert [query.max_pages for query in queries] == [2, 1, None]
    assert [query.platform_label for query in queries] == [Platform.PS4, None, None]
    assert [query.free_text for query in queries] == [True, True, False]


def test_lot_searches_alone_add_no_category_wide_search() -> None:
    result = DefaultSearchPlanGenerator(Mock(spec=IGameCatalog)).generate(
        _request(lot_searches=(LotSearchSpec("lote juegos ps4", 1, None),))
    )
    assert [query.keywords for query in result.plan.queries] == ["lote juegos ps4"]


def test_lot_searches_count_against_max_queries() -> None:
    with pytest.raises(SearchPlanLimitExceededError):
        DefaultSearchPlanGenerator(Mock(spec=IGameCatalog)).generate(
            _request(
                max_queries=2,
                discovery_platforms=(Platform.PS5,),
                lot_searches=(
                    LotSearchSpec("lote juegos ps4", 1, None),
                    LotSearchSpec("lote juegos ps3", 1, None),
                ),
            )
        )


# --- client: pages and pacer -----------------------------------------------------


@pytest.mark.asyncio
async def test_a_text_search_asks_its_own_pages_through_the_pacer() -> None:
    clock = FakeClock()
    pacer = RequestPacer(4.0, 0.0, 10, clock=clock, sleeper=clock.sleep)
    harness = PlaywrightHarness(
        [
            [make_response(payload=make_payload([make_listing(1)], next_page="t2"))],
            [make_response(payload=make_payload([make_listing(2)]))],
        ]
    )
    async with harness.build_client(max_pages=1, pacer=pacer) as client:
        batch = await client.search_with_scope(
            "lote juegos ps4", 40.4, -3.7, 20, category=CATEGORY, max_pages=2
        )
    assert batch.coverage.max_pages == 2
    assert batch.coverage.pages_received == 2
    assert [timing.kind for timing in pacer.timings] == [RequestKind.SEARCH, RequestKind.PAGE]
    assert pacer.requests_made == 2


# --- orchestrator: dedup, label, links, stop -------------------------------------


@pytest.mark.asyncio
async def test_a_listing_in_two_searches_is_analysed_once(tmp_path: Path) -> None:
    config = _config(tmp_path, (("lote juegos ps4", "PS4"), ("lote juegos ps5", "PS5")))
    shared = _item("dup-1", "Lote juegos PS4 PS5 FIFA 19")
    answers = {
        "lote juegos ps4": [shared, _item("only-ps4", "Mando PS4")],
        "lote juegos ps5": [shared],
    }
    generation, execution, _ = await _run(config, answers)
    assert execution.unique_candidates == 2
    assert execution.duplicate_candidates == 1
    assert dict(execution.listing_searches)["dup-1"] == ("lote juegos ps4", "lote juegos ps5")
    first, second = execution.search_summaries
    assert (first.listings, first.unique_listings, first.repeated_listings) == (2, 2, 0)
    assert (second.listings, second.unique_listings, second.repeated_listings) == (1, 0, 1)
    with closing(sqlite3.connect(config.persistence.database_path)) as connection:
        rows = connection.execute(
            "SELECT seen_count FROM listing_observations WHERE listing_id = 'dup-1'"
        ).fetchall()
    assert rows == [(1,)]
    report = build_json_report(generation, execution)
    assert report["searches"]["repeated_listings"] == {  # type: ignore[index]
        "dup-1": ["lote juegos ps4", "lote juegos ps5"]
    }


@pytest.mark.asyncio
async def test_the_search_label_is_not_evidence_of_the_platform(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Placeholder values (not credentials) only switch the lot-title resolver on;
    # the provider is replaced, so nothing can reach the network.
    monkeypatch.setenv("IGDB_CLIENT_ID", "test-placeholder-id")
    monkeypatch.setenv("IGDB_CLIENT_SECRET", "test-placeholder-secret")
    provider_calls: list[str] = []

    async def offline_search(self: object, name: str) -> tuple[()]:
        provider_calls.append(name)
        return ()

    monkeypatch.setattr(IgdbMetadataProvider, "search", offline_search)
    listing = _item("no-platform", "Lote 3 juegos")
    listing["description"] = "- Zyxqv Saga\n- Qwerty Quest\n- Plokm Racer"
    outcomes = []
    for label in ("Nintendo Switch", None):
        folder = tmp_path / str(label)
        folder.mkdir()
        config = _config(folder, (("lote juegos switch", label),), metadata=True)
        generation, execution, _ = await _run(config, {"lote juegos switch": [listing]})
        report = build_json_report(generation, execution)
        records = [
            *report["ignored_candidates"],  # type: ignore[misc]
            *report["ambiguous_candidates"],  # type: ignore[misc]
        ]
        outcomes.append(
            (
                [(record["disposition"], record["reason"]) for record in records],
                [
                    item["reason"]
                    for record in records
                    for item in record.get("lot_titles", {}).get("unresolved", [])
                ],
                execution.individual_candidates,
                execution.lot_candidates,
            )
        )
        hint = report["searches"]["platform_hint"]  # type: ignore[index]
        assert hint["used"] is False
        assert hint["would_be_resolved_by_label"] == (1 if label else 0)
    assert outcomes[0] == outcomes[1]
    # The lot titles stay unresolved for lack of a platform, label or not.
    assert outcomes[0][1] and set(outcomes[0][1]) == {"no_platform"}
    assert provider_calls == []  # no_platform is decided before asking IGDB


@pytest.mark.asyncio
async def test_the_public_link_is_stored_or_null_never_built(tmp_path: Path) -> None:
    config = _config(tmp_path, (("lote juegos ps4", "PS4"),))
    answers = {
        "lote juegos ps4": [
            _item("with-link", "Mando PS4 negro", slug="mando-ps4-negro-1000000007"),
            _item("without-link", "Mando PS4 blanco", slug=None),
        ]
    }
    generation, execution, _ = await _run(config, answers)
    with closing(sqlite3.connect(config.persistence.database_path)) as connection:
        rows = dict(connection.execute("SELECT listing_id, url FROM listing_observations"))
    assert rows == {
        "with-link": "https://es.wallapop.com/item/mando-ps4-negro-1000000007",
        "without-link": None,
    }
    assert "/item/without-link" not in render_terminal_report(generation, execution)


@pytest.mark.asyncio
async def test_an_old_database_gains_the_link_column(tmp_path: Path) -> None:
    config = _config(tmp_path, (("lote juegos ps4", "PS4"),))
    database = config.persistence.database_path
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "CREATE TABLE listing_observations (observation_id INTEGER PRIMARY KEY, "
            "marketplace TEXT NOT NULL, listing_id TEXT NOT NULL, content_hash TEXT NOT NULL, "
            "title TEXT NOT NULL, description TEXT NOT NULL, price TEXT NOT NULL, "
            "currency TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, "
            "seen_count INTEGER NOT NULL DEFAULT 1, "
            "UNIQUE (marketplace, listing_id, content_hash))"
        )
    await _run(config, {"lote juegos ps4": [_item("old-db", "Mando PS4 rojo")]})
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT url FROM listing_observations").fetchall() == [
            ("https://es.wallapop.com/item/old-db-1000000001",)
        ]


@pytest.mark.asyncio
async def test_a_block_at_search_four_of_eight_stops_and_lists_the_rest(tmp_path: Path) -> None:
    config = _config(tmp_path)
    generation, execution, market = await _run(config, {}, block="lote juegos xbox 360")
    assert [call[0] for call in market.calls] == [search for search, _ in EIGHT[:4]]
    assert all(call[1] is CATEGORY and call[2] == 1 for call in market.calls)
    assert execution.run_status is not None
    assert execution.run_status.status is RunStatus.STOPPED_BLOCKED
    assert execution.run_status.searches_not_run == 4
    statuses = [summary.status for summary in execution.search_summaries]
    assert statuses == ["done", "done", "done", "failed", *["not_run"] * 4]
    report = build_json_report(generation, execution)
    searches = report["searches"]["searches"]  # type: ignore[index]
    assert [entry["status"] for entry in searches] == statuses
    assert [entry["text"] for entry in searches] == [search for search, _ in EIGHT]
    assert [entry["requests"] for entry in searches] == [1, 1, 1, 1, 0, 0, 0, 0]
    terminal = render_terminal_report(generation, execution)
    assert "LOT SEARCHES" in terminal
    assert "lote juegos switch 2: not_run" in terminal


@pytest.mark.asyncio
async def test_the_json_has_the_new_schema_and_the_search_block(tmp_path: Path) -> None:
    config = _config(tmp_path, (("lote juegos ps4", "PS4"), ("lote juegos ps3", None)))
    answers = {"lote juegos ps4": [_item("a-1", "Mando PS4 azul")]}
    generation, execution, _ = await _run(config, answers)
    report = build_json_report(generation, execution)
    assert report["schema_version"] == 5  # ROB-3: 4 adds url/searches, igdb, warnings; 7-1: 5 adds price_rule
    block = report["searches"]
    assert block["searches"][0] == {  # type: ignore[index]
        "index": 0,
        "text": "lote juegos ps4",
        "platform_label": "PS4",
        "free_text": True,
        "pages": 1,
        "status": "done",
        "requests": 1,
        "listings": 1,
        "unique_listings": 1,
        "repeated_listings": 0,
        "igdb": None,  # ROB-3: this run has no lot-title resolver
    }
    assert block["searches"][1]["platform_label"] is None  # type: ignore[index]
    assert block["repeated_listings"] == {}  # type: ignore[index]
    json.loads(json.dumps(report))
