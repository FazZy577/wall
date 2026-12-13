"""ROB-3: every listing of the JSON carries its link (or null) and the searches it came
from; the request log adds the pause the pacer really slept, used by the summary."""

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from domain.entities.request_run import RequestKind, RequestOutcome
from presentation.cli.json_report import build_json_report
from presentation.cli.terminal_report import render_terminal_report
from tests.integration.test_lot_searches_5_1 import _config, _item, _run
from tests.unit.test_request_pacer_rob1 import FakeClock, pacer

pytestmark = pytest.mark.integration


def _answers() -> dict[str, list[dict[str, Any]]]:
    lot = _item("lot-1", "Lote 2 juegos PS4 GTA V y Red Dead Redemption 2")
    ignored = _item("ignored-1", "Mando PS4 negro original")
    ignored_no_link = _item("ignored-2", "Cargador PS4 mando", slug=None)
    ambiguous = _item("ambiguous-1", "Grand Theft Auto V PS4 edicion coleccionista")
    return {
        "lote juegos ps4": [lot, ignored, ambiguous],
        "lote juegos ps3": [ignored_no_link, ambiguous],
    }


SEARCHES = (("lote juegos ps4", "PS4"), ("lote juegos ps3", "PS3"))


@pytest.mark.asyncio
async def test_every_listing_has_its_link_and_its_searches(tmp_path: Path) -> None:
    generation, execution, _ = await _run(_config(tmp_path, SEARCHES), _answers())
    report = json.loads(json.dumps(build_json_report(generation, execution)))
    assert report["schema_version"] == 5  # 7-1: 5 adds price_rule per game valuation
    records = {
        **{r["listing_id"]: r for r in report["ignored_candidates"]},
        **{r["listing_id"]: r for r in report["ambiguous_candidates"]},
        **{r["listing_id"]: r for r in report["lot_results"]},
        **{r["listing_id"]: r for r in report["individual_opportunities"]},
    }
    assert set(records) == {"lot-1", "ignored-1", "ignored-2", "ambiguous-1"}
    assert {r["listing_id"] for r in report["ignored_candidates"]} >= {"ignored-1", "ignored-2"}
    assert "ambiguous-1" in {r["listing_id"] for r in report["ambiguous_candidates"]}
    assert records["ignored-1"]["url"] == "https://es.wallapop.com/item/ignored-1-1000000001"
    assert records["ignored-2"]["url"] is None  # never built from the id
    assert records["ambiguous-1"]["url"] == "https://es.wallapop.com/item/ambiguous-1-1000000001"
    assert records["lot-1"]["url"] == "https://es.wallapop.com/item/lot-1-1000000001"
    # A listing found by a single search names it too.
    assert records["ignored-1"]["searches"] == ["lote juegos ps4"]
    assert records["ignored-2"]["searches"] == ["lote juegos ps3"]
    assert records["ambiguous-1"]["searches"] == ["lote juegos ps4", "lote juegos ps3"]
    assert records["lot-1"]["searches"] == ["lote juegos ps4"]
    terminal = render_terminal_report(generation, execution)
    assert "/item/ignored-2" not in terminal


@pytest.mark.asyncio
async def test_the_log_and_the_summary_use_the_pause_really_slept(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = FakeClock()
    p = pacer(clock, min_delay=4.0, jitter=3.0, draws=[0.5, 0.5])  # pause 5.5 s
    caplog.set_level(logging.INFO, logger="wallapop.requests")
    await p.acquire("s", RequestKind.SEARCH)
    p.record(RequestOutcome.OK, "s")
    clock.now += 2.0  # work between the answer and the next request
    await p.acquire("s", RequestKind.COMPARABLES)
    p.record(RequestOutcome.OK, "s")
    first, second = p.timings
    assert first.slept_s is None
    assert second.pause_s == pytest.approx(5.5)
    assert second.slept_s == pytest.approx(3.5)
    lines = [r.getMessage() for r in caplog.records if r.name == "wallapop.requests"]
    assert "slept=-" in lines[0]
    assert "pause=5.50s slept=3.50s" in lines[1]
    from domain.entities.request_run import RunStatusReport

    summary = RunStatusReport.from_stop(
        None,
        requests_made=2,
        requests_refused=0,
        request_budget=10,
        searches_not_run=0,
        timings=p.timings,
    ).pause_summary
    assert summary is not None
    assert (summary.minimum, summary.maximum, summary.count) == (
        pytest.approx(3.5),
        pytest.approx(3.5),
        1,
    )
