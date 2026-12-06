"""Extraction benchmark over the anonymized R1 real lot listings (no network).

Runs every listing through FuzzyGameDetector and RuleBasedCandidateEligibilityPolicy,
exactly as the orchestrator does before valuation, and summarizes the outcome. It is
a measurement, not a pass/fail gate: when the extractor changes on purpose, run it
with --write and review the diff of r1_baseline_metrics.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from domain.entities.candidate_classification import CandidateDisposition  # noqa: E402
from domain.entities.candidate_listing import CandidateListing  # noqa: E402
from domain.entities.sale_terms import SaleFragmentKind, assess_sale_terms  # noqa: E402
from domain.interfaces.game_detector import ListingText  # noqa: E402
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog  # noqa: E402
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (  # noqa: E402
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector  # noqa: E402

FIXTURE_DIR = REPOSITORY_ROOT / "tests" / "fixtures" / "real_listings"
DEFAULT_DATASET = FIXTURE_DIR / "r1_lots.json"
DEFAULT_METRICS = FIXTURE_DIR / "r1_baseline_metrics.json"
TOP_FRAGMENTS = 5


def load_listings(path: Path = DEFAULT_DATASET) -> list[CandidateListing]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        CandidateListing(
            item["id"],
            item["title"],
            item["description"],
            Decimal(item["price"]),
            item["currency"],
            "",
        )
        for item in data["listings"]
    ]


def _sorted_counts(counter: Counter[str]) -> dict[str, int]:
    return dict(sorted(counter.items(), key=lambda pair: (-pair[1], pair[0])))


def compute_metrics(
    listings: Sequence[CandidateListing], dataset: Path = DEFAULT_DATASET
) -> dict[str, object]:
    """Deterministic summary of how the extractor reads the listings."""
    detector = FuzzyGameDetector(PackagedGameCatalog())
    policy = RuleBasedCandidateEligibilityPolicy()
    dispositions: Counter[str] = Counter()
    reasons: dict[str, Counter[str]] = defaultdict(Counter)
    blocking_kinds: Counter[str] = Counter()
    blocking_texts: dict[str, Counter[str]] = defaultdict(Counter)
    unrecognized = 0
    for listing in listings:
        games = tuple(detector.detect_games(ListingText(listing.title, listing.description)))
        classification = policy.classify(listing, games)
        disposition = classification.disposition.value
        dispositions[disposition] += 1
        reasons[disposition][classification.reason.value] += 1
        # Fragments as the policy reads them (same included games it computes).
        included, _, _ = policy._included_games(listing.title, listing.description, games)
        fragments = assess_sale_terms(listing, included).fragments if included else ()
        if any(f.kind is SaleFragmentKind.UNKNOWN_EXTRA for f in fragments) or (
            classification.unresolved_items
        ):
            unrecognized += 1
        # Counted for every AMBIGUOUS listing, whatever its reason, as in R1.
        if classification.disposition is CandidateDisposition.AMBIGUOUS:
            for fragment in fragments:
                if fragment.blocking:
                    blocking_kinds[fragment.kind.value] += 1
                    blocking_texts[fragment.kind.value][
                        " ".join(fragment.text.lower().split())
                    ] += 1
    return {
        "dataset": dataset.relative_to(REPOSITORY_ROOT).as_posix()
        if dataset.is_relative_to(REPOSITORY_ROOT)
        else dataset.as_posix(),
        "listings": len(listings),
        "by_disposition": _sorted_counts(dispositions),
        "by_reason": {key: _sorted_counts(reasons[key]) for key in sorted(reasons)},
        "blocking_fragments_in_ambiguous_by_kind": _sorted_counts(blocking_kinds),
        "top_blocking_fragments_in_ambiguous": {
            kind: [
                [text, count] for text, count in list(_sorted_counts(texts).items())[:TOP_FRAGMENTS]
            ]
            for kind, texts in sorted(blocking_texts.items())
        },
        "listings_with_unrecognized_content": unrecognized,
    }


def render(metrics: dict[str, object]) -> str:
    return json.dumps(metrics, ensure_ascii=False, indent=2) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extraction benchmark over the anonymized R1 real lot listings."
    )
    parser.add_argument("--write", action="store_true", help=f"write {DEFAULT_METRICS.name}")
    arguments = parser.parse_args(argv)
    text = render(compute_metrics(load_listings()))
    if arguments.write:
        DEFAULT_METRICS.write_bytes(text.encode("utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
