"""7-1 code review: the seven minor findings, each fixed with its test.

1. "no tiene la caja golpeada" denies damage, it does not say the box is missing.
2. The undercut estimate keeps no typical support and explains itself as undercut.
3. With method = "median", low_junk_ratio is named as a field of both methods.
4. The price method line does not write a fixed EUR on currency-free parameters.
5. Individual opportunities carry the rule (price_rule) to the JSON and the terminal.
6. The template test keeps its name on purpose and still checks the typical option.
7. The rule is selected once per estimate (price and price_rule cannot drift).
"""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from domain.entities import sale_text_lexicon as lexicon
from domain.entities.resale_economics import ResaleEconomicPolicy
from domain.interfaces.market_price_estimator import ConfidenceLevel
from domain.value_objects import undercut_price
from domain.value_objects.undercut_price import (
    DEFAULT_UNDERCUT_PRICE_PARAMETERS,
    states_condition_risk,
)
from infrastructure.detectors.default_arbitrage_opportunity_detector import (
    DefaultArbitrageOpportunityDetector,
)
from infrastructure.estimators import undercut_market_price_estimator as estimator_module
from presentation.cli.config import PricingConfig
from presentation.cli.cost_assumptions import PriceMethodAssumption
from presentation.cli.json_report import _opportunity_mapping as opportunity_mapping
from presentation.cli.terminal_report import _price_method_line as price_method_line
from presentation.cli.terminal_report import (
    _render_individual_opportunity as render_individual_opportunity,
)
from tests.unit.test_default_arbitrage_opportunity_detector import create_market_estimate
from tests.unit.test_undercut_market_price_estimator import _plain, _undercut

pytestmark = pytest.mark.unit

D = Decimal
ROOT = Path(__file__).parents[2]


# 1 ---------------------------------------------------------------------------
# The 7-1 phrase "no tiene/lleva/trae (la|su) caja/caratula/carcasa" must not read
# a denied damage as a missing box. Damage words that the lexicon had before 7-1
# (rota, rayada...) still mark a risk by themselves since 3A-2: that is
# pre-existing behaviour of the shared lexicon, not this phrase (checked below).
@pytest.mark.parametrize(
    "text",
    [
        "no tiene la caja golpeada",
        "no tiene la caratula despegada",
        "no tiene la carcasa sucia",
        "no lleva la caja estropeada",
        "no tiene caja desgastada ni golpes",
    ],
)
def test_a_damage_denied_on_the_box_is_not_a_missing_box(text: str) -> None:
    assert not lexicon.CONDITION_RISK.search(text)
    assert not states_condition_risk("Pokemon Espada Switch", f"Perfecto estado, {text}.")


@pytest.mark.parametrize(
    ("text", "word"), [("no tiene la caja rota", "rota"), ("no tiene la caratula rayada", "rayada")]
)
def test_older_damage_words_still_match_by_themselves(text: str, word: str) -> None:
    match = lexicon.CONDITION_RISK.search(text)
    assert match is not None and match.group() == word  # not the 7-1 phrase


@pytest.mark.parametrize(
    "text",
    ["no tiene caja", "no tiene la caja", "no trae caratula", "no lleva su carcasa original"],
)
def test_a_missing_box_still_states_a_risk(text: str) -> None:
    assert lexicon.CONDITION_RISK.search(text)


# 2 ---------------------------------------------------------------------------
def test_undercut_estimate_has_no_typical_support_and_explains_the_rule() -> None:
    estimate = _undercut(*_plain("10", "12", "12", "12", "15"))
    assert estimate.support_count is None
    assert estimate.typical_price_supported is None
    explanation = estimate.explain()
    assert "Undercut (Estimated): EUR 11.50" in explanation
    assert "Median (Estimated)" not in explanation
    assert "Anchor: EUR 12" in explanation


# 3 ---------------------------------------------------------------------------
def test_median_error_names_both_methods_for_the_junk_ratio() -> None:
    with pytest.raises(ValueError) as error:
        PricingConfig(method="median", low_junk_ratio="0.40")
    assert 'low_junk_ratio only apply to method = "typical" or "undercut_cheapest"' in str(
        error.value
    )
    with pytest.raises(ValueError) as error:
        PricingConfig(method="median", window_pct="0.05")
    assert 'window_pct only apply to method = "typical"' in str(error.value)


# 4 ---------------------------------------------------------------------------
def test_price_method_line_has_no_fixed_currency() -> None:
    line = price_method_line(
        PriceMethodAssumption("undercut_cheapest", undercut=DEFAULT_UNDERCUT_PRICE_PARAMETERS)
    )
    assert "EUR" not in line
    assert "0.50 below with >= 3 at that price (tie +/-0.10)" in line


# 5 ---------------------------------------------------------------------------
def _individual(with_rule: bool):  # type: ignore[no-untyped-def]
    from tests.unit.test_default_arbitrage_opportunity_detector import (
        CandidateListing,
        DetectedGame,
        DetectionMethod,
        Platform,
    )

    game = DetectedGame(
        canonical_name="Grand Theft Auto V",
        matched_text="gta v",
        platform=Platform.PS4,
        confidence=1.0,
        detection_method=DetectionMethod.EXACT_MATCH,
    )
    listing = CandidateListing(
        listing_id="t-1",
        title="GTA V PS4",
        description="",
        price=D("8.00"),
        currency="EUR",
        url="https://example.test/t-1",
    )
    estimate = create_market_estimate(game, 11.5, 0.62, ConfidenceLevel.MEDIUM)
    if with_rule:
        rule = _undercut(*_plain("10", "12", "12", "12", "15")).price_rule
        estimate = replace(estimate, price_rule=rule)
    detector = DefaultArbitrageOpportunityDetector(ResaleEconomicPolicy.neutral())
    return detector.detect(listing, estimate)


def test_individual_opportunity_carries_the_price_rule() -> None:
    opportunity = _individual(with_rule=True)
    assert opportunity.price_rule is not None
    assert opportunity.price_rule.anchor == D("12")
    mapping = opportunity_mapping(opportunity)
    assert mapping["price_rule"]["decision"] == "undercut"  # type: ignore[index]
    assert mapping["price_rule"]["anchor"] == "12"  # type: ignore[index]
    lines: list[str] = []
    render_individual_opportunity(lines, opportunity, 1, None)
    rule_lines = [line for line in lines if "Price rule:" in line]
    assert rule_lines == [
        "   Price rule: anchor 12.00 EUR (cheapest 10.00 EUR alone, ignored), 3 at that "
        "price (K 3) -> undercut 0.50 EUR; anchor set 5, confidence 0.62"
    ]


def test_individual_without_the_rule_has_null_and_no_line() -> None:
    opportunity = _individual(with_rule=False)
    assert opportunity.price_rule is None
    assert opportunity_mapping(opportunity)["price_rule"] is None
    lines: list[str] = []
    render_individual_opportunity(lines, opportunity, 1, None)
    assert not any("Price rule:" in line for line in lines)


# 6 ---------------------------------------------------------------------------
@pytest.mark.parametrize("example", ["config.example.toml", "config.discovery.example.toml"])
def test_the_templates_still_document_the_typical_option(example: str) -> None:
    contents = (ROOT / example).read_text(encoding="utf-8")
    assert '"typical"' in contents
    assert "cheapest_supported" in contents


# 7 ---------------------------------------------------------------------------
def test_the_rule_is_selected_once_per_estimate(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    original = undercut_price.select_undercut_price

    def counting(*args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(estimator_module, "select_undercut_price", counting)
    estimate = _undercut(*_plain("10", "12", "12", "12", "15"))
    assert len(calls) == 1
    assert estimate.price_rule is not None
    assert estimate.estimated_price == estimate.price_rule.price
