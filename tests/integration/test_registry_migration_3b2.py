"""3B-2: the registry gains games.source / learned_at and metadata_resolutions.subject
with ALTER TABLE ADD COLUMN, keeps every row and id, and is idempotent.

The "previous version" database is built with the schema the registry had before
3B-2 (copied here on purpose, so the test does not depend on the current code),
holding seed games, a game learned by B09 with its reference and its evidence, and
a provisional game written by the discovery recorder.
"""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import Platform
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from tests.integration.test_external_game_metadata import metadata

pytestmark = pytest.mark.integration

PREVIOUS_SCHEMA = (
    """CREATE TABLE games (
        game_id TEXT PRIMARY KEY, canonical_name TEXT NOT NULL,
        aliases_json TEXT NOT NULL, status TEXT NOT NULL)""",
    """CREATE TABLE game_releases (
        release_id TEXT PRIMARY KEY, game_id TEXT NOT NULL REFERENCES games(game_id),
        platform TEXT NOT NULL, edition TEXT NOT NULL, media_format TEXT NOT NULL,
        status TEXT NOT NULL, aliases_json TEXT NOT NULL,
        UNIQUE(game_id, platform, edition, media_format))""",
    """CREATE TABLE external_game_references (
        provider TEXT NOT NULL, external_id TEXT NOT NULL,
        game_id TEXT NOT NULL REFERENCES games(game_id), PRIMARY KEY(provider, external_id))""",
    """CREATE TABLE metadata_resolutions (
        attempt_id INTEGER PRIMARY KEY, listing_id TEXT NOT NULL,
        title TEXT NOT NULL, description TEXT NOT NULL, query TEXT NOT NULL,
        platform TEXT NOT NULL, status TEXT NOT NULL, candidates_json TEXT NOT NULL,
        game_id TEXT REFERENCES games(game_id), release_id TEXT REFERENCES game_releases(release_id),
        attempted_at TEXT NOT NULL)""",
)
PREVIOUS_ROWS = (
    "INSERT INTO games VALUES ('seed-fifa17', 'FIFA 17', '[]', 'confirmed')",
    "INSERT INTO games VALUES ('seed-gta5', 'Grand Theft Auto V', '[\"GTA V\"]', 'confirmed')",
    "INSERT INTO games VALUES ('b09-zyxqv', 'Zyxqv Odyssey IX', '[\"Odisea Zyxqv IX\"]', 'confirmed')",
    "INSERT INTO games VALUES ('prov-1', 'vendo juego raro', '[]', 'provisional')",
    "INSERT INTO game_releases VALUES ('seed-fifa17-ps3', 'seed-fifa17', 'PS3', 'standard', "
    "'physical', 'confirmed', '[]')",
    "INSERT INTO game_releases VALUES ('seed-gta5-ps4', 'seed-gta5', 'PS4', 'standard', "
    "'physical', 'confirmed', '[\"GTA 5\"]')",
    "INSERT INTO game_releases VALUES ('b09-zyxqv-ps5', 'b09-zyxqv', 'PS5', 'standard', "
    "'physical', 'confirmed', '[]')",
    "INSERT INTO external_game_references VALUES ('igdb', '424242', 'b09-zyxqv')",
    "INSERT INTO metadata_resolutions VALUES (1, 'new-game', 'Zyxqv PS5', 'Juego fisico', "
    "'zyxqv odyssey ix', 'PS5', 'confirmed', '[]', 'b09-zyxqv', 'b09-zyxqv-ps5', "
    "'2026-12-01T10:00:00+00:00')",
)
TABLES = ("games", "game_releases", "external_game_references", "metadata_resolutions")


def previous_version_database(path: Path) -> Path:
    with closing(sqlite3.connect(path)) as connection, connection:
        for statement in (*PREVIOUS_SCHEMA, *PREVIOUS_ROWS):
            connection.execute(statement)
    return path


def dump(path: Path) -> dict[str, list[tuple[object, ...]]]:
    with closing(sqlite3.connect(path)) as connection:
        return {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
            for table in TABLES
        } | {
            "schema": connection.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name"
            ).fetchall()
        }


def columns(path: Path, table: str) -> list[str]:
    with closing(sqlite3.connect(path)) as connection:
        return [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]


def test_migration_adds_the_columns_and_keeps_every_row_and_id(tmp_path: Path) -> None:
    path = previous_version_database(tmp_path / "registry.sqlite3")
    before = dump(path)
    SqliteGameRegistry(path)
    after = dump(path)
    assert columns(path, "games") == [
        "game_id",
        "canonical_name",
        "aliases_json",
        "status",
        "source",
        "learned_at",
    ]
    assert columns(path, "metadata_resolutions")[-1] == "subject"
    # Same rows and ids, each with the new columns at their defaults.
    assert after["games"] == [(*row, "seed", None) for row in before["games"]]
    assert after["metadata_resolutions"] == [
        (*row, "listing") for row in before["metadata_resolutions"]
    ]
    for table in ("game_releases", "external_game_references"):
        assert after[table] == before[table]


def test_migration_is_idempotent(tmp_path: Path) -> None:
    path = previous_version_database(tmp_path / "registry.sqlite3")
    SqliteGameRegistry(path)
    once = dump(path)
    SqliteGameRegistry(path)
    SqliteGameRegistry(path).list_games()
    assert dump(path) == once


def test_a_new_database_has_the_same_schema_as_a_migrated_one(tmp_path: Path) -> None:
    migrated = previous_version_database(tmp_path / "old.sqlite3")
    SqliteGameRegistry(migrated)
    fresh = tmp_path / "new.sqlite3"
    SqliteGameRegistry(fresh)
    for table in (*TABLES, "discarded_aliases"):
        assert columns(fresh, table) == columns(migrated, table)


def test_the_migrated_registry_still_serves_the_b09_path(tmp_path: Path) -> None:
    path = previous_version_database(tmp_path / "registry.sqlite3")
    registry = SqliteGameRegistry(path)
    names = {entry.canonical_name for entry in registry.list_games()}
    assert names == {"FIFA 17", "Grand Theft Auto V", "Zyxqv Odyssey IX"}
    # B09 learns a new game after the migration: it is marked as learned from IGDB.
    learned = metadata(external_id="777", name="Qwerty Saga", aliases=())
    listing = CandidateListing("b09", "Qwerty Saga PS5", "Nuevo", Decimal("20"), "EUR", "")
    entry = registry.record_resolution(
        listing, "qwerty saga", Platform.PS5, "confirmed", (learned,), learned
    )
    assert entry is not None and entry.release_identity is not None
    with closing(sqlite3.connect(path)) as connection:
        source, learned_at = connection.execute(
            "SELECT source, learned_at FROM games WHERE game_id=?",
            (entry.release_identity.game_id,),
        ).fetchone()
    assert source == "igdb"
    assert datetime.fromisoformat(learned_at).tzinfo == UTC
