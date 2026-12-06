"""Comparable filter recall over the labelled real listings (no network).

Each listing of r3p2_typical_price_comparables.json (four games) and of
r3_0_gta_v_ps4_comparables.json (GTA V PS4, labelled in 3A-2) carries a ground-truth label
"comparable_valido" (true / false / "dudoso", rules in the fixture README). The
listings of each search go through the bot's own collector (detector, target
identity and RuleBasedComparableFilter), replayed offline, and the accepted ones
are compared with the labels:

- recall = accepted valid / valid (the number the lexicon work of block 3A must raise);
- precision = accepted valid / (accepted valid + accepted invalid); "dudoso"
  listings count in neither.

It is a measurement, not a pass/fail gate: when the filter changes on purpose,
run it with --write and review the diff of r3p2_comparable_recall_metrics.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from domain.entities.comparable_listing import ComparableListing  # noqa: E402
from domain.entities.detected_game import DetectedGame  # noqa: E402
from domain.interfaces.game_detector import ListingText  # noqa: E402
from domain.interfaces.marketplace_search import IMarketplaceSearch  # noqa: E402
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog  # noqa: E402
from infrastructure.collectors.wallapop_price_collector import (  # noqa: E402
    WallapopPriceCollector,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector  # noqa: E402
from infrastructure.filters.rule_based_comparable_filter import (  # noqa: E402
    RuleBasedComparableFilter,
)

FIXTURE_DIR = REPOSITORY_ROOT / "tests" / "fixtures" / "real_listings"
DEFAULT_DATASET = FIXTURE_DIR / "r3p2_typical_price_comparables.json"
GTA_V_DATASET = FIXTURE_DIR / "r3_0_gta_v_ps4_comparables.json"
DEFAULT_METRICS = FIXTURE_DIR / "r3p2_comparable_recall_metrics.json"
LABELS = (True, False, "dudoso")
RATIO = Decimal("0.0001")


class ReplayedSearch(IMarketplaceSearch):
    """Returns the stored listings of one search, whatever the keywords."""

    def __init__(self, listings: Sequence[dict[str, Any]]) -> None:
        self._listings = listings

    async def search_listings(
        self, keywords: str, latitude: float, longitude: float, max_results: int
    ) -> list[dict[str, Any]]:
        del keywords, latitude, longitude, max_results
        return [dict(listing) for listing in self._listings]


def load_searches(path: Path = DEFAULT_DATASET) -> list[dict[str, Any]]:
    """The four r3p2 searches, then GTA V PS4 (3-0) as the fifth game "gta"."""
    searches: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["searches"]
    gta = json.loads(GTA_V_DATASET.read_text(encoding="utf-8"))
    searches.append(
        {
            "key": "gta",
            "query": "Grand Theft Auto V PS4",
            "target": gta["target"],
            "listings": gta["listings"],
        }
    )
    return searches


def target_game(search: dict[str, Any], detector: FuzzyGameDetector) -> DetectedGame:
    name = search["target"]["canonical_name"]
    platform = search["target"]["platform"]
    games = detector.detect_games(ListingText(f"{name} {platform}", ""))
    return next(
        game for game in games if game.canonical_name == name and game.platform.value == platform
    )


def accepted_comparables(search: dict[str, Any]) -> list[ComparableListing]:
    """The listings of one search that the bot's collector keeps as comparables."""
    catalog = PackagedGameCatalog()
    detector = FuzzyGameDetector(catalog)
    collector = WallapopPriceCollector(
        marketplace_search=ReplayedSearch(search["listings"]),
        game_detector=detector,
        comparable_filter=RuleBasedComparableFilter(game_names=catalog),
    )
    return asyncio.run(
        collector.collect_comparables(target_game(search, detector), 40.4168, -3.7038)
    )


def _ratio(numerator: int, denominator: int) -> str | None:
    if denominator == 0:
        return None
    return str((Decimal(numerator) / Decimal(denominator)).quantize(RATIO, ROUND_HALF_UP))


def _game_metrics(search: dict[str, Any]) -> dict[str, Any]:
    labels = {item["id"]: item["comparable_valido"] for item in search["listings"]}
    accepted = {comparable.listing_id for comparable in accepted_comparables(search)}
    valid = [listing_id for listing_id, label in labels.items() if label is True]
    true_positives = sum(labels[listing_id] is True for listing_id in accepted)
    false_positives = sum(labels[listing_id] is False for listing_id in accepted)
    return {
        "target": f"{search['target']['canonical_name']} / {search['target']['platform']}",
        "listings": len(labels),
        "valid": len(valid),
        "invalid": sum(label is False for label in labels.values()),
        "dudoso": sum(label == "dudoso" for label in labels.values()),
        "accepted": len(accepted),
        "accepted_valid": true_positives,
        "accepted_invalid": false_positives,
        "accepted_dudoso": len(accepted) - true_positives - false_positives,
        "recall": _ratio(true_positives, len(valid)),
        "precision": _ratio(true_positives, true_positives + false_positives),
        "missed_valid": [listing_id for listing_id in valid if listing_id not in accepted],
        "accepted_invalid_ids": sorted(
            listing_id for listing_id in accepted if labels[listing_id] is False
        ),
    }


def compute_metrics(searches: Sequence[dict[str, Any]]) -> dict[str, object]:
    """Deterministic per-game recall and precision of the comparable filter."""
    for search in searches:
        for item in search["listings"]:
            if item["comparable_valido"] not in LABELS:
                raise ValueError(f"{item['id']}: unknown label {item['comparable_valido']!r}")
    games = {search["key"]: _game_metrics(search) for search in searches}
    valid = sum(game["valid"] for game in games.values())
    accepted_valid = sum(game["accepted_valid"] for game in games.values())
    accepted_invalid = sum(game["accepted_invalid"] for game in games.values())
    return {
        "datasets": [DEFAULT_DATASET.name, GTA_V_DATASET.name],
        "games": games,
        "total": {
            "valid": valid,
            "accepted_valid": accepted_valid,
            "accepted_invalid": accepted_invalid,
            "recall": _ratio(accepted_valid, valid),
            "precision": _ratio(accepted_valid, accepted_valid + accepted_invalid),
        },
    }


def render(metrics: dict[str, object]) -> str:
    return json.dumps(metrics, ensure_ascii=False, indent=2) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Comparable filter recall over the labelled real listings (r3p2 and GTA V)."
    )
    parser.add_argument("--write", action="store_true", help=f"write {DEFAULT_METRICS.name}")
    arguments = parser.parse_args(argv)
    text = render(compute_metrics(load_searches()))
    if arguments.write:
        DEFAULT_METRICS.write_bytes(text.encode("utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
