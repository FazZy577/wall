"""3P-2: [pricing] configuration, composition and neutrality of the median default."""

import re
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest

from application.use_cases.default_lot_opportunity_scanner import DefaultLotOpportunityScanner
from application.use_cases.default_opportunity_scanner import DefaultOpportunityScanner
from domain.interfaces.market_price_estimator import ConfidenceLevel, ReasonCode
from domain.value_objects.typical_price import (
    DEFAULT_TYPICAL_PRICE_PARAMETERS,
    GroupSelection,
    TypicalPriceParameters,
)
from infrastructure.estimators.default_market_price_estimator import (
    DefaultMarketPriceEstimator,
)
from infrastructure.estimators.typical_market_price_estimator import (
    TypicalMarketPriceEstimator,
)
from infrastructure.outliers.default_outlier_removal import DefaultOutlierRemoval
from infrastructure.outliers.resale_outlier_removal import ResaleOutlierRemoval
from infrastructure.statistics.default_price_statistics import DefaultPriceStatistics
from presentation.cli.composition import build_operational_runtime
from presentation.cli.config import AppConfig, PricingConfig
from presentation.cli.config_loader import AppConfigLoadError, load_app_config
from tests.integration.test_typical_price_calibration import _former_typical_example
from tests.unit.test_cli_composition import _FakeMarketplaceSearch
from tests.unit.test_cli_config_loader import VALID_TOML
from tests.unit.test_typical_market_price_estimator import _dataset

pytestmark = pytest.mark.unit

D = Decimal
ROOT = Path(__file__).parents[2]
# 3-commit: an otherwise valid typical section (group_selection is mandatory).
TYPICAL = 'method = "typical"\ngroup_selection = "cheapest_supported"\n'
MISSING_GROUP = (
    "con method = 'typical' debes elegir group_selection: 'cheapest_supported' o 'largest'"
)


def _load(tmp_path: Path, contents: str) -> AppConfig:
    path = tmp_path / "config.toml"
    path.write_text(contents, encoding="utf-8")
    return load_app_config(path)


def _scanners(config: AppConfig) -> tuple[DefaultOpportunityScanner, DefaultLotOpportunityScanner]:
    orchestrator = build_operational_runtime(config, _FakeMarketplaceSearch()).search_orchestrator
    individual = cast(DefaultOpportunityScanner, orchestrator.opportunity_scanner)  # type: ignore[attr-defined]
    lot = cast(DefaultLotOpportunityScanner, orchestrator.lot_opportunity_scanner)  # type: ignore[attr-defined]
    return individual, lot


# --- defaults ------------------------------------------------------------------


def test_pricing_defaults_to_the_median_in_code_and_schema(tmp_path: Path) -> None:
    assert PricingConfig().method == "median"
    assert PricingConfig.model_fields["method"].default == "median"
    assert PricingConfig.model_fields["group_selection"].default == "largest"
    config = _load(tmp_path, VALID_TOML)
    assert config.pricing == PricingConfig()
    assert config.pricing.typical_parameters() == DEFAULT_TYPICAL_PRICE_PARAMETERS


def test_median_composes_exactly_the_former_components(tmp_path: Path) -> None:
    for scanner in _scanners(_load(tmp_path, VALID_TOML)):
        assert type(scanner.outlier_removal) is DefaultOutlierRemoval
        assert type(scanner.market_estimator) is DefaultMarketPriceEstimator


def test_median_valuation_numbers_are_those_of_before_3p2(tmp_path: Path) -> None:
    # Oracle computed with the pre-3P-2 code on the same dataset.
    individual, _ = _scanners(_load(tmp_path, VALID_TOML))
    statistics = DefaultPriceStatistics()
    dataset = _dataset("1", "19", "19", "20", "20", "20", "20", "24", "24", "60")
    result = individual.outlier_removal.remove_outliers(dataset, statistics.calculate(dataset))
    clean = result.clean_dataset
    estimate = individual.market_estimator.estimate(
        clean, statistics.calculate(clean), result.removed_count
    )
    assert estimate.estimated_price == D("20")
    assert estimate.confidence_score == 0.36
    assert estimate.confidence_level is ConfidenceLevel.LOW
    assert estimate.reason_code is ReasonCode.HIGH_VOLATILITY
    assert (estimate.sample_size, estimate.observations_removed) == (8, 2)
    assert (estimate.minimum_price, estimate.maximum_price, estimate.iqr) == (
        D("19"),
        D("24"),
        D("3.75"),
    )
    assert estimate.standard_deviation == D("2.052872551885702008670341870")
    assert estimate.coefficient_of_variation == 0.09893361695834708
    assert estimate.support_count is None


# --- typical ---------------------------------------------------------------------


def test_typical_composes_the_reseller_pipeline_on_both_routes(tmp_path: Path) -> None:
    # 3-commit: group_selection is mandatory with "typical" (was omitted here).
    config = _load(
        tmp_path, VALID_TOML + '\n[pricing]\nmethod = "typical"\ngroup_selection = "largest"\n'
    )
    individual, lot = _scanners(config)
    assert individual.outlier_removal is lot.outlier_removal
    assert individual.market_estimator is lot.market_estimator
    assert isinstance(individual.outlier_removal, ResaleOutlierRemoval)
    assert isinstance(individual.market_estimator, TypicalMarketPriceEstimator)
    assert individual.market_estimator.parameters == DEFAULT_TYPICAL_PRICE_PARAMETERS
    assert individual.outlier_removal.parameters == DEFAULT_TYPICAL_PRICE_PARAMETERS


def test_typical_parameters_are_read_as_decimals(tmp_path: Path) -> None:
    config = _load(
        tmp_path,
        VALID_TOML
        + "\n[pricing]\n"
        + 'method = "typical"\nlow_junk_ratio = "0.40"\nwindow_pct = "0.10"\n'
        + 'window_min_eur = "1.00"\nmin_support = 4\ngroup_selection = "cheapest_supported"\n',
    )
    assert config.pricing.typical_parameters() == TypicalPriceParameters(
        D("0.40"), D("0.10"), D("1.00"), 4, GroupSelection.CHEAPEST_SUPPORTED
    )
    individual, _ = _scanners(config)
    assert individual.market_estimator.parameters.window_min == D("1.00")  # type: ignore[attr-defined]


def test_typical_requires_an_explicit_group_selection(tmp_path: Path) -> None:
    # Never price with a group strategy the user did not choose.
    for pricing in ('method = "typical"\n', 'method = "typical"\nmin_support = 3\n'):
        with pytest.raises(AppConfigLoadError, match=re.escape(MISSING_GROUP)):
            _load(tmp_path, VALID_TOML + "\n[pricing]\n" + pricing)
    with pytest.raises(ValueError, match=re.escape(MISSING_GROUP)):
        PricingConfig(method="typical")


@pytest.mark.parametrize("selection", ["cheapest_supported", "largest"])
def test_typical_accepts_either_explicit_group_selection(tmp_path: Path, selection: str) -> None:
    pricing = 'method = "typical"\ngroup_selection = "' + selection + '"\n'
    config = _load(tmp_path, VALID_TOML + "\n[pricing]\n" + pricing)
    assert config.pricing.typical_parameters().group_selection is GroupSelection(selection)


@pytest.mark.parametrize(
    ("pricing", "message"),
    [
        ('method = "median"\ngroup_selection = "cheapest_supported"\n', "only apply to method"),
        ('method = "median"\n', None),
        ("", None),
    ],
)
def test_median_still_forbids_group_selection(
    tmp_path: Path, pricing: str, message: str | None
) -> None:
    if message is None:
        assert _load(tmp_path, VALID_TOML + "\n[pricing]\n" + pricing).pricing.method == "median"
        return
    with pytest.raises(AppConfigLoadError, match=message):
        _load(tmp_path, VALID_TOML + "\n[pricing]\n" + pricing)


@pytest.mark.parametrize(
    ("pricing", "message"),
    [
        ('method = "mode"\n', "method"),
        (
            TYPICAL + "low_junk_ratio = 0.5\n",
            "low_junk_ratio must be provided as a string",
        ),
        (TYPICAL + "window_pct = 0.05\n", "window_pct must be provided as a string"),
        (
            TYPICAL + "window_min_eur = 0.5\n",
            "window_min_eur must be provided as a string",
        ),
        (TYPICAL + 'low_junk_ratio = "0"\n', "low_junk_ratio"),
        (TYPICAL + 'low_junk_ratio = "1.5"\n', "low_junk_ratio"),
        (TYPICAL + 'window_pct = "-0.01"\n', "window_pct"),
        (TYPICAL + 'window_pct = "1"\n', "window_pct"),
        (TYPICAL + 'window_min_eur = "-1"\n', "window_min"),
        (TYPICAL + 'window_min_eur = "abc"\n', "window_min_eur"),
        (TYPICAL + "min_support = 0\n", "min_support"),
        (TYPICAL + "min_support = true\n", "min_support"),
        (TYPICAL + 'min_support = "3"\n', "min_support"),
        (TYPICAL + 'window = "0.05"\n', "window"),
        ('method = "typical"\ngroup_selection = "smallest"\n', "group_selection"),
        ('method = "typical"\ngroup_selection = 1\n', "group_selection"),
        ('group_selection = "largest"\n', "only apply to method"),
        ('window_pct = "0.05"\n', "only apply to method"),
        ('method = "median"\nmin_support = 3\n', "only apply to method"),
    ],
)
def test_invalid_pricing_is_rejected(tmp_path: Path, pricing: str, message: str) -> None:
    with pytest.raises(AppConfigLoadError, match=message):
        _load(tmp_path, VALID_TOML + "\n[pricing]\n" + pricing)


@pytest.mark.parametrize("example", ["config.example.toml", "config.discovery.example.toml"])
def test_examples_use_the_typical_price(tmp_path: Path, example: str) -> None:
    """Name kept on purpose (tests are never deleted or renamed away): since 7-1 it
    checks that the examples use undercut_cheapest and that the typical section
    they carried still loads; test_review_fixes_7_1.py checks that the templates
    still document the typical option."""
    # 7-1 (rewritten): the examples moved to the user's rule ("undercut_cheapest",
    # quick-sale discount 0.00; see test_cli_undercut_pricing_config.py). The
    # typical section they carried from 3P-2 still loads as before, with its 0.50.
    contents = (ROOT / example).read_text(encoding="utf-8")
    assert "PENDIENTE" not in contents
    assert _load(tmp_path, contents).pricing.method == "undercut_cheapest"
    config = _load(tmp_path, _former_typical_example())
    assert config.pricing.method == "typical"
    assert config.pricing.group_selection == "cheapest_supported"
    assert config.pricing.typical_parameters() == replace(
        DEFAULT_TYPICAL_PRICE_PARAMETERS, group_selection=GroupSelection.CHEAPEST_SUPPORTED
    )
    assert config.economics.currencies[0].quick_sale_discount_per_item == D("0.50")
