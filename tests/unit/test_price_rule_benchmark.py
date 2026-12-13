"""7-1: the price rule benchmark runs, is deterministic and matches its saved metrics.

It replays the K sweep (2, 3, 4) of "undercut_cheapest" over the P-2 price audit
fixture and measures each game against the user's references with tolerance
max(10 %, 1 EUR). When the rule changes on purpose, regenerate
p2_price_rule_metrics.json (python -m tools.benchmarks.price_rule_benchmark --write)
and review the diff.
"""

from typing import Any

import pytest

from tools.benchmarks.price_rule_benchmark import (
    DEFAULT_METRICS,
    compute_metrics,
    load_fixture,
    render,
)

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def metrics() -> dict[str, Any]:
    return compute_metrics(load_fixture())


def test_benchmark_is_deterministic(metrics: dict[str, Any]) -> None:
    assert render(compute_metrics(load_fixture())) == render(metrics)


def test_benchmark_matches_the_saved_metrics(metrics: dict[str, Any]) -> None:
    saved = DEFAULT_METRICS.read_text(encoding="utf-8")
    assert render(metrics) == saved, (
        "The price rule on the P-2 fixture changed: regenerate with "
        "'python -m tools.benchmarks.price_rule_benchmark --write' and review the diff."
    )


def test_the_template_k_passes_and_the_sweep_is_complete(metrics: dict[str, Any]) -> None:
    assert set(metrics["sweep"]) == {"2", "3", "4"}
    assert len(metrics["games"]) == 12
    chosen = metrics["sweep"]["3"]
    assert chosen["failures_up"] == 0 and chosen["failures_down"] == 0
    assert chosen["raised_above_typical"] == 0
    assert metrics["chosen_k"] == 3
