"""ROB-2: no contact data reaches the database; the analysis keeps the original text.

Every phone number and address here is synthetic.
"""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from application.interfaces.listing_observation_recorder import ListingObservation
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import Platform
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from infrastructure.discovery.sqlite_catalog_discovery_recorder import (
    SqliteCatalogDiscoveryRecorder,
)
from infrastructure.metadata.scheduled_provider import ScheduledMetadataProvider

pytestmark = pytest.mark.integration

TITLE = "Lote 3 juegos PS4 tlf 612 345 678"
DESCRIPTION = "Escribe a vendedor@example.com o wa.me/34698765432, IG @retro_juegos. 15 euros"
CLEAN_TITLE = "Lote 3 juegos PS4 tlf [TELEFONO]"
CLEAN_DESCRIPTION = "Escribe a [EMAIL] o [CONTACTO], IG [CONTACTO]. 15 euros"
NOW = datetime(2026, 12, 11, 19, 0, tzinfo=UTC)
SECRETS = ("612 345", "345 678", "vendedor@", "example.com", "wa.me", "698765432", "@retro")


def _dump(path: Path) -> str:
    """Every text cell of every table, to look for contact data anywhere."""
    cells: list[str] = []
    with closing(sqlite3.connect(path)) as connection:
        tables = [
            r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
        for table in tables:
            for row in connection.execute(f'SELECT * FROM "{table}"'):
                cells.extend(str(value) for value in row if value is not None)
    return "\n".join(cells)


def _assert_clean(path: Path) -> None:
    dump = _dump(path)
    leaked = [secret for secret in SECRETS if secret in dump]
    assert leaked == [], leaked


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["unknown", "ignored"])
async def test_observations_are_stored_redacted(tmp_path: Path, status: str) -> None:
    path = tmp_path / "store.sqlite3"
    recorder = SqliteCatalogDiscoveryRecorder(path)
    observation = ListingObservation(
        "listing-1",
        TITLE,
        DESCRIPTION,
        Decimal("15"),
        "EUR",
        NOW,
        status,  # type: ignore[arg-type]
    )
    await recorder.record_observation(observation)
    with closing(sqlite3.connect(path)) as connection:
        stored = connection.execute(
            "SELECT title, description FROM listing_observations"
        ).fetchall()
    assert stored == [(CLEAN_TITLE, CLEAN_DESCRIPTION)]
    _assert_clean(path)
    # the same listing seen again is still one version (redaction is deterministic)
    await recorder.record_observation(observation)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("SELECT seen_count FROM listing_observations").fetchone() == (2,)


@pytest.mark.asyncio
async def test_unrecognized_candidates_are_stored_redacted(tmp_path: Path) -> None:
    path = tmp_path / "store.sqlite3"
    recorder = SqliteCatalogDiscoveryRecorder(path)
    await recorder.record_unrecognized_candidate(
        listing_id="listing-2", original_title=TITLE, observed_at=NOW
    )
    _assert_clean(path)
    with closing(sqlite3.connect(path)) as connection:
        (example,) = connection.execute(
            "SELECT example_title FROM catalog_discovery_observations"
        ).fetchone()
    assert example == CLEAN_TITLE


def _listing() -> CandidateListing:
    return CandidateListing("listing-3", TITLE, DESCRIPTION, Decimal("15"), "EUR", "")


def test_metadata_resolutions_are_stored_redacted(tmp_path: Path) -> None:
    registry = SqliteGameRegistry(tmp_path / "registry.sqlite3")
    registry.record_resolution(_listing(), "juegos", Platform.PS4, "not_found", ())
    _assert_clean(registry.database_path)


def test_the_metadata_watchlist_is_stored_redacted(tmp_path: Path) -> None:
    registry = SqliteGameRegistry(tmp_path / "registry.sqlite3")
    provider = ScheduledMetadataProvider(AsyncMock(), registry.database_path, clock=lambda: 1.0)
    provider.remember(_listing(), "juegos", Platform.PS4)
    _assert_clean(registry.database_path)
    (listing,) = provider.due_listings(5)
    assert (listing.title, listing.description) == (CLEAN_TITLE, CLEAN_DESCRIPTION)
