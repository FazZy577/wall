"""1B-3: terminal and JSON reports show unknown lot content and the MAYBE cap."""

import json
from dataclasses import replace

import pytest

from domain.entities.lot_opportunity import LotReasonCode
from domain.interfaces.arbitrage_opportunity_detector import Recommendation
from presentation.cli.json_report import build_json_report
from presentation.cli.terminal_report import render_terminal_report
from tests.unit.test_cli_terminal_report import _report_data

pytestmark = pytest.mark.unit

BASE_LOT_BLOCK = (
    "LOT OPPORTUNITIES\n"
    "1. Lote GTA V + RDR2\n"
    "   Listing ID: lot-1\n"
    "   URL: https://example.test/lot-1\n"
    "   Lot price: 20.00 EUR\n"
    "   Detected games: 2\n"
    "   Valued games: 2\n"
    "   Valuation failures: 0\n"
    "   Complete valuation: Yes\n"
    "   Detected game identities:\n"
    "   - Grand Theft Auto V / PS4\n"
    "   - Red Dead Redemption 2 / PS4\n"
    "   Game valuations:\n"
    "   - Grand Theft Auto V / PS4: 1 unit(s), 15.00 EUR, confidence 0.72, "
    "observations 12, outliers removed 2\n"
    "   - Red Dead Redemption 2 / PS4: 1 unit(s), 15.00 EUR, confidence 0.72, "
    "observations 12, outliers removed 2\n"
    "   Opportunity status: Produced\n"
    "   Total market value: 30.00 EUR\n"
    # 2C: cost breakdown lines (fixture breakdown, no cost assumptions passed).
    "   Purchase: 20.00 + Protection 0.00 + shipping 0.00 + overhead 2.00 = 22.00 EUR\n"
    "   Selling: expected revenue 27.00 - fees 2.70 - fixed 1.50 - buffer 1.35 = 21.45 EUR\n"
    "   Net profit: 4.50 EUR\n"
    "   Net margin: 16.67%\n"
    "   Net ROI: 20.45%\n"
    "   Aggregate confidence: 0.72\n"
    "   Recommendation: MAYBE\n"
    "   Reason code: fair_value_lot\n"
    "   Opportunity score: 61.20\n"
)
OLD_LOT_KEYS = {
    "listing_id",
    "title",
    "url",
    "lot_price",
    "detected_games",
    "valued_games",
    "valuation_failures",
    "is_complete",
    "game_valuations",
    "opportunity",
}
OLD_OPPORTUNITY_KEYS = {
    "estimated_value",
    "net_profit",
    "margin",
    "roi",
    "confidence",
    "recommendation",
    "reason_code",
    "opportunity_score",
    "currency",
}


def _with_extras(
    extras: tuple[str, ...], count: int, *, buy_blocked: bool, title: str | None = None
):
    data = _report_data()
    lot = data.execution.lot_results[0]
    opportunity = replace(
        lot.opportunity,
        recommendation=Recommendation.MAYBE,
        reason=LotReasonCode.UNKNOWN_CONTENT_CAPPED,
        unknown_extras=extras,
        unknown_extra_count=count,
        buy_blocked_by_unknown_content=buy_blocked,
    )
    listing = lot.listing if title is None else replace(lot.listing, title=title)
    capped = replace(
        lot,
        listing=listing,
        opportunity=opportunity,
        is_complete=False,
        unknown_extras=extras,
        unknown_extra_count=count,
    )
    execution = replace(data.execution, lot_results=(capped,))
    return data.generation, execution


def _lot_block(report: str) -> str:
    start = report.index("LOT OPPORTUNITIES")
    end = report.index("\n\n", start)
    return report[start : end + 1]


def test_terminal_lot_without_extras_is_unchanged():
    data = _report_data()
    assert _lot_block(render_terminal_report(data.generation, data.execution)) == BASE_LOT_BLOCK


def test_terminal_capped_lot_that_would_have_been_buy():
    generation, execution = _with_extras(("FIFA 19",), 1, buy_blocked=True)
    block = _lot_block(render_terminal_report(generation, execution))
    expected = BASE_LOT_BLOCK.replace(
        "   Complete valuation: Yes\n",
        "   Complete valuation: No (unknown content pending)\n"
        "   Known games valued: 2/2\n"
        "   Unknown content: 1 item(s) valued at 0.00 EUR\n"
        "   - FIFA 19\n",
    ).replace(
        "   Recommendation: MAYBE\n   Reason code: fair_value_lot\n",
        "   Recommendation: MAYBE (capped: unknown content)\n"
        "   Would be BUY without unknown content - review manually\n"
        "   Reason code: unknown_content_capped\n",
    )
    assert block == expected


def test_terminal_capped_lot_without_buy_signal():
    generation, execution = _with_extras(("Lote 4 juegos PS4",), 2, buy_blocked=False)
    block = _lot_block(render_terminal_report(generation, execution))
    assert "   Unknown content: 2 item(s) valued at 0.00 EUR\n   - Lote 4 juegos PS4\n" in block
    assert "   Known games valued: 2/2\n" in block
    assert "   Recommendation: MAYBE (capped: unknown content)\n" in block
    assert "Would be BUY" not in block


def test_terminal_neutralizes_hostile_fragments_and_titles():
    long_fragment = "Z" * 500
    generation, execution = _with_extras(
        ("\x1b[2JFIFA\r19", long_fragment),
        2,
        buy_blocked=True,
        title="Lote\x1b]0;pwned\x07 PS4\r\x1b[1A",
    )
    report = render_terminal_report(generation, execution)
    block = _lot_block(report)
    assert "\x1b" not in report and "\r" not in report and "\x07" not in report
    assert "   - [2JFIFA 19\n" in block
    assert f"   - {'Z' * 77}...\n" in block
    assert [len(line) for line in block.splitlines() if line.startswith("   - Z")] == [5 + 80]
    assert "1. Lote ]0;pwned PS4 [1A\n" in block


def test_json_adds_unknown_content_fields_and_keeps_old_ones():
    data = _report_data()
    clean = json.loads(json.dumps(build_json_report(data.generation, data.execution)))
    lot = clean["lot_results"][0]
    assert set(lot) >= OLD_LOT_KEYS and set(lot["opportunity"]) >= OLD_OPPORTUNITY_KEYS
    assert lot["valuation_complete"] is True
    assert lot["unknown_extras"] == [] and lot["unknown_extra_count"] == 0
    assert lot["opportunity"]["buy_blocked_by_unknown_content"] is False
    assert (
        clean["schema_version"] == 5
    )  # ROB-3: 4 adds url/searches per listing, igdb per search, warnings; 7-1: 5 adds price_rule

    generation, execution = _with_extras(("FIFA 19",), 1, buy_blocked=True)
    capped = json.loads(json.dumps(build_json_report(generation, execution)))["lot_results"][0]
    assert set(capped) >= OLD_LOT_KEYS
    assert capped["is_complete"] is False and capped["valuation_complete"] is True
    assert capped["unknown_extras"] == ["FIFA 19"] and capped["unknown_extra_count"] == 1
    assert capped["opportunity"]["recommendation"] == "maybe"
    assert capped["opportunity"]["reason_code"] == "unknown_content_capped"
    assert capped["opportunity"]["buy_blocked_by_unknown_content"] is True


def test_json_keeps_hostile_fragments_complete_and_escaped():
    long_fragment = "Z" * 500
    generation, execution = _with_extras(("\x1b[2JFIFA\r19", long_fragment), 2, buy_blocked=False)
    encoded = json.dumps(
        build_json_report(generation, execution), ensure_ascii=False, allow_nan=False
    )
    assert "\x1b" not in encoded and "\r" not in encoded
    assert "\\u001b[2JFIFA\\r19" in encoded
    lot = json.loads(encoded)["lot_results"][0]
    assert lot["unknown_extras"] == ["\x1b[2JFIFA\r19", long_fragment]
    assert lot["opportunity"]["buy_blocked_by_unknown_content"] is False
