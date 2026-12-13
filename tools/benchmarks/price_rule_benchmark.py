"""The user's pricing rule ("undercut_cheapest") over the P-2 price audit fixture (no network).

p2_price_audit.json holds the comparables the P-2 run accepted for 12 games, with
the user's references (review sheet 7-1, 2026-12-13). Each game goes through the
same ResaleOutlierRemoval as the bot and the UndercutMarketPriceEstimator, with
K = 2, 3 and 4 (undercut step 0.50, tie tolerance 0.10, junk ratio 0.50):

- games with a reference: error in EUR and percent, and whether it is within
  max(10 %, 1 EUR), up or down;
- DKC and Spider-Man (no reference): only whether the price rises above typical.

The typical price of P-2 is shown for comparison. It is a measurement: when the
rule changes on purpose, run it with --write and review the diff of
p2_price_rule_metrics.json. K 3 is the user's own threshold (template value).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from domain.interfaces.game_detector import (  # noqa: E402
    DetectedGame,
    DetectionMethod,
    Platform,
)
from domain.interfaces.price_dataset_builder import (  # noqa: E402
    PriceDataset,
    PriceObservation,
)
from domain.value_objects.typical_price import (  # noqa: E402
    DEFAULT_TYPICAL_PRICE_PARAMETERS,
)
from domain.value_objects.undercut_price import UndercutPriceParameters  # noqa: E402
from infrastructure.estimators.undercut_market_price_estimator import (  # noqa: E402
    UndercutMarketPriceEstimator,
)
from infrastructure.outliers.resale_outlier_removal import ResaleOutlierRemoval  # noqa: E402
from infrastructure.statistics.default_price_statistics import (  # noqa: E402
    DefaultPriceStatistics,
)

FIXTURE_DIR = REPOSITORY_ROOT / "tests" / "fixtures" / "real_listings"
DEFAULT_DATASET = FIXTURE_DIR / "p2_price_audit.json"
DEFAULT_METRICS = FIXTURE_DIR / "p2_price_rule_metrics.json"
SWEEP = (2, 3, 4)
CHOSEN_K = 3
STEP = Decimal("0.50")
TIE = Decimal("0.10")
JUNK = Decimal("0.50")
CENT = Decimal("0.01")
STATISTICS = DefaultPriceStatistics()
FIXED = datetime(2026, 12, 13, tzinfo=UTC)


def load_fixture(path: Path = DEFAULT_DATASET) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _reference(data: dict[str, Any], key: str) -> Decimal | None:
    for reference in data["references"]:
        if reference["key"] != key:
            continue
        if reference["kind"] == "sale_price_range":
            return Decimal(reference["midpoint"])
        if reference["kind"] in ("sale_price", "current_value_accepted"):
            return Decimal(reference["value"])
    return None


def _dataset(game: dict[str, Any]) -> PriceDataset:
    detected = DetectedGame(
        canonical_name=game["game"],
        matched_text=game["game"].lower(),
        platform=Platform(game["platform"]),
        confidence=1.0,
        detection_method=DetectionMethod.EXACT_MATCH,
    )
    observations = [
        PriceObservation(
            price=Decimal(item["price"]),
            currency=item["currency"],
            listing_id=item["id"],
            title=item["title"],
            platform=detected.platform,
            source="p2_price_audit",
            raw_listing={"title": item["title"], "description": item["description"]},
        )
        for item in game["listings"]
    ]
    return PriceDataset(
        observations=observations,
        game=detected,
        created_at=FIXED,
        sample_size=len(observations),
        currency="EUR",
    )


def _price(game: dict[str, Any], k: int) -> dict[str, Any]:
    parameters = UndercutPriceParameters(
        low_junk_ratio=JUNK, many_listings=k, undercut_step=STEP, tie_tolerance=TIE
    )
    dataset = _dataset(game)
    removal = ResaleOutlierRemoval(DEFAULT_TYPICAL_PRICE_PARAMETERS, STATISTICS)
    result = removal.remove_outliers(dataset, STATISTICS.calculate(dataset))
    clean = result.clean_dataset
    estimate = UndercutMarketPriceEstimator(parameters).estimate(
        clean, STATISTICS.calculate(clean), result.removed_count
    )
    rule = estimate.price_rule
    assert rule is not None
    return {
        "price": str(estimate.estimated_price),
        "anchor": str(rule.anchor),
        "anchor_count": rule.anchor_count,
        "cheapest_ignored": rule.cheapest_ignored,
        "decision": rule.decision.value,
        "anchor_set_size": rule.anchor_set_size,
        "excluded_condition_risk": rule.excluded_count,
        "small_sample": rule.small_sample,
        "confidence": estimate.confidence_score,
    }


def _percent(error: Decimal, reference: Decimal) -> str:
    return str((error / reference * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def compute_metrics(data: dict[str, Any]) -> dict[str, Any]:
    games: dict[str, Any] = {}
    sweep = {
        str(k): {
            "failures_up": 0,
            "failures_down": 0,
            "raised_above_typical": 0,
            "total_abs_error": Decimal("0"),
        }
        for k in SWEEP
    }
    for game in data["games"]:
        key = game["key"]
        reference = _reference(data, key)
        typical = Decimal(game["p2_typical_price"])
        row: dict[str, Any] = {
            "reference": None if reference is None else str(reference),
            "typical": str(typical),
        }
        for k in SWEEP:
            cell = _price(game, k)
            price = Decimal(cell["price"])
            totals = sweep[str(k)]
            if reference is None:
                cell["raised_above_typical"] = price > typical
                totals["raised_above_typical"] += int(price > typical)
            else:
                error = price - reference
                tolerance = max(reference * Decimal("0.10"), Decimal("1.00"))
                within = abs(error) <= tolerance
                cell["error_eur"] = str(error)
                cell["error_percent"] = _percent(error, reference)
                cell["within_tolerance"] = within
                totals["total_abs_error"] += abs(error)
                if not within:
                    totals["failures_up" if error > 0 else "failures_down"] += 1
            row[f"k{k}"] = cell
        games[key] = row
    return {
        "dataset": DEFAULT_DATASET.name,
        "rule": {
            "method": "undercut_cheapest",
            "undercut_step": str(STEP),
            "anchor_tie_tolerance": str(TIE),
            "low_junk_ratio": str(JUNK),
            "tolerance": "max(10 %, 1 EUR)",
        },
        "chosen_k": CHOSEN_K,
        "games": games,
        "sweep": {
            k: {**totals, "total_abs_error": str(totals["total_abs_error"])}
            for k, totals in sweep.items()
        },
    }


def render(metrics: dict[str, Any]) -> str:
    return json.dumps(metrics, ensure_ascii=False, indent=2) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="The user's pricing rule over the P-2 price audit fixture (K sweep)."
    )
    parser.add_argument("--write", action="store_true", help=f"write {DEFAULT_METRICS.name}")
    arguments = parser.parse_args(argv)
    text = render(compute_metrics(load_fixture()))
    if arguments.write:
        DEFAULT_METRICS.write_bytes(text.encode("utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
