"""3B-1: title candidates over the labelled R1 lots (r1_title_candidates.json).

Gates of the sub-block: recall of class (a) titles at least 90 %, and no class (c)
text ever comes out as a title. The rest is saved in
r1_title_candidates_metrics.json (python -m tools.benchmarks.title_candidates_benchmark
--write) so any change shows up in the diff.
"""

import re
from decimal import Decimal
from typing import Any

import pytest

from domain.entities.title_candidates import TitleCandidate
from tools.benchmarks.title_candidates_benchmark import (
    DEFAULT_METRICS,
    compute_metrics,
    extract_all,
    load_labels,
    render,
)

pytestmark = pytest.mark.unit

Extracted = tuple[dict[str, tuple[TitleCandidate, ...]], dict[str, tuple[str, ...]]]


@pytest.fixture(scope="module")
def extracted() -> Extracted:
    return extract_all()


@pytest.fixture(scope="module")
def metrics(extracted: Extracted) -> dict[str, Any]:
    return compute_metrics(load_labels(), extracted)


def test_recall_of_real_titles_is_at_least_ninety_percent(metrics: dict[str, Any]) -> None:
    assert Decimal(metrics["recall_a"]["recall"]) >= Decimal("0.90")


def test_no_class_c_text_comes_out_as_a_title(metrics: dict[str, Any]) -> None:
    assert metrics["c_as_title"] == []


def test_benchmark_is_deterministic(metrics: dict[str, Any]) -> None:
    assert render(compute_metrics(load_labels(), extract_all())) == render(metrics)


def test_benchmark_matches_the_saved_metrics(metrics: dict[str, Any]) -> None:
    assert render(metrics) == DEFAULT_METRICS.read_text(encoding="utf-8"), (
        "Title candidates on the R1 lots changed: regenerate with "
        "'python -m tools.benchmarks.title_candidates_benchmark --write' and review the diff."
    )


def test_fixture_follows_its_rules() -> None:
    rows = load_labels()
    assert rows
    for row in rows:
        assert re.fullmatch(r"r1-\d{3}", row["id"])
        assert row["clase"] in {"a", "b", "c", "d"}
        assert row["texto"] and row["fragmento"] and row["justificacion"]
        if row["clase"] == "a":
            assert row["titulo_esperado"]
        if row["clase"] == "b":
            assert "titulo_esperado" in row
            if row["titulo_esperado"] is None:
                assert row["motivo_sin_titulo"]
        if row["clase"] in {"c", "d"}:
            assert "titulo_esperado" not in row


def test_unknown_classes_are_rejected(extracted: Extracted) -> None:
    rows = load_labels()
    rows[0] = {**rows[0], "clase": "x"}
    with pytest.raises(ValueError, match="unknown class"):
        compute_metrics(rows, extracted)
