"""7-1: per game, the terminal and the JSON say how the undercut rule priced it.

Anchor, cheapest (and whether it was ignored), listings at the anchor price, K,
the decision (match / undercut), the anchor set size, small sample, fallback and
the confidence. Other methods write "price_rule": null and no terminal line.
JSON schema 5 (4 + price_rule).
"""

from dataclasses import replace
from decimal import Decimal

import pytest

from domain.entities.game_valuation import GameValuation
from domain.interfaces.market_price_estimator import EstimationStrategy
from domain.value_objects.undercut_price import (
    DEFAULT_UNDERCUT_PRICE_PARAMETERS,
    AnchorCandidate,
    select_undercut_price,
)
from presentation.cli.json_report import REPORT_SCHEMA_VERSION, build_json_report
from presentation.cli.json_report import _valuation_mapping as valuation_mapping
from presentation.cli.terminal_report import _render_game_valuation as render_game_valuation
from tests.unit.test_cli_terminal_report import _report_data, _valuation

pytestmark = pytest.mark.unit

D = Decimal


def _undercut_valuation(*prices: str, excluded: tuple[str, ...] = ()) -> GameValuation:
    data = _report_data()
    game = data.execution.lot_results[0].game_valuations[0].game
    candidates = [AnchorCandidate(D(p)) for p in prices]
    candidates += [AnchorCandidate(D(p), excluded=True) for p in excluded]
    rule = select_undercut_price(candidates, D("0.01"), DEFAULT_UNDERCUT_PRICE_PARAMETERS)
    valuation = _valuation(game, str(rule.price))
    estimate = replace(
        valuation.market_price_estimate,
        strategy=EstimationStrategy.UNDERCUT_CHEAPEST,
        price_rule=rule,
        confidence_score=0.62,
    )
    return replace(valuation, market_price_estimate=estimate, confidence_score=0.62)


def _line(valuation: GameValuation) -> list[str]:
    lines: list[str] = []
    render_game_valuation(lines, valuation)
    return lines


def test_schema_version_is_5() -> None:
    assert REPORT_SCHEMA_VERSION == 5


def test_median_valuation_has_null_price_rule_and_no_extra_line() -> None:
    data = _report_data()
    valuation = data.execution.lot_results[0].game_valuations[0]
    assert valuation_mapping(valuation)["price_rule"] is None
    assert len(_line(valuation)) == 1
    payload = build_json_report(data.generation, data.execution)
    assert payload["schema_version"] == 5
    for lot in payload["lot_results"]:
        for item in lot["game_valuations"]:
            assert item["price_rule"] is None


def test_match_with_the_cheapest_alone_ignored() -> None:
    valuation = _undercut_valuation("10", "12", "12", "13", "15")
    assert valuation_mapping(valuation)["price_rule"] == {
        "method": "undercut_cheapest",
        "anchor": "12",
        "cheapest": "10",
        "cheapest_ignored": True,
        "anchor_count": 2,
        "many_listings": 3,
        "decision": "match",
        "undercut_step": "0.50",
        "anchor_set_size": 5,
        "excluded_condition_risk": 0,
        "small_sample": False,
        "fallback": False,
        "confidence": 0.62,
    }
    lines = _line(valuation)
    assert lines[1] == (
        "     Price rule: anchor 12.00 EUR (cheapest 10.00 EUR alone, ignored), "
        "2 at that price (K 3) -> match; anchor set 5, confidence 0.62"
    )


def test_undercut_small_sample_and_exclusions_are_shown() -> None:
    valuation = _undercut_valuation("15", "15", "15", excluded=("9",))
    rule = valuation_mapping(valuation)["price_rule"]
    assert isinstance(rule, dict)
    assert rule["decision"] == "undercut"
    assert rule["excluded_condition_risk"] == 1
    assert rule["small_sample"] is True
    assert _line(valuation)[1] == (
        "     Price rule: anchor 15.00 EUR, 3 at that price (K 3) -> undercut 0.50 EUR; "
        "anchor set 3, 1 left out (condition risk), SMALL SAMPLE (< 4), confidence 0.62"
    )


def test_fallback_is_shown() -> None:
    valuation = _undercut_valuation("20")
    assert _line(valuation)[1] == (
        "     Price rule: anchor 20.00 EUR, 1 at that price (K 3) -> match; "
        "anchor set 1, SMALL SAMPLE (< 4), FALLBACK (fewer than 2 to compare), confidence 0.62"
    )
