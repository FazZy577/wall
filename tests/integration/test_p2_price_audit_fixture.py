"""7-1: P-2 price audit fixture (12 games, 182 accepted comparables) and the user's rule.

tests/fixtures/real_listings/p2_price_audit.json holds the comparables the P-2 run
accepted for the 12 games audited in 7-0, with synthetic ids, redacted text, an r3
truth label per comparable and the user's references (README, "P-2 price audit").

- The typical method reproduces the 12 P-2 prices exactly (it stays an option).
- "undercut_cheapest" with the template parameters (K 3, step 0.50, tie 0.10)
  is within max(10 %, 1 EUR) of every reference, never above the second
  cheapest of its anchor set, and never above typical for DKC and Spider-Man
  (no reference). The expected prices were fixed by the 7-1 sweep (variant V5a)
  before this code existed. Offline.
"""

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from domain.interfaces.market_price_estimator import MarketPriceEstimate
from domain.value_objects.typical_price import TypicalPriceParameters
from domain.value_objects.undercut_price import (
    UndercutPriceParameters,
    states_condition_risk,
)
from infrastructure.estimators.typical_market_price_estimator import (
    TypicalMarketPriceEstimator,
)
from infrastructure.estimators.undercut_market_price_estimator import (
    UndercutMarketPriceEstimator,
)
from infrastructure.outliers.resale_outlier_removal import ResaleOutlierRemoval
from tests.integration.test_typical_price_calibration import CHOSEN, STATISTICS
from tests.unit.test_undercut_market_price_estimator import _dataset

pytestmark = pytest.mark.integration

D = Decimal
ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "real_listings" / "p2_price_audit.json"
DATA: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
GAMES = {game["key"]: game for game in DATA["games"]}
TEMPLATE = UndercutPriceParameters(
    low_junk_ratio=D("0.50"), many_listings=3, undercut_step=D("0.50"), tie_tolerance=D("0.10")
)
# V5a of the 7-1 sweep (K 3, tie 0.10), computed before the implementation.
EXPECTED = {
    "gta_v_ps4": "12.00",
    "dkc_tf_switch": "28.00",
    "spider_man_ps4": "13.00",
    "smb_wonder_switch": "29.99",
    "mk8_deluxe_switch": "29.50",
    "splatoon_3_switch": "20.00",
    "pokemon_sword_switch": "22.50",
    "minecraft_switch": "14.50",
    "ea_fc_24_switch": "4.50",
    "fifa_20_legacy_switch": "2.50",
    "fifa_21_legacy_switch": "4.00",
    "fifa_22_legacy_switch": "3.00",
}


def _items(game: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    return tuple(
        (item["price"], f"{item['title']}\n{item['description']}") for item in game["listings"]
    )


def _run(game: dict[str, Any], method: str) -> tuple[MarketPriceEstimate, int]:
    dataset = _dataset(*_items(game))
    if method == "typical":
        removal = ResaleOutlierRemoval(CHOSEN, STATISTICS)
    else:
        removal = ResaleOutlierRemoval(
            TypicalPriceParameters(
                TEMPLATE.low_junk_ratio,
                CHOSEN.window_pct,
                CHOSEN.window_min,
                CHOSEN.min_support,
                CHOSEN.group_selection,
            ),
            STATISTICS,
        )
    result = removal.remove_outliers(dataset, STATISTICS.calculate(dataset))
    clean = result.clean_dataset
    estimator = (
        TypicalMarketPriceEstimator(CHOSEN)
        if method == "typical"
        else UndercutMarketPriceEstimator(TEMPLATE)
    )
    estimate = estimator.estimate(clean, STATISTICS.calculate(clean), result.removed_count)
    return estimate, result.removed_count


def _reference(key: str) -> Decimal | None:
    for reference in DATA["references"]:
        if reference["key"] != key:
            continue
        if reference["kind"] == "sale_price_range":
            return D(reference["midpoint"])
        if reference["kind"] in ("sale_price", "current_value_accepted"):
            return D(reference["value"])
    return None


# --- fixture: anonymized, labelled, referenced ----------------------------------------


def test_fixture_has_synthetic_ids_and_no_seller_data() -> None:
    listings = [item for game in DATA["games"] for item in game["listings"]]
    assert [item["id"] for item in listings] == [f"p2-{n:03d}" for n in range(1, 183)]
    allowed = {"id", "title", "description", "price", "currency", "label", "motivo"}
    for item in listings:
        assert set(item) - allowed <= {"confirmed_by_user", "labelled_in"}
        assert item["currency"] == "EUR"
        D(item["price"])
    text = FIXTURE.read_text(encoding="utf-8")
    for pattern in (
        r"https?://",
        r"www\.",
        r"wallapop\.com",
        r"\b[6-9]\d{8}\b",
        r"[\w.]+@\w+\.\w+",
    ):
        assert not re.search(pattern, text, re.IGNORECASE), pattern
    assert '"url"' not in text and "seller" not in text.lower()


def test_every_comparable_is_labelled() -> None:
    for key, game in GAMES.items():
        for item in game["listings"]:
            assert item["label"] in {"si", "no", "?"}, (key, item["id"])
            assert item["motivo"]
            if key == "gta_v_ps4":
                assert item["confirmed_by_user"] is True


def test_references_and_their_sources() -> None:
    kinds = {(r["key"], r["kind"]) for r in DATA["references"]}
    assert ("gta_v_ps4", "superseded") in kinds
    assert _reference("gta_v_ps4") == D("11.75")
    assert _reference("splatoon_3_switch") == D("20.00")
    assert _reference("pokemon_sword_switch") == D("22.50")
    assert _reference("fifa_22_legacy_switch") == D("4.00")
    assert _reference("dkc_tf_switch") is None
    assert _reference("spider_man_ps4") is None
    for reference in DATA["references"]:
        assert reference["source"] in {
            "respuesta del usuario a P-2, 2026-12-13",
            "hoja de revision 7-1, 2026-12-13, viendo los anuncios",
        }


# --- typical stays reproducible -----------------------------------------------------


@pytest.mark.parametrize("key", list(GAMES))
def test_typical_reproduces_the_p2_price(key: str) -> None:
    game = GAMES[key]
    estimate, removed = _run(game, "typical")
    assert estimate.estimated_price == D(game["p2_typical_price"])
    assert estimate.sample_size == game["p2_observations_used"]
    assert removed == game["p2_outliers_removed"]


# --- the user's rule ----------------------------------------------------------------


@pytest.mark.parametrize("key", list(GAMES))
def test_undercut_prices_of_the_sweep(key: str) -> None:
    estimate, _ = _run(GAMES[key], "undercut")
    assert estimate.estimated_price == D(EXPECTED[key])


def test_gta_v_ignores_the_lone_10_and_matches_12() -> None:
    estimate, _ = _run(GAMES["gta_v_ps4"], "undercut")
    rule = estimate.price_rule
    assert rule is not None
    assert (rule.cheapest, rule.cheapest_ignored, rule.anchor, rule.anchor_count) == (
        D("10"),
        True,
        D("12"),
        2,
    )
    assert estimate.estimated_price == D("12.00")


@pytest.mark.parametrize("key", list(GAMES))
def test_undercut_is_within_tolerance_of_every_reference(key: str) -> None:
    estimate, _ = _run(GAMES[key], "undercut")
    reference = _reference(key)
    if reference is None:
        assert estimate.estimated_price <= D(GAMES[key]["p2_typical_price"])
        return
    tolerance = max(reference * D("0.10"), D("1.00"))
    assert abs(estimate.estimated_price - reference) <= tolerance


@pytest.mark.parametrize("key", list(GAMES))
def test_undercut_never_exceeds_the_second_cheapest_of_the_anchor_set(key: str) -> None:
    estimate, _ = _run(GAMES[key], "undercut")
    rule = estimate.price_rule
    assert rule is not None
    pool = sorted(
        D(item["price"])
        for item in GAMES[key]["listings"]
        if not states_condition_risk(item["title"], item["description"])
    )
    assert estimate.estimated_price <= rule.anchor <= pool[1]


def test_explicit_no_box_comparables_are_the_only_ones_left_out() -> None:
    flagged = [
        item["id"]
        for game in DATA["games"]
        for item in game["listings"]
        if states_condition_risk(item["title"], item["description"])
    ]
    assert flagged == ["p2-111", "p2-115"]  # Pokemon Sword: "sin carcasa", "no tiene caja"


def test_the_comparable_filter_now_rejects_the_explicit_no_box_listings() -> None:
    """7-1, option A (reviewer, 2026-12-13): a listing without its box is not a comparable.

    The fixture holds what the P-2 filter ACCEPTED. 7-1 adds "sin carcasa/estuche/
    funda" and "no tiene/lleva/trae caja" to CONDITION_RISK, which the comparable
    filter also uses (rule 3A-2 c: a copy without its box or cover is worth less and
    its price must not count). So the same filter now rejects exactly the two
    Pokemon Sword listings that say so, p2-111 ("Cartucho sin carcasa") and p2-115
    ("no tiene caja"), and keeps the other eight. Both prices stay as they were
    (typical 24.90, undercut 22.50): the anchor already left those two out.
    """
    from tools.benchmarks.comparable_recall_benchmark import accepted_comparables

    game = GAMES["pokemon_sword_switch"]
    search = {
        "target": {"canonical_name": game["game"], "platform": game["platform"]},
        "listings": [
            {
                "id": item["id"],
                "title": item["title"],
                "description": item["description"],
                "price": float(item["price"]),
                "currency": item["currency"],
            }
            for item in game["listings"]
        ],
    }
    accepted = {comparable.listing_id for comparable in accepted_comparables(search)}
    rejected = sorted(item["id"] for item in game["listings"] if item["id"] not in accepted)
    assert rejected == ["p2-111", "p2-115"]
    assert len(accepted) == 8
