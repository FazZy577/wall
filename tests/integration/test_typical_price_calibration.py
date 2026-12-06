"""3P-2: the labelled real listings behind the typical price calibration.

tests/fixtures/real_listings/r3p2_typical_price_comparables.json holds four real
one-page searches (2026-12-05) with a ground-truth label per listing
("comparable_valido": true / false / "dudoso", rules in the fixture README).
The estimator is calibrated on the VALID listings, so the calibration does not
depend on the quality of the comparable filter (measured apart by
tools/benchmarks/comparable_recall_benchmark.py).

The user chose group_selection = "cheapest_supported" on 2026-12-05 (the
cheapest clear group, more prudent against false BUYs) with a quick-sale
discount of 0.50 per game, as in both example TOML files. The values below are
fixed regression values of that strategy on the VALID listings:
- the user validated exactly AC Mirage PS5 9.50 and GTA V PS4 11.50 (sale price);
- Super Mario Maker 2 and DKC Tropical Freeze were corrected when the valid
  listings were labelled (on the filter's accepted listings they gave 18.00 and
  29.50);
- SMO gives 27.00 with support 3, below the user's reading (29.99-30): accepted
  by the user with the strategy; the low support is recorded as debt.
"largest" stays available and is covered by the algorithm's unit tests, not
here. The parameters (0.50 / 5 % / 0.50 EUR / 3) were fixed before looking at
the data and are never tuned to these values. Offline.
"""

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from domain.interfaces.market_price_estimator import EstimationStrategy
from domain.value_objects.typical_price import (
    DEFAULT_TYPICAL_PRICE_PARAMETERS,
    GroupSelection,
    TypicalPriceParameters,
)
from infrastructure.dataset_builders.default_price_dataset_builder import (
    DefaultPriceDatasetBuilder,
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
from presentation.cli.config_loader import load_app_config
from tests.unit.test_cli_acquisition_config import _composed
from tests.unit.test_typical_market_price_estimator import _dataset
from tools.benchmarks.comparable_recall_benchmark import (
    DEFAULT_DATASET,
    accepted_comparables,
    load_searches,
)

pytestmark = pytest.mark.integration

D = Decimal
SEARCHES = {search["key"]: search for search in load_searches()}
STATISTICS = DefaultPriceStatistics()
VALID_REASON = "valido"
FALSE_REASONS = {
    "otro_juego",
    "otra_plataforma",
    "lote",
    "consola",
    "varias_unidades",
    "sin_caja",
    "solo_caja",
}
DOUBTFUL_REASONS = {"formato_ambiguo", "edicion", "region_japonesa", "plataforma_dudosa"}
ROOT = Path(__file__).parents[2]
GTA_V_FIXTURE = ROOT / "tests" / "fixtures" / "real_listings" / "r3_0_gta_v_ps4_comparables.json"
# GTA V PS4 (3-0): the approved verdicts are the valid listings, plus g004 and
# g019, rejected by the filter but valid on review (3P-1).
GTA_V_VALID_REVIEWED = {"g004", "g019"}
CHOSEN = TypicalPriceParameters(
    DEFAULT_TYPICAL_PRICE_PARAMETERS.low_junk_ratio,
    DEFAULT_TYPICAL_PRICE_PARAMETERS.window_pct,
    DEFAULT_TYPICAL_PRICE_PARAMETERS.window_min,
    DEFAULT_TYPICAL_PRICE_PARAMETERS.min_support,
    GroupSelection.CHEAPEST_SUPPORTED,
)
# key: (typical price, support, sale price after the 0.50 quick-sale discount)
REGRESSION = {
    "smo": (D("27.00"), 3, D("26.50")),
    "dkc": (D("28.00"), 7, D("27.50")),
    "smm": (D("20.00"), 9, D("19.50")),
    "acm": (D("10.00"), 7, D("9.50")),  # sale price validated by the user
    "gta": (D("12.00"), 3, D("11.50")),  # sale price validated by the user
}


def valid_prices(key: str) -> list[Decimal]:
    if key == "gta":
        listings = json.loads(GTA_V_FIXTURE.read_text(encoding="utf-8"))["listings"]
        return [
            D(str(item["price"]))
            for item in listings
            if item["expected"] == "ACCEPTED" or item["id"] in GTA_V_VALID_REVIEWED
        ]
    return [
        D(item["price"]) for item in SEARCHES[key]["listings"] if item["comparable_valido"] is True
    ]


def typical_on_valid(key: str, parameters: TypicalPriceParameters) -> Any:
    """Steps 1-6 of the typical price over the valid listings of one game."""
    dataset = _dataset(*(str(price) for price in valid_prices(key)))
    result = ResaleOutlierRemoval(parameters, STATISTICS).remove_outliers(
        dataset, STATISTICS.calculate(dataset)
    )
    clean = result.clean_dataset
    return TypicalMarketPriceEstimator(parameters).estimate(
        clean, STATISTICS.calculate(clean), result.removed_count
    )


def test_fixture_is_anonymized_and_labelled() -> None:
    text = DEFAULT_DATASET.read_text(encoding="utf-8")
    assert list(SEARCHES) == ["smo", "dkc", "smm", "acm"]
    for key, search in SEARCHES.items():
        listings = search["listings"]
        assert [item["id"] for item in listings] == [
            f"{key}{index:03d}" for index in range(1, len(listings) + 1)
        ]
        for item in listings:
            assert set(item) == {
                "id",
                "title",
                "description",
                "price",
                "currency",
                "comparable_valido",
                "motivo",
            }
            assert item["currency"] == "EUR"
            D(item["price"])
            label, reason = item["comparable_valido"], item["motivo"]
            if label is True:
                assert reason == VALID_REASON, item["id"]
            elif label is False:
                assert reason in FALSE_REASONS, item["id"]
            else:
                assert (label, reason in DOUBTFUL_REASONS) == ("dudoso", True), item["id"]
    assert not re.search(r"https?://|www\.|wallapop\.com/", text, re.IGNORECASE)
    assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    assert not re.search(r"(?<!\d)(?:(?:\+|00)34[\s.-]?)?[6789](?:[\s.-]?\d){8}(?!\d)", text)


def test_the_examples_configure_the_chosen_strategy(tmp_path: Path) -> None:
    for example in ("config.example.toml", "config.discovery.example.toml"):
        path = tmp_path / example
        path.write_text((ROOT / example).read_text(encoding="utf-8"), encoding="utf-8")
        assert load_app_config(path).pricing.typical_parameters() == CHOSEN


@pytest.mark.parametrize("key", list(REGRESSION))
def test_cheapest_supported_regression_on_valid_listings(key: str, tmp_path: Path) -> None:
    typical, support, sale = REGRESSION[key]
    estimate = typical_on_valid(key, CHOSEN)
    assert estimate.strategy is EstimationStrategy.TYPICAL
    assert estimate.typical_price_supported is True
    assert (estimate.estimated_price, estimate.support_count) == (typical, support)
    # The sale price comes from the example configuration's economic policy.
    path = tmp_path / "config.toml"
    path.write_text((ROOT / "config.example.toml").read_text(encoding="utf-8"), encoding="utf-8")
    policy, _ = _composed(load_app_config(path))
    breakdown = policy.calculate([estimate.estimated_price], D("5.00"), "EUR")
    assert breakdown.expected_item_sale_prices == (sale,)


@pytest.mark.parametrize("key", list(SEARCHES))
def test_median_method_is_unchanged(key: str) -> None:
    # The neutral default still prices with the median of the Tukey-clean set.
    dataset = DefaultPriceDatasetBuilder().build(list(accepted_comparables(SEARCHES[key])), "EUR")
    result = DefaultOutlierRemoval().remove_outliers(dataset, STATISTICS.calculate(dataset))
    clean = result.clean_dataset
    estimate = DefaultMarketPriceEstimator().estimate(
        clean, STATISTICS.calculate(clean), result.removed_count
    )
    assert estimate.strategy is EstimationStrategy.MEDIAN
    assert estimate.estimated_price == STATISTICS.calculate(clean).median_price
    assert estimate.support_count is None
