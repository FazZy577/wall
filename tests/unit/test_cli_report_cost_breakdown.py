"""2C: terminal and JSON reports show the real cost breakdown and cost assumptions."""

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from domain.entities.resale_economics import AcquisitionCostModel, AcquisitionMode
from presentation.cli.config import AppConfig
from presentation.cli.config_loader import load_app_config
from presentation.cli.cost_assumptions import CostAssumptions, purchase_total
from presentation.cli.json_report import build_json_report, write_json_report
from presentation.cli.terminal_report import render_terminal_report
from tests.unit.test_acquisition_costs import REAL_COSTS, REAL_POLICY, _analyze_lot, _detect
from tests.unit.test_cli_acquisition_config import CUSTOM_TIERS, _toml
from tests.unit.test_cli_config_loader import VALID_TOML
from tests.unit.test_cli_terminal_report import _report_data

pytestmark = pytest.mark.unit

D = Decimal
ROOT = Path(__file__).parents[2]
FIXTURES = Path(__file__).parent / "report_fixtures"
WARNING = (
    "WARNING: neutral acquisition costs: no Protection and no lot shipping; "
    "check [economics.acquisition]"
)


def _config(tmp_path: Path, contents: str) -> AppConfig:
    path = tmp_path / "config.toml"
    path.write_text(contents, encoding="utf-8")
    return load_app_config(path)


def _real(tmp_path: Path) -> CostAssumptions:
    contents = (ROOT / "config.example.toml").read_text(encoding="utf-8")
    return CostAssumptions.from_economics(_config(tmp_path, contents).economics)


def _neutral(tmp_path: Path) -> CostAssumptions:
    return CostAssumptions.from_economics(_config(tmp_path, VALID_TOML).economics)


def _in_person(tmp_path: Path) -> CostAssumptions:
    contents = _toml('mode = "in_person"\n', currency_extra="")
    return CostAssumptions.from_economics(_config(tmp_path, contents).economics)


def _with_lot(opportunity):
    data = _report_data()
    valuations = list(opportunity.game_valuations)
    lot = replace(
        data.execution.lot_results[0],
        listing=opportunity.listing,
        opportunity=opportunity,
        game_valuations=valuations,
        total_detected_games=len(valuations),
        successfully_valued_games=len(valuations),
        detected_games=[valuation.game for valuation in valuations],
    )
    return data.generation, replace(data.execution, lot_results=(lot,))


def _with_individual(opportunity):
    data = _report_data()
    scan = replace(data.execution.individual_result, opportunities=[opportunity])
    return data.generation, replace(data.execution, individual_result=scan)


def _block(report: str, start: str) -> str:
    begin = report.index(start)
    end = report.index("\n\n", begin)
    return report[begin : end + 1]


# ---------------------------------------------------------------------------
# A) Cost assumptions header
# ---------------------------------------------------------------------------

REAL_HEADER = (
    "COST ASSUMPTIONS\n"
    "Acquisition mode: shipping\n"
    "Buyer Protection: Wallapop 2026-12 (calibrated 2026-12-04), EUR only, "
    "rounding ROUND_DOWN, unavailable above 2500.00 EUR\n"
    "Selling fee rate: 0.00\n"
    "Safety buffer rate: 0.05\n"
    "Individual BUY thresholds: margin >= 25.00%, confidence >= 0.50\n"
    "Lot BUY thresholds: margin >= 25.00%, confidence >= 0.50\n"
    # 3P-2: the header names the price method; _real() passes no [pricing].
    "Price method: median\n"
    "EUR costs: lot shipping 2.75 EUR, acquisition overhead 0.00 EUR, "
    # 3P-2 closure: the example discount was 0.50 (was 1.50). 7-1: 0.00, the
    # undercut of the user's rule replaces it (no double discount).
    "fixed selling cost 0.50 EUR per game, quick-sale discount 0.00 EUR per game\n"
    "EUR minimum net profit: individual 10.00 EUR, lot 15.00 EUR\n"
)


def test_real_configuration_header_is_exact_and_has_no_warning(tmp_path: Path) -> None:
    generation, execution = _with_lot(_analyze_lot(REAL_POLICY, "30.00", "20", "25", "15"))
    report = render_terminal_report(generation, execution, cost_assumptions=_real(tmp_path))
    assert report.startswith(REAL_HEADER + "\nSEARCH PLAN GENERATION\n")
    assert "WARNING" not in report


def test_neutral_configuration_shows_the_warning_first(tmp_path: Path) -> None:
    data = _report_data()
    report = render_terminal_report(
        data.generation, data.execution, cost_assumptions=_neutral(tmp_path)
    )
    header = _block(report, "COST ASSUMPTIONS")
    assert header.splitlines()[:4] == [
        "COST ASSUMPTIONS",
        WARNING,
        "Acquisition mode: not configured",
        "Buyer Protection: none ([economics.acquisition] not configured)",
    ]
    assert "EUR costs: lot shipping 0.00 EUR, acquisition overhead 2.00 EUR" in header


def test_in_person_and_custom_protection_are_described(tmp_path: Path) -> None:
    in_person = render_terminal_report(*_report_data()[:2], cost_assumptions=_in_person(tmp_path))
    assert (
        "Acquisition mode: in_person\nBuyer Protection: not applicable (in_person)\n" in in_person
    )
    assert "WARNING" not in in_person
    custom = CostAssumptions.from_economics(_config(tmp_path, _toml(CUSTOM_TIERS)).economics)
    report = render_terminal_report(*_report_data()[:2], cost_assumptions=custom)
    assert (
        "Buyer Protection: custom (from TOML), EUR only, rounding ROUND_HALF_UP, "
        "unavailable above 1000.00 EUR\n"
    ) in report


def test_shipping_cost_alone_is_not_neutral(tmp_path: Path) -> None:
    contents = _toml('mode = "shipping"\n')
    assumptions = CostAssumptions.from_economics(_config(tmp_path, contents).economics)
    assert assumptions.neutral_acquisition_costs is False
    assert _neutral(tmp_path).neutral_acquisition_costs is True
    assert _in_person(tmp_path).neutral_acquisition_costs is False


# ---------------------------------------------------------------------------
# B) Per-opportunity breakdown lines
# ---------------------------------------------------------------------------


def test_oracle_lot_block_is_exact(tmp_path: Path) -> None:
    opportunity = _analyze_lot(REAL_POLICY, "30.00", "20", "25", "15")
    generation, execution = _with_lot(opportunity)
    report = render_terminal_report(generation, execution, cost_assumptions=_real(tmp_path))
    expected = (
        "LOT OPPORTUNITIES\n"
        "1. Lot\n"
        "   Listing ID: lot\n"
        "   URL: https://test/lot\n"
        "   Lot price: 30.00 EUR\n"
        "   Detected games: 3\n"
        "   Valued games: 3\n"
        "   Valuation failures: 0\n"
        "   Complete valuation: Yes\n"
        "   Detected game identities:\n"
        "   - Game 0 / PS4\n"
        "   - Game 1 / PS4\n"
        "   - Game 2 / PS4\n"
        "   Game valuations:\n"
        "   - Game 0 / PS4: 1 unit(s), 20.00 EUR, confidence 0.90, observations 25, "
        "outliers removed 0\n"
        "   - Game 1 / PS4: 1 unit(s), 25.00 EUR, confidence 0.90, observations 25, "
        "outliers removed 0\n"
        "   - Game 2 / PS4: 1 unit(s), 15.00 EUR, confidence 0.90, observations 25, "
        "outliers removed 0\n"
        "   Opportunity status: Produced\n"
        "   Total market value: 60.00 EUR\n"
        "   Purchase: 30.00 + Protection 2.94 + shipping 2.75 + overhead 0.00 = 35.69 EUR\n"
        "   Selling: expected revenue 55.50 - fees 0.00 - fixed 1.50 (3 x 0.50) "
        "- buffer 2.78 = 51.22 EUR\n"
        "   Net profit: 15.54 EUR\n"
        "   Net margin: 27.99%\n"
        "   Net ROI: 43.53%\n"
        "   Aggregate confidence: 0.90\n"
        "   Recommendation: BUY\n"
        "   Reason code: undervalued_lot\n"
        f"   Opportunity score: {opportunity.opportunity_score:.2f}\n"
    )
    assert _block(report, "LOT OPPORTUNITIES") == expected


def test_individual_with_shipping_shows_both_lines(tmp_path: Path) -> None:
    opportunity = _detect(REAL_POLICY, "13.01", "40")
    report = render_terminal_report(
        *_with_individual(opportunity), cost_assumptions=_real(tmp_path)
    )
    block = _block(report, "INDIVIDUAL OPPORTUNITIES")
    lines = block.splitlines()
    market = lines.index("   Market value: 40.00 EUR")
    assert lines[market + 1] == (
        "   Purchase: 13.01 + Protection 1.66 + shipping 2.75 + overhead 0.00 = 17.42 EUR"
    )
    assert lines[market + 2] == (
        "   Selling: expected revenue 38.50 - fees 0.00 - fixed 0.50 (1 x 0.50) "
        "- buffer 1.92 = 36.08 EUR"
    )
    assert lines[market + 3].startswith("   Net profit: ")


def test_in_person_purchase_line(tmp_path: Path) -> None:
    from domain.entities.resale_economics import ResaleEconomicPolicy

    policy = ResaleEconomicPolicy(
        {"EUR": REAL_COSTS},
        D("0.00"),
        D("0.05"),
        acquisition=AcquisitionCostModel(mode=AcquisitionMode.IN_PERSON),
    )
    generation, execution = _with_lot(_analyze_lot(policy, "30.00", "20", "25", "15"))
    report = render_terminal_report(generation, execution, cost_assumptions=_in_person(tmp_path))
    assert (
        "   Purchase: 30.00 (in person: no Protection, no shipping) + overhead 0.00 = 30.00 EUR\n"
    ) in report


def test_in_person_wording_needs_a_breakdown_without_protection_or_shipping(
    tmp_path: Path,
) -> None:
    # A breakdown computed with shipping costs is never described as in person.
    opportunity = _analyze_lot(REAL_POLICY, "30.00", "20", "25", "15")
    report = render_terminal_report(*_with_lot(opportunity), cost_assumptions=_in_person(tmp_path))
    block = _block(report, "LOT OPPORTUNITIES")
    assert "(in person: no Protection, no shipping)" not in block
    assert (
        "   Purchase: 30.00 + Protection 2.94 + shipping 2.75 + overhead 0.00 = 35.69 EUR\n"
        in block
    )


def test_protection_unavailable_is_flagged(tmp_path: Path) -> None:
    opportunity = _analyze_lot(REAL_POLICY, "2600.00", "3000", "3000")
    report = render_terminal_report(*_with_lot(opportunity), cost_assumptions=_real(tmp_path))
    block = _block(report, "LOT OPPORTUNITIES")
    assert "   Protection unavailable above 2500.00 EUR: figures are informative only\n" in block
    assert "   Purchase: 2600.00 + Protection 0.00 + shipping 2.75 + overhead 0.00" in block
    assert "   Recommendation: SKIP\n   Reason code: protection_unavailable\n" in block
    individual = _detect(REAL_POLICY, "2600", "9000")
    report = render_terminal_report(*_with_individual(individual))
    assert (
        "   Protection unavailable above the last Protection tier: figures are informative only\n"
    ) in report


@pytest.mark.parametrize("price", ["30.00", "30.005", "13.01", "1.00", "2500.00"])
def test_shown_purchase_sum_matches_the_domain_total(price: str) -> None:
    breakdown = _analyze_lot(REAL_POLICY, price, "20", "25", "15").economic_breakdown
    assert purchase_total(breakdown) == breakdown.total_acquisition_cost


def test_three_decimal_purchase_is_displayed_with_the_report_money_helper(tmp_path: Path) -> None:
    opportunity = _analyze_lot(REAL_POLICY, "30.005", "20", "25", "15")
    report = render_terminal_report(*_with_lot(opportunity), cost_assumptions=_real(tmp_path))
    # Internal total 35.695 is kept; only the display rounds (half even, like every money line).
    assert opportunity.economic_breakdown.total_acquisition_cost == D("35.695")
    assert (
        "   Purchase: 30.00 + Protection 2.94 + shipping 2.75 + overhead 0.00 = 35.70 EUR\n"
        in report
    )


def test_fixed_cost_detail_is_omitted_when_it_does_not_match_the_breakdown(
    tmp_path: Path,
) -> None:
    # The fixture breakdown charges 0.75 per game; the configuration says 0.50.
    data = _report_data()
    report = render_terminal_report(
        data.generation, data.execution, cost_assumptions=_real(tmp_path)
    )
    assert "   Selling: expected revenue 13.50 - fees 1.35 - fixed 0.75 - buffer 0.68" in report
    assert "(1 x 0.50)" not in report


def test_breakdown_lines_work_without_cost_assumptions() -> None:
    opportunity = _analyze_lot(REAL_POLICY, "30.00", "20", "25", "15")
    report = render_terminal_report(*_with_lot(opportunity))
    assert "COST ASSUMPTIONS" not in report
    assert (
        "   Purchase: 30.00 + Protection 2.94 + shipping 2.75 + overhead 0.00 = 35.69 EUR\n"
        in report
    )
    assert (
        "   Selling: expected revenue 55.50 - fees 0.00 - fixed 1.50 - buffer 2.78 = 51.22 EUR\n"
        in report
    )


# ---------------------------------------------------------------------------
# C) JSON
# ---------------------------------------------------------------------------

NEW_OPPORTUNITY_FIELDS = {
    "protection_fee",
    "acquisition_shipping_cost",
    "protection_available",
    "total_acquisition_cost",
}


def test_json_adds_cost_fields_and_assumptions(tmp_path: Path) -> None:
    lot = _analyze_lot(REAL_POLICY, "30.00", "20", "25", "15")
    generation, execution = _with_lot(lot)
    report = json.loads(json.dumps(build_json_report(generation, execution, _real(tmp_path))))
    opportunity = report["lot_results"][0]["opportunity"]
    assert {key: opportunity[key] for key in NEW_OPPORTUNITY_FIELDS} == {
        "protection_fee": "2.94",
        "acquisition_shipping_cost": "2.75",
        "protection_available": True,
        "total_acquisition_cost": "35.69",
    }
    individual = report["individual_opportunities"][0]
    assert set(individual) >= NEW_OPPORTUNITY_FIELDS
    assumptions = report["cost_assumptions"]
    assert assumptions["acquisition_mode"] == "shipping"
    assert assumptions["neutral_acquisition_costs"] is False
    assert assumptions["protection"] == {
        "table": "wallapop_2026_12",
        "label": "Wallapop 2026-12 (calibrated 2026-12-04)",
        "currency": "EUR",
        "rounding": "ROUND_DOWN",
        "maximum_price": "2500.00",
    }
    assert assumptions["selling_fee_rate"] == "0.00"
    assert assumptions["lot_buy_thresholds"] == {
        "min_net_profit_margin_percent": "25.0",
        "min_aggregate_confidence_score": 0.5,
    }
    assert assumptions["currencies"][0]["acquisition_shipping_cost"] == "2.75"
    assert (
        report["schema_version"] == 5
    )  # ROB-3: 4 adds url/searches per listing, igdb per search, warnings; 7-1: 5 adds price_rule


def test_json_neutral_flag_and_unavailable_protection(tmp_path: Path) -> None:
    lot = _analyze_lot(REAL_POLICY, "2600.00", "3000", "3000")
    report = build_json_report(*_with_lot(lot), _neutral(tmp_path))
    assert report["cost_assumptions"]["neutral_acquisition_costs"] is True  # type: ignore[index]
    assert report["cost_assumptions"]["protection"] is None  # type: ignore[index]
    opportunity = report["lot_results"][0]["opportunity"]  # type: ignore[index]
    assert opportunity["protection_available"] is False
    assert opportunity["reason_code"] == "protection_unavailable"


def test_json_without_assumptions_has_a_null_section() -> None:
    data = _report_data()
    assert build_json_report(data.generation, data.execution)["cost_assumptions"] is None


def test_json_keeps_every_old_field_and_value() -> None:
    data = _report_data()
    old = json.loads((FIXTURES / "pre_2c_json_report.json").read_text(encoding="utf-8"))
    new = json.loads(json.dumps(build_json_report(data.generation, data.execution)))
    # 2C added cost_assumptions; 5-1 added the searches block (schema 3); ROB-3 added
    # warnings and, on each listing, the searches it came from (schema 4); 7-1 added
    # price_rule on each game valuation and individual opportunity (schema 5).
    assert set(new) == set(old) | {"cost_assumptions", "searches", "warnings"}
    assert (old["schema_version"], new["schema_version"]) == (2, 5)
    added = NEW_OPPORTUNITY_FIELDS | {"searches", "price_rule"}

    def without_new(value):
        if isinstance(value, dict):
            return {k: without_new(v) for k, v in value.items() if k not in added}
        if isinstance(value, list):
            return [without_new(item) for item in value]
        return value

    unchanged = {"cost_assumptions", "searches", "schema_version", "warnings"}
    assert without_new({k: v for k, v in new.items() if k not in unchanged}) == {
        k: v for k, v in old.items() if k != "schema_version"
    }
    for opportunity in [*new["individual_opportunities"], new["lot_results"][0]["opportunity"]]:
        assert set(opportunity) >= NEW_OPPORTUNITY_FIELDS


def test_json_written_with_new_fields_still_escapes_invisible_text(tmp_path: Path) -> None:
    lot = _analyze_lot(REAL_POLICY, "30.00", "20", "25", "15")
    hostile = replace(lot.listing, title="Lot" + chr(0x202E) + chr(0x200B))
    generation, execution = _with_lot(replace(lot, listing=hostile))
    path = tmp_path / "report.json"
    write_json_report(
        build_json_report(generation, execution, _real(tmp_path)), path, overwrite=False
    )
    raw = path.read_text(encoding="utf-8")
    assert chr(0x202E) not in raw and chr(0x200B) not in raw
    assert json.loads(raw)["lot_results"][0]["opportunity"]["total_acquisition_cost"] == "35.69"


# ---------------------------------------------------------------------------
# Regression: neutral configuration only adds the header and the two lines
# ---------------------------------------------------------------------------

NEW_LINE_PREFIXES = ("   Purchase: ", "   Selling: ")


def test_neutral_report_differs_from_pre_2c_only_by_header_and_breakdown_lines(
    tmp_path: Path,
) -> None:
    data = _report_data()
    report = render_terminal_report(
        data.generation, data.execution, cost_assumptions=_neutral(tmp_path)
    )
    header, _, rest = report.partition("\n\n")
    assert header.startswith("COST ASSUMPTIONS\n" + WARNING)
    kept = "".join(
        line for line in rest.splitlines(keepends=True) if not line.startswith(NEW_LINE_PREFIXES)
    )
    old = (FIXTURES / "pre_2c_terminal_report.txt").read_text(encoding="utf-8")
    assert kept == old
    added = [line for line in rest.splitlines() if line.startswith(NEW_LINE_PREFIXES)]
    assert len(added) == 4  # one individual and one lot opportunity, two lines each
