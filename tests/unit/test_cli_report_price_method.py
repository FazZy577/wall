"""3P-2: the COST ASSUMPTIONS header and the JSON say which price method was used."""

import json
from pathlib import Path

import pytest

from presentation.cli.config import AppConfig, PricingConfig
from presentation.cli.config_loader import load_app_config
from presentation.cli.cost_assumptions import CostAssumptions, PriceMethodAssumption
from presentation.cli.json_report import build_json_report
from presentation.cli.terminal_report import render_terminal_report
from tests.integration.test_typical_price_calibration import _former_typical_example
from tests.unit.test_cli_config_loader import VALID_TOML
from tests.unit.test_cli_terminal_report import _report_data

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[2]
TYPICAL_LINE = (
    "Price method: typical, cheapest supported group (+/-5 %, min. 0.50 EUR, support >= 3)\n"
)


def _config(tmp_path: Path, contents: str) -> AppConfig:
    path = tmp_path / "config.toml"
    path.write_text(contents, encoding="utf-8")
    return load_app_config(path)


def _assumptions(tmp_path: Path, contents: str) -> CostAssumptions:
    config = _config(tmp_path, contents)
    return CostAssumptions.from_economics(config.economics, config.pricing)


def _header(assumptions: CostAssumptions) -> str:
    data = _report_data()
    report = render_terminal_report(data.generation, data.execution, cost_assumptions=assumptions)
    return report[: report.index("\n\n") + 1]


def test_price_method_defaults_to_the_median() -> None:
    for pricing in (PricingConfig(), None):
        assumption = PriceMethodAssumption.from_pricing(pricing)
        assert assumption.method == "median"
        assert assumption.parameters is None


def test_header_shows_median_by_default(tmp_path: Path) -> None:
    header = _header(_assumptions(tmp_path, VALID_TOML))
    assert "Price method: median\n" in header
    assert "typical" not in header


def test_header_shows_typical_with_its_parameters(tmp_path: Path) -> None:
    # 7-1: the examples moved to "undercut_cheapest"; typical, as they carried it.
    contents = _former_typical_example()
    header = _header(_assumptions(tmp_path, contents))
    assert TYPICAL_LINE in header
    lines = header.splitlines()
    lot_thresholds = "Lot BUY thresholds: margin >= 25.00%, confidence >= 0.50"
    assert lines.index(TYPICAL_LINE.rstrip("\n")) == lines.index(lot_thresholds) + 1


def test_header_reflects_custom_parameters(tmp_path: Path) -> None:
    contents = VALID_TOML + (
        '\n[pricing]\nmethod = "typical"\nwindow_pct = "0.10"\n'
        'window_min_eur = "1.00"\nmin_support = 4\ngroup_selection = "cheapest_supported"\n'
    )
    header = _header(_assumptions(tmp_path, contents))
    assert (
        "Price method: typical, cheapest supported group (+/-10 %, min. 1.00 EUR, support >= 4)\n"
    ) in header


def test_json_carries_the_price_method(tmp_path: Path) -> None:
    data = _report_data()
    # 7-1: the examples moved to "undercut_cheapest"; typical, as they carried it.
    contents = _former_typical_example()
    typical = json.loads(
        json.dumps(
            build_json_report(data.generation, data.execution, _assumptions(tmp_path, contents))
        )
    )
    assert typical["cost_assumptions"]["price_method"] == {
        "method": "typical",
        "group_selection": "cheapest_supported",
        "low_junk_ratio": "0.50",
        "window_pct": "0.05",
        "window_min_eur": "0.50",
        "min_support": 3,
    }
    median = json.loads(
        json.dumps(
            build_json_report(data.generation, data.execution, _assumptions(tmp_path, VALID_TOML))
        )
    )
    assert median["cost_assumptions"]["price_method"] == {"method": "median"}
    assert (
        median["schema_version"] == 5
    )  # ROB-3: 4 adds url/searches per listing, igdb per search, warnings; 7-1: 5 adds price_rule
