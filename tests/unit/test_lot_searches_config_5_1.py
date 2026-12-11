"""5-1: free-text lot searches in the configuration (validation and the example)."""

import tomllib
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from domain.entities.detected_game import Platform
from presentation.cli.config import MAX_LOT_SEARCH_PAGES, SearchConfig
from presentation.cli.config_loader import load_app_config

EXAMPLE = Path(__file__).resolve().parents[2] / "config.discovery.example.toml"
USER_SEARCHES = (
    "lote juegos ps3",
    "lote juegos ps4",
    "lote juegos ps5",
    "lote juegos xbox 360",
    "lote juegos xbox one",
    "lote juegos xbox series",
    "lote juegos switch",
    "lote juegos switch 2",
)


def _search(**overrides: Any) -> SearchConfig:
    values: dict[str, Any] = {
        "strategy": "discovery",
        "max_queries": 10,
        "max_results_per_query": 20,
    }
    values.update(overrides)
    return SearchConfig(**values)


def test_a_lot_search_is_trimmed_and_has_defaults() -> None:
    config = _search(lot_searches=[{"text": "  lote juegos ps4 "}])
    (only,) = config.lot_searches
    assert only.text == "lote juegos ps4"
    assert only.pages == 1
    assert only.platform is None


def test_the_platform_label_is_a_known_platform() -> None:
    config = _search(
        lot_searches=[{"text": "lote juegos switch 2", "platform": "Nintendo Switch 2"}]
    )
    assert config.lot_searches[0].platform is Platform.SWITCH_2
    with pytest.raises(ValidationError, match="platform"):
        _search(lot_searches=[{"text": "lote", "platform": "Unknown"}])
    with pytest.raises(ValidationError, match="platform"):
        _search(lot_searches=[{"text": "lote", "platform": "Atari"}])


@pytest.mark.parametrize("text", ["", "   ", "\t\n"])
def test_an_empty_text_is_rejected(text: str) -> None:
    with pytest.raises(ValidationError, match="text"):
        _search(lot_searches=[{"text": text}])


@pytest.mark.parametrize("pages", [0, -1, MAX_LOT_SEARCH_PAGES + 1, True, 1.5, "2"])
def test_pages_out_of_range_are_rejected(pages: object) -> None:
    with pytest.raises(ValidationError, match="pages"):
        _search(lot_searches=[{"text": "lote juegos ps4", "pages": pages}])


def test_the_page_limit_is_the_one_of_the_client() -> None:
    # Same cap as [wallapop] max_pages: 8 searches x 3 pages = 24 requests already.
    assert MAX_LOT_SEARCH_PAGES == 3
    config = _search(lot_searches=[{"text": "lote juegos ps4", "pages": 3}])
    assert config.lot_searches[0].pages == 3


def test_texts_that_are_equal_once_normalized_are_duplicates() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        _search(lot_searches=[{"text": "lote juegos ps4"}, {"text": "  LOTE   juegos PS4 "}])


def test_discovery_needs_lot_searches_or_platforms() -> None:
    with pytest.raises(ValidationError, match="lot_searches or discovery_platforms"):
        _search()
    with pytest.raises(ValidationError, match="lot_searches or discovery_platforms"):
        _search(lot_searches=[], discovery_platforms=[])
    assert _search(discovery_platforms=["PS4"]).discovery_platforms == (Platform.PS4,)


def test_lot_searches_need_the_discovery_strategy() -> None:
    with pytest.raises(ValidationError, match="lot_searches require discovery"):
        _search(
            strategy="canonical_only",
            targets=[{"canonical_name": "Grand Theft Auto V", "platform": "PS4"}],
            lot_searches=[{"text": "lote juegos ps4"}],
        )


def test_there_is_no_price_filter_because_the_client_has_none() -> None:
    with pytest.raises(ValidationError):
        _search(lot_searches=[{"text": "lote juegos ps4", "max_price": "50"}])


def test_at_most_twenty_lot_searches() -> None:
    searches = [{"text": f"lote juegos {index}"} for index in range(21)]
    with pytest.raises(ValidationError, match="at most 20"):
        _search(max_queries=20, lot_searches=searches)


def test_the_example_has_the_eight_user_searches_with_one_page(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    config = load_app_config(config_path)
    assert tuple(search.text for search in config.search.lot_searches) == USER_SEARCHES
    assert all(search.pages == 1 for search in config.search.lot_searches)
    assert config.search.max_queries >= len(USER_SEARCHES)
    raw = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))
    assert len(raw["search"]["lot_searches"]) == 8


def test_the_example_explains_that_the_label_is_not_platform_evidence() -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    assert "NOT evidence of the platform" in text
