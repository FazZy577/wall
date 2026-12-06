"""Extraction benchmark over the anonymized R1 real lot listings (no network).

Runs every listing through FuzzyGameDetector and RuleBasedCandidateEligibilityPolicy,
exactly as the orchestrator does before valuation, and summarizes the outcome. It is
a measurement, not a pass/fail gate: when the extractor changes on purpose, run it
with --write and review the diff of r1_baseline_metrics.json.

3A-2 adds "blockers_per_ambiguous_listing": for every AMBIGUOUS listing, the set of
blocker CATEGORIES it still has (see BLOCKER_CATEGORIES), a histogram of how many
categories each listing has, which category the single-category listings have, and
a read-only simulation of how many listings would become eligible if each category
alone disappeared. It never changes the production code paths.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from domain.entities import sale_text_lexicon as lexicon  # noqa: E402
from domain.entities.candidate_classification import (  # noqa: E402
    CandidateClassification,
    CandidateClassificationReason,
    CandidateDisposition,
)
from domain.entities.candidate_listing import CandidateListing  # noqa: E402
from domain.entities.detected_game import DetectedGame  # noqa: E402
from domain.entities.sale_terms import (  # noqa: E402
    PriceBasis,
    SaleFragment,
    SaleFragmentKind,
    SaleTerms,
    assess_sale_terms,
)
from domain.interfaces.game_detector import ListingText  # noqa: E402
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog  # noqa: E402
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (  # noqa: E402
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector  # noqa: E402
from infrastructure.matching.platform_lexical_matcher import PlatformLexicalMatcher  # noqa: E402

FIXTURE_DIR = REPOSITORY_ROOT / "tests" / "fixtures" / "real_listings"
DEFAULT_DATASET = FIXTURE_DIR / "r1_lots.json"
DEFAULT_METRICS = FIXTURE_DIR / "r1_baseline_metrics.json"
TOP_FRAGMENTS = 5
# What still blocks an AMBIGUOUS listing, by the block that would fix it.
BLOCKER_CATEGORIES = (
    "juego_no_reconocido",  # a listed game the catalog does not know, or a count above it
    "edicion",  # an edition or variant (3E)
    "riesgo_por_juego",  # condition risk of one game (3D)
    "multiplataforma",  # another platform than the included games (3C)
    "precio_por_juego",  # a price per game or an unresolved price basis
    "alias_o_subtitulo",  # a known game with extra name words (3B)
    "otro",  # anything else (context only, open-ended quantities, other text)
)
_FRAGMENT_MONEY = re.compile(r"\d+(?:[.,]\d{1,2})?\s*(?:€|euros?\b|eur\b)", re.IGNORECASE)
_LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])")
_MATCHER = PlatformLexicalMatcher()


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


def _fragment_category(
    fragment: SaleFragment,
    included: tuple[DetectedGame, ...],
    policy: RuleBasedCandidateEligibilityPolicy,
) -> str:
    """The block that would remove one blocking fragment (first rule that applies)."""
    normalized = PlatformLexicalMatcher.normalize_text(fragment.text)
    platforms = {game.platform for game in included}
    if fragment.kind is SaleFragmentKind.CONDITION_RISK:
        return "riesgo_por_juego"
    if _FRAGMENT_MONEY.search(fragment.text):
        return "precio_por_juego"
    if policy._has_unsupported_variant(normalized):
        return "edicion"
    if any(mention.platform not in platforms for mention in _MATCHER.find_mentions(normalized)):
        return "multiplataforma"
    if fragment.kind is SaleFragmentKind.IDENTITY_CONFLICT:
        return "alias_o_subtitulo"
    if _LIST_ITEM.match(fragment.text) or lexicon.COUNT_CLAIM.search(normalized):
        return "juego_no_reconocido"
    return "otro"


def blocker_categories(
    classification: CandidateClassification,
    terms: SaleTerms | None,
    included: tuple[DetectedGame, ...],
    policy: RuleBasedCandidateEligibilityPolicy,
    *,
    detected: bool,
) -> frozenset[str]:
    """Blocker categories of one AMBIGUOUS listing (read-only, measurement only).

    A listing stopped before its content is read (no game the catalog knows, or
    none included) also carries that: nothing in it could be valued.
    """
    reason = classification.reason
    categories: set[str] = set()
    if not included:
        categories.add("otro" if detected else "juego_no_reconocido")
    if reason is CandidateClassificationReason.AMBIGUOUS_MULTIPLATFORM:
        categories.add("multiplataforma")
    if reason is CandidateClassificationReason.UNSUPPORTED_EDITION:
        categories.add("edicion")
    if terms is not None:
        categories.update(
            _fragment_category(fragment, included, policy) for fragment in terms.blocking_fragments
        )
        if terms.price_basis is PriceBasis.UNRESOLVED:
            categories.add("precio_por_juego")
        if not terms.quantity_evidence_resolved:
            categories.add("otro")  # open-ended or conflicting quantities outside the list
    return frozenset(categories or {"otro"})


def _blocker_summary(
    rows: Sequence[tuple[frozenset[str], bool]],
) -> dict[str, object]:
    """Histogram, single category and the removal simulation over AMBIGUOUS listings.

    A listing is unlockable by a category when removing that category leaves no
    blocker and the policy found at least one included game to value.
    """
    histogram = Counter(str(len(categories)) for categories, _ in rows)
    single = Counter(next(iter(categories)) for categories, _ in rows if len(categories) == 1)
    unlockable = {
        category: sum(1 for categories, has_games in rows if has_games and categories <= {category})
        for category in BLOCKER_CATEGORIES
    }
    return {
        "ambiguous_listings": len(rows),
        "listings_by_category_count": dict(sorted(histogram.items(), key=lambda p: int(p[0]))),
        "single_category": {category: single[category] for category in BLOCKER_CATEGORIES},
        "listings_with_category": {
            category: sum(category in categories for categories, _ in rows)
            for category in BLOCKER_CATEGORIES
        },
        "unlockable_if_category_removed": unlockable,
    }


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
    blocker_rows: list[tuple[frozenset[str], bool]] = []
    for listing in listings:
        games = tuple(detector.detect_games(ListingText(listing.title, listing.description)))
        classification = policy.classify(listing, games)
        disposition = classification.disposition.value
        dispositions[disposition] += 1
        reasons[disposition][classification.reason.value] += 1
        # Fragments as the policy reads them (same included games it computes).
        included, _, _ = policy._included_games(listing.title, listing.description, games)
        terms = assess_sale_terms(listing, included) if included else None
        fragments = terms.fragments if terms is not None else ()
        if classification.disposition is CandidateDisposition.AMBIGUOUS:
            blocker_rows.append(
                (
                    blocker_categories(
                        classification, terms, included, policy, detected=bool(games)
                    ),
                    bool(included),
                )
            )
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
        "blockers_per_ambiguous_listing": _blocker_summary(blocker_rows),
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
