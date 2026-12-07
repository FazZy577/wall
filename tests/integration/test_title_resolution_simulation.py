"""3B-3: R1 through the real orchestrator with a "perfect IGDB" (no network).

The stored r1_title_resolution_simulation_metrics.json is the audited measurement
(python -m tools.benchmarks.title_resolution_simulation --write); any change in the
detector, policy or resolver shows up as a diff here.
"""

import json
from collections import Counter, defaultdict
from typing import Any

import pytest

from tools.benchmarks.title_resolution_simulation import (
    CEILING,
    DEFAULT_METRICS,
    FIXTURE_DIR,
    compute_metrics,
    render,
)

pytestmark = [pytest.mark.integration, pytest.mark.slow]


@pytest.fixture(scope="module")
def metrics() -> dict[str, Any]:
    return compute_metrics()


def test_the_stored_simulation_metrics_are_current(metrics: dict[str, Any]) -> None:
    assert DEFAULT_METRICS.read_text(encoding="utf-8") == render(metrics)


def test_with_the_resolver_off_r1_is_identical_to_the_stored_baseline(
    metrics: dict[str, Any],
) -> None:
    baseline = json.loads((FIXTURE_DIR / "r1_baseline_metrics.json").read_text(encoding="utf-8"))
    reasons: dict[str, Counter[str]] = defaultdict(Counter)
    for row in metrics["off_listings"].values():
        reasons[row["disposition"]][row["reason"]] += 1
    assert metrics["runs"]["off"]["by_disposition"] == dict(
        sorted(baseline["by_disposition"].items())
    )
    assert {key: dict(value) for key, value in reasons.items()} == baseline["by_reason"]
    assert metrics["runs"]["off"]["listings_sent_to_resolver"] == 0


def test_no_lot_with_an_unresolved_title_comes_out_clean(metrics: dict[str, Any]) -> None:
    for run in metrics["runs"].values():
        assert run["clean_lots_with_unresolved_titles"] == []
        assert run["metadata_routing_failures"] == 0


def test_a_perfect_provider_unlocks_most_of_the_ceiling(metrics: dict[str, Any]) -> None:
    sufficient = metrics["runs"]["sufficient"]
    assert sufficient["deferred"] == 0
    assert sufficient["by_disposition"]["eligible_lot"] >= 10 + len(CEILING) - 2
    # The two left out keep a seed name on other platforms only (name_taken), see ESTADO.
    assert metrics["missing_from_ceiling"] == ["r1-014", "r1-022"]


def test_a_small_budget_defers_instead_of_guessing(metrics: dict[str, Any]) -> None:
    small = metrics["runs"]["small"]
    assert small["queries_used"] <= small["query_budget"] == 20
    assert small["deferred"] > 0
    assert (
        small["by_disposition"]["eligible_lot"]
        <= metrics["runs"]["sufficient"]["by_disposition"]["eligible_lot"]
    )
