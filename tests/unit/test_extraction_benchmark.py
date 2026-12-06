"""3-0: the R1 extraction benchmark runs, is deterministic and matches its saved metrics.

This is not a quality gate: any intended extractor change must regenerate
r1_baseline_metrics.json (python -m tools.benchmarks.extraction_benchmark --write),
so the effect on the 109 real listings shows up in the diff.
"""

import json
import re

import pytest

from tools.benchmarks.extraction_benchmark import (
    DEFAULT_DATASET,
    DEFAULT_METRICS,
    compute_metrics,
    load_listings,
    render,
)

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def metrics() -> dict[str, object]:
    return compute_metrics(load_listings())


def test_benchmark_is_deterministic(metrics: dict[str, object]) -> None:
    assert render(compute_metrics(load_listings())) == render(metrics)


def test_benchmark_matches_the_saved_baseline(metrics: dict[str, object]) -> None:
    saved = DEFAULT_METRICS.read_text(encoding="utf-8")
    assert render(metrics) == saved, (
        "Extractor behaviour on the R1 listings changed: regenerate the baseline with "
        "'python -m tools.benchmarks.extraction_benchmark --write' and review the diff."
    )


def test_baseline_covers_every_listing(metrics: dict[str, object]) -> None:
    by_disposition = metrics["by_disposition"]
    assert isinstance(by_disposition, dict)
    assert metrics["listings"] == 109 == sum(by_disposition.values())


def test_dataset_has_no_links_to_real_listings() -> None:
    text = DEFAULT_DATASET.read_text(encoding="utf-8")
    data = json.loads(text)
    assert [item["id"] for item in data["listings"]] == [
        f"r1-{index:03d}" for index in range(1, 110)
    ]
    assert {key for item in data["listings"] for key in item} == {
        "id",
        "title",
        "description",
        "price",
        "currency",
    }
    assert not re.search(r"https?://|www\.|wallapop\.com", text, re.IGNORECASE)
    assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
