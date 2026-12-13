"""2B: acquisition costs and lot thresholds in the TOML configuration."""

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import cast

import pytest

from application.use_cases.default_opportunity_scanner import DefaultOpportunityScanner
from domain.entities.resale_economics import (
    AcquisitionCostModel,
    AcquisitionMode,
    ResaleEconomicPolicy,
)
from domain.value_objects.buyer_protection import (
    WALLAPOP_BUYER_PROTECTION_2026_12,
    BuyerProtectionFeeTable,
    ProtectionTier,
)
from infrastructure.analyzers.default_lot_opportunity_analyzer import (
    DefaultLotOpportunityAnalyzer,
)
from infrastructure.detectors.default_arbitrage_opportunity_detector import (
    DefaultArbitrageOpportunityDetector,
)
from presentation.cli.composition import build_operational_runtime
from presentation.cli.config import (
    AcquisitionConfig,
    AppConfig,
    CurrencyEconomicsConfig,
    EconomicsConfig,
)
from presentation.cli.config_loader import AppConfigLoadError, load_app_config
from tests.unit.test_cli_composition import _FakeMarketplaceSearch
from tests.unit.test_cli_config_loader import VALID_TOML

pytestmark = pytest.mark.unit

D = Decimal
ROOT = Path(__file__).parents[2]
OLD_TOML = VALID_TOML  # economics exactly as the examples were before 2B
THRESHOLD_ANCHOR = "individual_min_confidence_score = 0.50\n"
CURRENCY_ANCHOR = 'lot_min_net_profit = "15.00"\n'


def _load(tmp_path: Path, contents: str) -> AppConfig:
    path = tmp_path / "config.toml"
    path.write_text(contents, encoding="utf-8")
    return load_app_config(path)


def _toml(
    acquisition: str | None = None,
    *,
    economics_extra: str = "",
    currency_extra: str = 'acquisition_shipping_cost = "2.75"\n',
) -> str:
    contents = OLD_TOML.replace(THRESHOLD_ANCHOR, THRESHOLD_ANCHOR + economics_extra)
    contents = contents.replace(CURRENCY_ANCHOR, CURRENCY_ANCHOR + currency_extra)
    if acquisition is not None:
        contents += "\n[economics.acquisition]\n" + acquisition
    return contents


def _composed(config: AppConfig) -> tuple[ResaleEconomicPolicy, DefaultLotOpportunityAnalyzer]:
    runtime = build_operational_runtime(config, _FakeMarketplaceSearch())
    orchestrator = runtime.search_orchestrator
    scanner = cast(DefaultOpportunityScanner, orchestrator.opportunity_scanner)  # type: ignore[attr-defined]
    detector = cast(DefaultArbitrageOpportunityDetector, scanner.arbitrage_detector)
    lot_analyzer = cast(
        DefaultLotOpportunityAnalyzer,
        orchestrator.lot_opportunity_scanner.lot_analyzer,  # type: ignore[attr-defined]
    )
    assert detector.economic_policy is lot_analyzer.economic_policy
    return detector.economic_policy, lot_analyzer


def test_old_toml_loads_and_composes_exactly_as_before(tmp_path: Path) -> None:
    config = _load(tmp_path, OLD_TOML)
    assert config.economics.acquisition is None
    assert config.economics.currencies[0].acquisition_shipping_cost == D("0")
    assert config.economics.lot_min_net_profit_margin_percent == D("25.0")
    assert config.economics.lot_min_aggregate_confidence_score == 0.50
    policy, lot_analyzer = _composed(config)
    assert policy.acquisition == AcquisitionCostModel()
    assert policy.absolute_costs_by_currency["EUR"].acquisition_shipping_cost == D("0")
    assert lot_analyzer.min_net_profit_margin_percent == D("25.0")
    assert lot_analyzer.min_aggregate_confidence_score == 0.50
    breakdown = policy.calculate([D("20"), D("25"), D("15")], D("30.00"), "EUR")
    assert breakdown.total_acquisition_cost == D("32.00")
    assert breakdown.net_profit == D("12.925")


def test_shipping_mode_without_tiers_uses_the_calibrated_table(tmp_path: Path) -> None:
    config = _load(tmp_path, _toml('mode = "shipping"\n'))
    acquisition = config.economics.acquisition
    assert acquisition is not None
    model = acquisition.cost_model()
    assert model.mode is AcquisitionMode.SHIPPING
    assert model.protection is WALLAPOP_BUYER_PROTECTION_2026_12
    policy, _ = _composed(config)
    assert policy.acquisition == model
    assert policy.absolute_costs_by_currency["EUR"].acquisition_shipping_cost == D("2.75")


def test_in_person_mode_cancels_protection_and_shipping(tmp_path: Path) -> None:
    config = _load(tmp_path, _toml('mode = "in_person"\n'))
    acquisition = config.economics.acquisition
    assert acquisition is not None
    assert acquisition.cost_model() == AcquisitionCostModel(mode=AcquisitionMode.IN_PERSON)
    policy, _ = _composed(config)
    breakdown = policy.calculate([D("20")], D("30.00"), "EUR")
    assert (breakdown.protection_fee, breakdown.acquisition_shipping_cost) == (D("0"), D("0"))


def test_non_eur_currency_gets_shipping_but_no_protection(tmp_path: Path) -> None:
    usd = (
        '\n[[economics.currencies]]\ncurrency = "USD"\nquick_sale_discount_per_item = "1.50"\n'
        'fixed_selling_cost_per_item = "0.50"\nacquisition_overhead = "0.00"\n'
        'acquisition_shipping_cost = "3.00"\nindividual_min_net_profit = "10.00"\n'
        'lot_min_net_profit = "15.00"\n'
    )
    contents = _toml('mode = "shipping"\n').replace(
        "\n[economics.acquisition]", usd + "\n[economics.acquisition]"
    )
    policy, _ = _composed(_load(tmp_path, contents))
    breakdown = policy.calculate([D("20")], D("30.00"), "USD")
    assert breakdown.protection_fee == D("0")
    assert breakdown.acquisition_shipping_cost == D("3.00")


CUSTOM_TIERS = """mode = "shipping"
protection_rounding = "ROUND_HALF_UP"

[[economics.acquisition.protection_tiers]]
upper_bound = "20.00"
fixed_fee = "2.00"

[[economics.acquisition.protection_tiers]]
upper_bound = "1000.00"
base_fee = "1.00"
rate = "0.05"
"""


def test_custom_protection_table_is_built_from_the_toml(tmp_path: Path) -> None:
    acquisition = _load(tmp_path, _toml(CUSTOM_TIERS)).economics.acquisition
    assert acquisition is not None
    expected = BuyerProtectionFeeTable(
        tiers=(
            ProtectionTier(upper_bound=D("20.00"), fixed_fee=D("2.00")),
            ProtectionTier(upper_bound=D("1000.00"), base_fee=D("1.00"), rate=D("0.05")),
        ),
        rounding=ROUND_HALF_UP,
    )
    protection = acquisition.cost_model().protection
    assert protection == expected
    assert protection is not None
    assert protection.fee_for(D("30.10")) == D("2.51")  # 2.505 rounded half up


@pytest.mark.parametrize(
    ("acquisition", "currency_extra", "message"),
    [
        (
            'mode = "shipping"\n',
            "acquisition_shipping_cost = 2.75\n",
            "acquisition_shipping_cost must be provided as a string",
        ),
        (
            'mode = "shipping"\n',
            'acquisition_shipping_cost = "-1"\n',
            "acquisition_shipping_cost must be non-negative",
        ),
        ('mode = "by_courier"\n', "", "mode"),
        ('protection_rounding = "ROUND_DOWN"\n', "", "mode"),
        (
            'mode = "shipping"\nprotection_rounding = "ROUND_DOWN"\n',
            "",
            "protection_rounding requires protection_tiers",
        ),
        (
            'mode = "in_person"\nprotection_rounding = "ROUND_DOWN"\n',
            "",
            "protection_rounding requires protection_tiers",
        ),
        ('mode = "shipping"\nshipping_cost = "2.75"\n', "", "shipping_cost"),
        ('mode = "shipping"\noverhead = "1.00"\n', "", "overhead"),
    ],
    ids=[
        "float-shipping",
        "negative-shipping",
        "unknown-mode",
        "missing-mode",
        "rounding-without-tiers",
        "rounding-in-person",
        "shipping-is-per-currency",
        "no-second-overhead",
    ],
)
def test_invalid_acquisition_settings_are_rejected(
    tmp_path: Path, acquisition: str, currency_extra: str, message: str
) -> None:
    with pytest.raises(AppConfigLoadError, match=message):
        _load(tmp_path, _toml(acquisition, currency_extra=currency_extra))


def test_shipping_cost_without_an_explicit_acquisition_mode_is_rejected(tmp_path: Path) -> None:
    # Otherwise shipping would be charged while the Protection is silently left out.
    with pytest.raises(AppConfigLoadError, match="requires an economics.acquisition section"):
        _load(tmp_path, _toml(None))
    zero_shipping = 'acquisition_shipping_cost = "0.00"' + chr(10)
    zero = _load(tmp_path, _toml(None, currency_extra=zero_shipping))
    assert zero.economics.acquisition is None


def test_in_person_with_protection_tiers_is_rejected(tmp_path: Path) -> None:
    body = CUSTOM_TIERS.replace('mode = "shipping"', 'mode = "in_person"')
    with pytest.raises(AppConfigLoadError, match="in_person"):
        _load(tmp_path, _toml(body))


TIER_ERRORS = [
    (
        'upper_bound = 13.0\nfixed_fee = "1.69"\n',
        "upper_bound must be provided as a string",
        "float-bound",
    ),
    (
        'upper_bound = "13.00"\nfixed_fee = 1.69\n',
        "fixed_fee must be provided as a string",
        "float-fee",
    ),
    ('upper_bound = "13.00"\nfixed_fee = "1.69"\nrate = "0.1"\n', "exactly one", "mixed-forms"),
    ('upper_bound = "13.00"\nbase_fee = "0.69"\n', "base_fee and rate", "base-without-rate"),
    (
        'upper_bound = "13.00"\nbase_fee = "0.69"\nrate = "1.2"\n',
        "rate must be < 1",
        "rate-above-one",
    ),
    ('upper_bound = "0"\nfixed_fee = "1.69"\n', "upper_bound must be > 0", "zero-bound"),
]


@pytest.mark.parametrize(
    ("tier", "message"),
    [(tier, message) for tier, message, _ in TIER_ERRORS],
    ids=[case_id for _, _, case_id in TIER_ERRORS],
)
def test_invalid_protection_tiers_are_rejected_with_a_clear_message(
    tmp_path: Path, tier: str, message: str
) -> None:
    body = 'mode = "shipping"\n\n[[economics.acquisition.protection_tiers]]\n' + tier
    with pytest.raises(AppConfigLoadError, match=message):
        _load(tmp_path, _toml(body))


def test_unordered_tiers_and_unknown_rounding_are_rejected(tmp_path: Path) -> None:
    unordered = (
        'mode = "shipping"\n\n[[economics.acquisition.protection_tiers]]\n'
        'upper_bound = "657.00"\nfixed_fee = "50.00"\n\n'
        '[[economics.acquisition.protection_tiers]]\nupper_bound = "13.00"\nfixed_fee = "1.69"\n'
    )
    with pytest.raises(AppConfigLoadError, match="strictly increasing"):
        _load(tmp_path, _toml(unordered))
    unknown_rounding = (
        'mode = "shipping"\nprotection_rounding = "ROUND_SIDEWAYS"\n\n'
        '[[economics.acquisition.protection_tiers]]\nupper_bound = "13.00"\nfixed_fee = "1.69"\n'
    )
    with pytest.raises(AppConfigLoadError, match="protection_rounding"):
        _load(tmp_path, _toml(unknown_rounding))


def test_lot_thresholds_are_read_and_applied(tmp_path: Path) -> None:
    extra = (
        'lot_min_net_profit_margin_percent = "30.0"\nlot_min_aggregate_confidence_score = 0.75\n'
    )
    config = _load(tmp_path, _toml(economics_extra=extra, currency_extra=""))
    assert config.economics.lot_min_net_profit_margin_percent == D("30.0")
    assert config.economics.lot_min_aggregate_confidence_score == 0.75
    _, lot_analyzer = _composed(config)
    assert lot_analyzer.min_net_profit_margin_percent == D("30.0")
    assert lot_analyzer.min_aggregate_confidence_score == 0.75


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (
            "lot_min_net_profit_margin_percent = 30.0\n",
            "lot_min_net_profit_margin_percent must be provided as a string",
        ),
        (
            'lot_min_net_profit_margin_percent = "-1"\n',
            "lot_min_net_profit_margin_percent must be non-negative",
        ),
        (
            "lot_min_aggregate_confidence_score = 1.5\n",
            "lot_min_aggregate_confidence_score must be between",
        ),
    ],
    ids=["float-margin", "negative-margin", "confidence-above-one"],
)
def test_invalid_lot_thresholds_are_rejected(tmp_path: Path, extra: str, message: str) -> None:
    with pytest.raises(AppConfigLoadError, match=message):
        _load(tmp_path, _toml(economics_extra=extra, currency_extra=""))


def test_unknown_content_cap_is_not_a_configuration_option() -> None:
    names = (
        set(EconomicsConfig.model_fields)
        | set(AcquisitionConfig.model_fields)
        | set(CurrencyEconomicsConfig.model_fields)
    )
    assert not {
        name for name in names if "cap" in name or "unknown" in name or "recommendation" in name
    }


@pytest.mark.parametrize("example", ["config.example.toml", "config.discovery.example.toml"])
def test_examples_load_with_the_real_costs(tmp_path: Path, example: str) -> None:
    contents = (ROOT / example).read_text(encoding="utf-8")
    config = _load(tmp_path, contents)
    economics = config.economics
    eur = economics.currencies[0]
    assert economics.selling_fee_rate == D("0.00")
    assert economics.safety_buffer_rate == D("0.05")
    assert (
        eur.quick_sale_discount_per_item,
        eur.fixed_selling_cost_per_item,
        eur.acquisition_overhead,
        eur.acquisition_shipping_cost,
    ) == (D("0.00"), D("0.50"), D("0.00"), D("2.75"))  # 3P-2: 1.50 -> 0.50; 7-1: -> 0.00
    assert economics.lot_min_net_profit_margin_percent == D("25.0")
    assert economics.lot_min_aggregate_confidence_score == 0.50
    acquisition = economics.acquisition
    assert acquisition is not None and acquisition.mode == "shipping"
    model = acquisition.cost_model()
    assert model.protection is WALLAPOP_BUYER_PROTECTION_2026_12
    assert model.protection.rounding == ROUND_DOWN
    policy, _ = _composed(config)
    oracle = policy.calculate([D("20"), D("25"), D("15")], D("30.00"), "EUR")
    # 3P-2 closure: the examples priced with the cheapest clear group, so the
    # quick-sale discount dropped from 1.50 to 0.50 per game (was 55.50 / 15.535).
    # 7-1: the examples price with the user's rule, whose undercut replaces the
    # quick-sale discount (0.00): revenue 60.00 = 20 + 25 + 15 (was 58.50 / 18.385).
    # The 2B oracles with their explicit configuration (15.535, 12.925) are unchanged.
    assert (
        oracle.expected_sale_revenue,
        oracle.fixed_selling_costs,
        oracle.safety_buffer,
        oracle.total_acquisition_cost,
        oracle.net_profit,
    ) == (D("60.00"), D("1.50"), D("3.0000"), D("35.69"), D("19.8100"))
    assert oracle.net_profit_margin_percentage.quantize(D("0.01")) == D("33.02")
    assert oracle.net_roi_percentage.quantize(D("0.01")) == D("55.51")
