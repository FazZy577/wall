"""3B-3: with [metadata] enabled = false the reports stay byte for byte as before.

The golden files were written with the code BEFORE 3B-3 (scenario below, run
through the real composition root offline). Only the clock-dependent values are
fixed (processing time, timestamps and the random run id), never the content.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from application.interfaces.search_orchestrator import SearchOrchestrationResult, SearchPlan
from application.interfaces.search_plan_generator import (
    GameSearchTarget,
    SearchPlanGenerationRequest,
    SearchPlanGenerationResult,
)
from domain.entities.detected_game import Platform
from presentation.cli.composition import build_operational_runtime
from presentation.cli.json_report import build_json_report
from presentation.cli.terminal_report import render_terminal_report
from tests.integration.test_cli_composition_pipeline import (
    _config,
    _OfflineMarketplaceSearch,
    _raw_listing,
)

pytestmark = pytest.mark.integration

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures" / "golden"
FIXED = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
LOT_DESCRIPTION = "Vendo lote de 3 juegos de PS4:\n- GTA V\n- Rayman Legends\n- Zyxqv Saga"


def _responses() -> dict[tuple[str, int], list[dict[str, Any]]]:
    lot = {**_raw_listing("lot-1", "Lote 3 juegos PS4", "30.00"), "description": LOT_DESCRIPTION}
    single = _raw_listing("single-1", "GTA V PS4 juego individual", "5.00")
    comparables = [
        _raw_listing(f"comparable-{index}", "GTA V PS4 juego", price)
        for index, price in enumerate(("18", "19", "20", "21", "22") * 4)
    ]
    return {
        ("Grand Theft Auto V PS4", 10): [lot, single],
        ("grand theft auto v ps4", 100): comparables,
    }


async def run_scenario() -> tuple[SearchPlanGenerationResult, SearchOrchestrationResult]:
    """The same offline run, with the metadata section left at its default (off)."""
    config = _config()
    assert config.metadata.enabled is False
    runtime = build_operational_runtime(config, _OfflineMarketplaceSearch(_responses()))
    generation = runtime.plan_generator.generate(
        SearchPlanGenerationRequest(
            targets=(GameSearchTarget("Grand Theft Auto V", Platform.PS4),),
            latitude=config.location.latitude,
            longitude=config.location.longitude,
            max_results=config.search.max_results_per_query,
            max_queries=config.search.max_queries,
        )
    )
    execution = await runtime.search_orchestrator.execute(SearchPlan(generation.plan.queries))
    execution = replace(
        execution,
        processing_time=0.25,
        created_at=FIXED,
        query_scans=tuple(
            replace(scan, run_id="golden", started_at=FIXED, completed_at=FIXED)
            for scan in execution.query_scans
        ),
    )
    return generation, execution


def render(
    generation: SearchPlanGenerationResult, execution: SearchOrchestrationResult
) -> tuple[str, str]:
    terminal = render_terminal_report(generation, execution)
    report = json.dumps(build_json_report(generation, execution), indent=2, ensure_ascii=False)
    return terminal, report + "\n"


@pytest.mark.asyncio
async def test_metadata_off_reports_are_byte_identical_to_before_3b3() -> None:
    terminal, report = render(*await run_scenario())
    assert terminal == (GOLDEN / "metadata_off_terminal.txt").read_text(encoding="utf-8")
    assert report == (GOLDEN / "metadata_off_report.json").read_text(encoding="utf-8")
