"""7-1: [pricing] method = "undercut_cheapest": configuration, composition, templates.

- The code default stays the median (neutral).
- undercut_min_listings (K) and undercut_step must be chosen explicitly, like
  group_selection for "typical": the rule is never applied with values the user
  did not choose.
- No double discount: the undercut already goes inside the rule, so the
  economics quick-sale discount must be 0 in every currency.
- Fields of one method are refused with another.
"""

import re
import tomllib
from decimal import Decimal
from pathlib import Path

import pytest

from domain.value_objects.undercut_price import UndercutPriceParameters
from infrastructure.estimators.undercut_market_price_estimator import (
    UndercutMarketPriceEstimator,
)
from infrastructure.outliers.resale_outlier_removal import ResaleOutlierRemoval
from presentation.cli.config import PricingConfig
from presentation.cli.config_loader import AppConfigLoadError
from presentation.cli.cost_assumptions import CostAssumptions, PriceMethodAssumption
from presentation.cli.json_report import build_json_report
from presentation.cli.terminal_report import render_terminal_report
from tests.unit.test_cli_config_loader import VALID_TOML
from tests.unit.test_cli_pricing_config import _load, _scanners
from tests.unit.test_cli_terminal_report import _report_data

pytestmark = pytest.mark.unit

D = Decimal
ROOT = Path(__file__).parents[2]
NO_QUICK_SALE = VALID_TOML.replace(
    'quick_sale_discount_per_item = "1.50"', 'quick_sale_discount_per_item = "0.00"'
)
UNDERCUT = (
    '\n[pricing]\nmethod = "undercut_cheapest"\nundercut_min_listings = 3\nundercut_step = "0.50"\n'
)
DOUBLE_DISCOUNT = (
    "con method = 'undercut_cheapest' la rebaja por venta rapida "
    '(quick_sale_discount_per_item) debe ser "0.00": la rebaja ya va en la regla'
)
UNDERCUT_LINE = (
    "Price method: undercut_cheapest, the 2nd cheapest without risk (a cheapest alone is "
    "ignored), 0.50 below with >= 3 at that price (tie +/-0.10)\n"  # review: no fixed EUR
)


def _error(tmp_path: Path, contents: str) -> str:
    with pytest.raises(AppConfigLoadError) as error:
        _load(tmp_path, contents)
    return str(error.value)


def test_code_default_stays_the_median() -> None:
    assert PricingConfig().method == "median"
    assert PricingConfig().undercut_parameters() == UndercutPriceParameters(
        low_junk_ratio=D("0.50"), many_listings=3, undercut_step=D("0.50"), tie_tolerance=D("0.10")
    )


def test_undercut_composes_the_rule_on_both_routes(tmp_path: Path) -> None:
    config = _load(tmp_path, NO_QUICK_SALE + UNDERCUT)
    individual, lot = _scanners(config)
    assert individual.market_estimator is lot.market_estimator
    assert individual.outlier_removal is lot.outlier_removal
    assert isinstance(individual.market_estimator, UndercutMarketPriceEstimator)
    assert isinstance(individual.outlier_removal, ResaleOutlierRemoval)
    assert individual.market_estimator.parameters == config.pricing.undercut_parameters()
    assert individual.outlier_removal.parameters.low_junk_ratio == D("0.50")


def test_undercut_parameters_are_read(tmp_path: Path) -> None:
    config = _load(
        tmp_path,
        NO_QUICK_SALE + '\n[pricing]\nmethod = "undercut_cheapest"\nundercut_min_listings = 4\n'
        'undercut_step = "1.00"\nanchor_tie_tolerance = "0.01"\nlow_junk_ratio = "0.40"\n',
    )
    assert config.pricing.undercut_parameters() == UndercutPriceParameters(
        low_junk_ratio=D("0.40"), many_listings=4, undercut_step=D("1.00"), tie_tolerance=D("0.01")
    )


@pytest.mark.parametrize("missing", ["undercut_min_listings", "undercut_step"])
def test_k_and_step_must_be_chosen_explicitly(tmp_path: Path, missing: str) -> None:
    section = "\n".join(line for line in UNDERCUT.splitlines() if not line.startswith(missing))
    message = _error(tmp_path, NO_QUICK_SALE + section + "\n")
    assert (
        "con method = 'undercut_cheapest' debes elegir undercut_min_listings y undercut_step"
        in message
    )


def test_quick_sale_discount_must_be_zero_with_undercut(tmp_path: Path) -> None:
    assert DOUBLE_DISCOUNT in _error(tmp_path, VALID_TOML + UNDERCUT)


def test_quick_sale_discount_is_checked_in_every_currency(tmp_path: Path) -> None:
    second = (
        '\n[[economics.currencies]]\ncurrency = "GBP"\nquick_sale_discount_per_item = "0.40"\n'
        'fixed_selling_cost_per_item = "0.75"\nacquisition_overhead = "2.00"\n'
        'individual_min_net_profit = "10.00"\nlot_min_net_profit = "15.00"\n'
    )
    contents = NO_QUICK_SALE.replace("\n[output]", second + "\n[output]") + UNDERCUT
    message = _error(tmp_path, contents)
    assert DOUBLE_DISCOUNT in message
    assert "GBP" in message


def test_typical_keeps_its_quick_sale_discount(tmp_path: Path) -> None:
    config = _load(
        tmp_path,
        VALID_TOML + '\n[pricing]\nmethod = "typical"\ngroup_selection = "cheapest_supported"\n',
    )
    assert config.economics.currencies[0].quick_sale_discount_per_item == D("1.50")


@pytest.mark.parametrize(
    ("section", "message"),
    [
        (
            "\n[pricing]\nundercut_min_listings = 3\n",
            'undercut_min_listings only apply to method = "undercut_cheapest"',
        ),
        (
            '\n[pricing]\nmethod = "typical"\ngroup_selection = "largest"\nundercut_step = "0.50"\n',
            'undercut_step only apply to method = "undercut_cheapest"',
        ),
        (
            UNDERCUT + 'group_selection = "largest"\n',
            'group_selection only apply to method = "typical"',
        ),
        (
            UNDERCUT + 'window_pct = "0.05"\n',
            'window_pct only apply to method = "typical"',
        ),
        (UNDERCUT.replace("= 3", "= 1"), "many_listings"),
        (UNDERCUT.replace('"0.50"', '"0"'), "undercut_step"),
        (UNDERCUT + 'anchor_tie_tolerance = "-0.01"\n', "tie_tolerance"),
        (UNDERCUT.replace('"0.50"', "0.5"), "undercut_step"),
    ],
)
def test_invalid_undercut_sections_are_refused(tmp_path: Path, section: str, message: str) -> None:
    assert message in _error(tmp_path, NO_QUICK_SALE + section)


# --- report header -----------------------------------------------------------


def test_price_method_assumption_carries_the_undercut_parameters(tmp_path: Path) -> None:
    config = _load(tmp_path, NO_QUICK_SALE + UNDERCUT)
    assumption = PriceMethodAssumption.from_pricing(config.pricing)
    assert assumption.method == "undercut_cheapest"
    assert assumption.parameters is None
    assert assumption.undercut == config.pricing.undercut_parameters()


def test_header_and_json_describe_the_rule(tmp_path: Path) -> None:
    config = _load(tmp_path, NO_QUICK_SALE + UNDERCUT)
    assumptions = CostAssumptions.from_economics(config.economics, config.pricing)
    data = _report_data()
    report = render_terminal_report(data.generation, data.execution, cost_assumptions=assumptions)
    header = report[: report.index("\n\n") + 1]
    assert UNDERCUT_LINE in header
    payload = build_json_report(data.generation, data.execution, cost_assumptions=assumptions)
    assert payload["cost_assumptions"]["price_method"] == {
        "method": "undercut_cheapest",
        "low_junk_ratio": "0.50",
        "undercut_min_listings": 3,
        "undercut_step": "0.50",
        "anchor_tie_tolerance": "0.10",
        "min_sample": 4,
    }


# --- templates ---------------------------------------------------------------


@pytest.mark.parametrize("name", ["config.example.toml", "config.discovery.example.toml"])
def test_templates_use_the_user_rule_without_double_discount(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    data = tomllib.loads(text)
    assert data["pricing"] == {
        "method": "undercut_cheapest",
        "low_junk_ratio": "0.50",
        "undercut_min_listings": 3,
        "undercut_step": "0.50",
        "anchor_tie_tolerance": "0.10",
    }
    for currency in data["economics"]["currencies"]:
        assert currency["quick_sale_discount_per_item"] == "0.00"
    assert re.search(r"miro el mas barato; si esta solo", text)
