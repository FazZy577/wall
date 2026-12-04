"""1B-3b: invisible and control characters are escaped in the JSON file, losslessly."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from domain.entities.lot_opportunity import LotReasonCode
from domain.interfaces.arbitrage_opportunity_detector import Recommendation
from presentation.cli.json_report import build_json_report, write_json_report
from tests.unit.test_cli_terminal_report import _report_data

pytestmark = pytest.mark.unit

MUST_ESCAPE = ("\x7f", "\x9b", "\u202e", "\u2066", "\u200b", "\ufeff", "\u2028", "\u2029")
KEPT = ("ñ", "é", "🎮", "游戏")
HOSTILE = "Lote" + "".join(MUST_ESCAPE) + " " + "".join(KEPT)


def _write(report, tmp_path: Path) -> str:
    path = tmp_path / "report.json"
    write_json_report(report, path, overwrite=False)
    return path.read_bytes().decode("utf-8")


def _hostile_report():
    data = _report_data()
    lot = data.execution.lot_results[0]
    opportunity = replace(
        lot.opportunity,
        recommendation=Recommendation.MAYBE,
        reason=LotReasonCode.UNKNOWN_CONTENT_CAPPED,
        unknown_extras=(HOSTILE,),
        unknown_extra_count=1,
    )
    capped = replace(
        lot,
        listing=replace(lot.listing, title=HOSTILE),
        opportunity=opportunity,
        is_complete=False,
        unknown_extras=(HOSTILE,),
        unknown_extra_count=1,
    )
    return build_json_report(data.generation, replace(data.execution, lot_results=(capped,)))


@pytest.mark.parametrize("character", MUST_ESCAPE, ids=lambda c: f"U+{ord(c):04X}")
def test_invisible_characters_never_reach_the_file(tmp_path, character):
    raw = _write(_hostile_report(), tmp_path)
    assert character not in raw
    assert f"\\u{ord(character):04x}" in raw


def test_visible_text_stays_readable(tmp_path):
    raw = _write(_hostile_report(), tmp_path)
    for text in KEPT:
        assert text in raw


def test_round_trip_is_exact(tmp_path):
    report = _hostile_report()
    raw = _write(report, tmp_path)
    loaded = json.loads(raw)
    assert loaded == json.loads(json.dumps(report))
    assert loaded["lot_results"][0]["unknown_extras"] == [HOSTILE]


def test_escaping_covers_the_whole_document(tmp_path):
    report = {
        "schema_version": 2,
        "message": HOSTILE,
        HOSTILE: [HOSTILE, {"nested": HOSTILE}],
    }
    raw = _write(report, tmp_path)
    assert not any(character in raw for character in MUST_ESCAPE)
    assert json.loads(raw) == report


def test_reports_without_such_characters_are_byte_identical(tmp_path):
    data = _report_data()
    report = build_json_report(data.generation, data.execution)
    previous = json.dumps(dict(report), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    assert _write(report, tmp_path) == previous


def test_lone_surrogates_are_escaped_instead_of_crashing_the_write(tmp_path):
    report = {"schema_version": 2, "message": "a\ud800b"}
    raw = _write(report, tmp_path)
    assert "\\ud800" in raw
    assert json.loads(raw) == report
