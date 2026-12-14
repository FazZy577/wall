"""3A-3a: P-2 lot texts with the expected titles, line by line (ground truth).

tests/fixtures/real_listings/p2_lot_texts.json holds the item lists of the 54 P-2
lots, redacted, with synthetic ids and one label per line (README, "P-2 lot
texts"). It is the truth for the title candidates of a lot:

- privacy and format of the fixture;
- the candidates of extract_title_candidates, read with the packaged catalog and
  the policy's included games exactly as the R1 benchmark does, keep the precision
  and the recall measured in 3A-3a (a gate: they may rise, never fall), and every
  unbulleted, multi-title and copy line is found. Offline.
"""

import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from domain.entities.candidate_listing import CandidateListing
from domain.entities.sale_terms import _LIST_MARKER, _normalize
from domain.entities.title_candidates import TitleCandidate, extract_title_candidates
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector

pytestmark = pytest.mark.integration

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "real_listings" / "p2_lot_texts.json"
DATA: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
LOTS: list[dict[str, Any]] = DATA["lots"]
# Measured in 3A-3a (before -> after): precision 0.925 -> 0.934, recall 0.841 -> 0.970.
MIN_PRECISION = Decimal("0.934")
MIN_RECALL = Decimal("0.970")


def test_fixture_is_anonymized() -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    assert [lot["id"] for lot in LOTS] == [f"p2l-{n:03d}" for n in range(1, len(LOTS) + 1)]
    assert not re.search(r"https?://|www\.|wallapop\.com/", text)
    assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}", text)
    assert not re.search(
        r"(?<![\d.,])(?:\+34\s?)?[6789]\d{2}[\s.-]?\d{3}[\s.-]?\d{3}(?![\d.,])", text
    )
    assert "[UBICACION]" in text
    for lot in LOTS:
        assert set(lot) == {
            "id",
            "disposicion_p2",
            "title",
            "description",
            "price",
            "currency",
            "lineas",
        }


def test_every_line_has_one_label() -> None:
    classes: Counter[str] = Counter()
    for lot in LOTS:
        lines = [
            lot["title"],
            *(line.strip() for line in lot["description"].split("\n") if line.strip()),
        ]
        assert [row["texto"] for row in lot["lineas"]] == lines
        assert [row["n"] for row in lot["lineas"]] == list(range(len(lines)))
        for row in lot["lineas"]:
            classes[row["clase"]] += 1
            if row["clase"] == "juego":
                assert row["esperado"] and "motivo" not in row
                for expected in row["esperado"]:
                    assert expected["titulo"] == _normalize(expected["titulo"])
                    assert type(expected["copias"]) is int and expected["copias"] >= 1
            else:
                assert row["clase"] in {"no_juego", "duda"}
                assert row["esperado"] == [] and row["motivo"]
    assert classes == {"juego": 373, "no_juego": 186, "duda": 19}


def _phenomena(row: dict[str, Any]) -> set[str]:
    found = {"vineta" if _LIST_MARKER.match(row["texto"]) else "otra"}
    if len(row["esperado"]) > 1:
        found.add("varios")
    if any(expected["copias"] > 1 for expected in row["esperado"]):
        found.add("copias")
    return found


@pytest.fixture(scope="module")
def measured() -> dict[str, Counter[str]]:
    detector = FuzzyGameDetector(PackagedGameCatalog())
    policy = RuleBasedCandidateEligibilityPolicy()
    stats: dict[str, Counter[str]] = {}
    for lot in LOTS:
        listing = CandidateListing(
            lot["id"], lot["title"], lot["description"], Decimal(lot["price"]), "EUR", ""
        )
        games = tuple(detector.detect_games(ListingText(listing.title, listing.description)))
        included, _, _ = policy._included_games(listing.title, listing.description, games)
        read = included if included else games
        names = {_normalize(v) for game in read for v in (game.canonical_name, game.matched_text)}
        candidates = extract_title_candidates(listing, read)
        _count_candidates(stats, lot["lineas"], candidates)
        _count_expected(stats, lot["lineas"], candidates, names - {""})
    return stats


def _count_candidates(
    stats: dict[str, Counter[str]],
    rows: list[dict[str, Any]],
    candidates: tuple[TitleCandidate, ...],
) -> None:
    for candidate in candidates:
        row = next(r for r in rows if r["n"] > 0 and candidate.fragment.strip() in r["texto"])
        if row["clase"] == "duda":
            continue  # "?" lines stay out of precision and recall
        expected = next((e for e in row["esperado"] if e["titulo"] == candidate.title), None)
        for phenomenon in _phenomena(row) | {"total"}:
            counter = stats.setdefault(phenomenon, Counter())
            counter["candidates"] += 1
            counter["correct"] += expected is not None
            counter["copies_wrong"] += (
                expected is not None and expected["copias"] != candidate.copies
            )


def _count_expected(
    stats: dict[str, Counter[str]],
    rows: list[dict[str, Any]],
    candidates: tuple[TitleCandidate, ...],
    names: set[str],
) -> None:
    titles = {candidate.title for candidate in candidates}
    for row in rows:
        for expected in row["esperado"]:
            if any(re.search(rf"\b{re.escape(name)}\b", expected["titulo"]) for name in names):
                continue  # a detected game is not a candidate by design
            for phenomenon in _phenomena(row) | {"total"}:
                counter = stats.setdefault(phenomenon, Counter())
                counter["expected"] += 1
                counter["found"] += expected["titulo"] in titles


def _ratio(found: int, total: int) -> Decimal:
    return (Decimal(found) / Decimal(total)).quantize(Decimal("0.001"))


def test_precision_and_recall_never_fall(measured: dict[str, Counter[str]]) -> None:
    total = measured["total"]
    assert _ratio(total["correct"], total["candidates"]) >= MIN_PRECISION
    assert _ratio(total["found"], total["expected"]) >= MIN_RECALL


def test_unbulleted_multi_title_and_copy_lines_are_all_found(
    measured: dict[str, Counter[str]],
) -> None:
    for phenomenon in ("otra", "varios", "copias"):
        counter = measured[phenomenon]
        assert counter["found"] == counter["expected"] > 0, phenomenon
        assert counter["correct"] == counter["candidates"] or phenomenon == "otra", phenomenon
    assert measured["total"]["copies_wrong"] == 0
