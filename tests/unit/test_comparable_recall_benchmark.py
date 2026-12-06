"""3P-2: the comparable recall benchmark runs, is deterministic and matches its saved metrics.

Not a quality gate: the lexicon work of block 3A must raise the recall and
regenerate r3p2_comparable_recall_metrics.json
(python -m tools.benchmarks.comparable_recall_benchmark --write), so the effect
on the labelled real listings shows up in the diff.
"""

from typing import Any

import pytest

from tools.benchmarks.comparable_recall_benchmark import (
    DEFAULT_METRICS,
    compute_metrics,
    load_searches,
    render,
)

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def metrics() -> dict[str, Any]:
    return compute_metrics(load_searches())


def test_benchmark_is_deterministic(metrics: dict[str, Any]) -> None:
    assert render(compute_metrics(load_searches())) == render(metrics)


def test_benchmark_matches_the_saved_metrics(metrics: dict[str, Any]) -> None:
    saved = DEFAULT_METRICS.read_text(encoding="utf-8")
    assert render(metrics) == saved, (
        "Comparable filter behaviour on the r3p2 listings changed: regenerate with "
        "'python -m tools.benchmarks.comparable_recall_benchmark --write' and review the diff."
    )


def test_every_game_is_measured(metrics: dict[str, Any]) -> None:
    games = metrics["games"]
    assert list(games) == ["smo", "dkc", "smm", "acm", "gta"]
    for game in games.values():
        assert game["valid"] + game["invalid"] + game["dudoso"] == game["listings"]
        assert (
            game["accepted_valid"] + game["accepted_invalid"] + game["accepted_dudoso"]
            == game["accepted"]
        )
        assert len(game["missed_valid"]) == game["valid"] - game["accepted_valid"]


def test_unknown_labels_are_rejected() -> None:
    searches = load_searches()
    searches[0]["listings"][0]["comparable_valido"] = "maybe"
    with pytest.raises(ValueError, match="unknown label"):
        compute_metrics(searches)
