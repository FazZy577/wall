"""Title candidate benchmark over the labelled R1 lot listings (3B-1, no network).

Every listing of r1_lots.json goes through FuzzyGameDetector and the policy's
included games, exactly as the extraction benchmark does, and then through
extract_title_candidates. The output is compared with r1_title_candidates.json
(rules in the fixture README):

- recall of (a): rows of class a whose "titulo_esperado" comes out exactly;
- (b) with a non-null "titulo_esperado": the same number, informative only;
- (c) as title: every class c text that comes out (the gate requires none);
- (d): how many come out, informative;
- the missed (a) rows with their reason, and every output that matches no label
  (to review by hand).

It is a measurement: when the extractor changes on purpose, run it with --write
and review the diff of r1_title_candidates_metrics.json.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from domain.entities.detected_game import DetectedGame  # noqa: E402
from domain.entities.title_candidates import TitleCandidate, extract_title_candidates  # noqa: E402
from domain.interfaces.game_detector import ListingText  # noqa: E402
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog  # noqa: E402
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (  # noqa: E402
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector  # noqa: E402
from tools.benchmarks.extraction_benchmark import FIXTURE_DIR, load_listings  # noqa: E402

DEFAULT_LABELS = FIXTURE_DIR / "r1_title_candidates.json"
DEFAULT_METRICS = FIXTURE_DIR / "r1_title_candidates_metrics.json"
_LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])")
_CLASSES = ("a", "b", "c", "d")


def load_labels(path: Path = DEFAULT_LABELS) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["candidates"]
    return rows


def extract_all() -> tuple[dict[str, tuple[TitleCandidate, ...]], dict[str, tuple[str, ...]]]:
    """Candidates and detected game names of every R1 listing, as the policy reads them."""
    detector = FuzzyGameDetector(PackagedGameCatalog())
    policy = RuleBasedCandidateEligibilityPolicy()
    candidates: dict[str, tuple[TitleCandidate, ...]] = {}
    names: dict[str, tuple[str, ...]] = {}
    for listing in load_listings():
        games = tuple(detector.detect_games(ListingText(listing.title, listing.description)))
        included, _, _ = policy._included_games(listing.title, listing.description, games)
        read: tuple[DetectedGame, ...] = included if included else games
        candidates[listing.listing_id] = extract_title_candidates(listing, read)
        names[listing.listing_id] = tuple(sorted({game.canonical_name.casefold() for game in read}))
    return candidates, names


def _ratio(found: int, total: int) -> str:
    if total == 0:
        return "n/a"
    return str((Decimal(found) / Decimal(total)).quantize(Decimal("0.001"), ROUND_HALF_UP))


def _miss_reason(row: dict[str, Any], detected: tuple[str, ...]) -> str:
    if not _LIST_ITEM.match(row["fragmento"]):
        return "sin marcador de lista"
    if any(name in row["titulo_esperado"] for name in detected):
        return "contiene un juego detectado"
    return "descartado por el extractor"


def compute_metrics(
    rows: list[dict[str, Any]],
    extracted: tuple[dict[str, tuple[TitleCandidate, ...]], dict[str, tuple[str, ...]]],
) -> dict[str, Any]:
    candidates, detected = extracted
    for row in rows:
        if row["clase"] not in _CLASSES:
            raise ValueError(f"unknown class {row['clase']!r} in {row['id']}")
    titles = {key: {c.title for c in value} for key, value in candidates.items()}

    def out(row: dict[str, Any], field: str) -> bool:
        return row.get(field) in titles.get(row["id"], set())

    expected_a = [row for row in rows if row["clase"] == "a"]
    expected_b = [row for row in rows if row["clase"] == "b" and row.get("titulo_esperado")]
    rows_d = [row for row in rows if row["clase"] == "d"]
    found_a = sum(out(row, "titulo_esperado") for row in expected_a)
    found_b = sum(out(row, "titulo_esperado") for row in expected_b)
    labelled: dict[str, set[str]] = {}
    for row in rows:
        labelled.setdefault(row["id"], set()).update(
            value for value in (row["texto"], row.get("titulo_esperado")) if value
        )
    return {
        "labels": DEFAULT_LABELS.relative_to(REPOSITORY_ROOT).as_posix(),
        "rows": len(rows),
        "rows_by_class": {cls: sum(row["clase"] == cls for row in rows) for cls in _CLASSES},
        "recall_a": {
            "expected": len(expected_a),
            "found": found_a,
            "recall": _ratio(found_a, len(expected_a)),
        },
        "recall_b_informative": {
            "expected": len(expected_b),
            "found": found_b,
            "recall": _ratio(found_b, len(expected_b)),
        },
        "c_as_title": [
            [row["id"], row["texto"]] for row in rows if row["clase"] == "c" and out(row, "texto")
        ],
        "d_returned_informative": {
            "rows": len(rows_d),
            "returned": sum(out(row, "texto") for row in rows_d),
        },
        "missed_a": [
            [row["id"], row["titulo_esperado"], _miss_reason(row, detected.get(row["id"], ()))]
            for row in expected_a
            if not out(row, "titulo_esperado")
        ],
        "unlabelled_outputs": [
            [listing_id, candidate.title]
            for listing_id, values in sorted(candidates.items())
            for candidate in values
            if candidate.title not in labelled.get(listing_id, set())
        ],
        "candidates": sum(len(values) for values in candidates.values()),
    }


def render(metrics: dict[str, Any]) -> str:
    return json.dumps(metrics, ensure_ascii=False, indent=2) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Title candidate benchmark over the R1 lots.")
    parser.add_argument("--write", action="store_true", help=f"write {DEFAULT_METRICS.name}")
    arguments = parser.parse_args(argv)
    text = render(compute_metrics(load_labels(), extract_all()))
    if arguments.write:
        DEFAULT_METRICS.write_bytes(text.encode("utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
