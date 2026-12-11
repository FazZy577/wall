"""Local game registry and non-destructive migration of the packaged seed."""

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from application.interfaces.game_metadata import GameMetadata, IMetadataResolutionStore
from domain.contact_redaction import redact_contact_data
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, Platform
from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.entities.game_record import (
    ExternalGameReference,
    GameRecord,
    IdentityStatus,
    MediaFormat,
    ReleaseIdentity,
)
from domain.interfaces.game_names import IGameNameSource, names_of_identity
from domain.interfaces.game_registry import IGameRegistry
from domain.value_objects.numerals import has_name
from infrastructure.catalogs.alias_filter import filter_aliases, screen_learned_aliases
from infrastructure.catalogs.title_learning import LotTitleOutcome, learn
from infrastructure.matching.platform_lexical_matcher import PlatformLexicalMatcher


def create_registry_schema(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("""CREATE TABLE IF NOT EXISTS games (
        game_id TEXT PRIMARY KEY, canonical_name TEXT NOT NULL,
        aliases_json TEXT NOT NULL, status TEXT NOT NULL)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS game_releases (
        release_id TEXT PRIMARY KEY, game_id TEXT NOT NULL REFERENCES games(game_id),
        platform TEXT NOT NULL, edition TEXT NOT NULL, media_format TEXT NOT NULL,
        status TEXT NOT NULL, aliases_json TEXT NOT NULL,
        UNIQUE(game_id, platform, edition, media_format))""")
    connection.execute("""CREATE TABLE IF NOT EXISTS external_game_references (
        provider TEXT NOT NULL, external_id TEXT NOT NULL,
        game_id TEXT NOT NULL REFERENCES games(game_id), PRIMARY KEY(provider, external_id))""")
    connection.execute("""CREATE TABLE IF NOT EXISTS metadata_resolutions (
        attempt_id INTEGER PRIMARY KEY, listing_id TEXT NOT NULL,
        title TEXT NOT NULL, description TEXT NOT NULL, query TEXT NOT NULL,
        platform TEXT NOT NULL, status TEXT NOT NULL, candidates_json TEXT NOT NULL,
        game_id TEXT REFERENCES games(game_id), release_id TEXT REFERENCES game_releases(release_id),
        attempted_at TEXT NOT NULL)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS discarded_aliases (
        provider TEXT NOT NULL, external_id TEXT NOT NULL, alias TEXT NOT NULL,
        reason TEXT NOT NULL, recorded_at TEXT NOT NULL,
        PRIMARY KEY(provider, external_id, alias))""")
    _add_missing_columns(connection)


# 3B-2: columns added to earlier databases without rewriting any row. Existing games
# stay "seed"; B09 and lot titles write "igdb" with the UTC time they were learned.
_ADDED_COLUMNS = (
    ("games", "source", "TEXT NOT NULL DEFAULT 'seed'"),
    ("games", "learned_at", "TEXT"),
    ("metadata_resolutions", "subject", "TEXT NOT NULL DEFAULT 'listing'"),
)


def _add_missing_columns(connection: sqlite3.Connection) -> None:
    for table, column, definition in _ADDED_COLUMNS:
        present = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
        if column not in present:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


class SqliteGameRegistry(IGameRegistry, IGameNameSource, IMetadataResolutionStore):
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(database_path)) as connection, connection:
            create_registry_schema(connection)

    def import_seed(self, entries: tuple[GameCatalogEntry, ...]) -> None:
        """Import missing IDs atomically; never overwrite local names or statuses."""
        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            create_registry_schema(connection)
            for entry in entries:
                identity = entry.release_identity
                if identity is None:
                    raise ValueError("Seed migration requires explicit stable IDs")
                connection.execute("""INSERT OR IGNORE INTO games
                    (game_id, canonical_name, aliases_json, status) VALUES (?, ?, ?, ?)""", (
                    identity.game_id, entry.canonical_name, "[]", IdentityStatus.CONFIRMED.value,
                ))
                existing = connection.execute(
                    "SELECT game_id, platform, edition, media_format FROM game_releases WHERE release_id = ?",
                    (identity.release_id,),
                ).fetchone()
                expected = (identity.game_id, identity.platform.value, identity.edition, identity.media_format.value)
                if existing is not None and existing != expected:
                    raise ValueError("Seed release ID conflicts with registered identity")
                if existing is None:
                    connection.execute("INSERT INTO game_releases VALUES (?, ?, ?, ?, ?, ?, ?)", (
                        identity.release_id, *expected, identity.status.value, json.dumps(entry.detection_aliases),
                    ))

    def get_game(self, game_id: str) -> GameRecord | None:
        with closing(sqlite3.connect(self.database_path)) as connection:
            row = connection.execute("SELECT canonical_name, aliases_json, status FROM games WHERE game_id=?", (game_id,)).fetchone()
            if row is None:
                return None
            refs = connection.execute("SELECT provider, external_id FROM external_game_references WHERE game_id=? ORDER BY provider, external_id", (game_id,)).fetchall()
            return GameRecord(game_id, row[0], tuple(json.loads(row[1])), IdentityStatus(row[2]),
                              tuple(ExternalGameReference(*ref) for ref in refs))

    def save_game(self, game: GameRecord) -> None:
        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            create_registry_schema(connection)
            existing = connection.execute("SELECT canonical_name, aliases_json FROM games WHERE game_id=?", (game.game_id,)).fetchone()
            aliases = list(game.aliases)
            if existing and existing[0] != game.canonical_name:
                aliases = list(dict.fromkeys([*json.loads(existing[1]), existing[0], *aliases]))
            connection.execute("""INSERT INTO games (game_id, canonical_name, aliases_json, status)
                VALUES (?, ?, ?, ?) ON CONFLICT(game_id) DO UPDATE SET canonical_name=excluded.canonical_name,
                aliases_json=excluded.aliases_json, status=excluded.status""",
                (game.game_id, game.canonical_name, json.dumps(aliases), game.status.value))
            connection.execute("DELETE FROM external_game_references WHERE game_id=?", (game.game_id,))
            connection.executemany("INSERT INTO external_game_references VALUES (?, ?, ?)", (
                (ref.provider, ref.external_id, game.game_id) for ref in game.external_references
            ))

    def save_release(self, release: ReleaseIdentity, aliases: tuple[str, ...] = ()) -> None:
        # Reusing an ID for a different platform/product is an error, not an update.
        GameRecord(release.game_id, "validation", aliases)
        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            create_registry_schema(connection)
            row = connection.execute("SELECT game_id, platform, edition, media_format FROM game_releases WHERE release_id=?", (release.release_id,)).fetchone()
            expected = (release.game_id, release.platform.value, release.edition, release.media_format.value)
            if row is not None and row != expected:
                raise ValueError("Cannot change the product associated with a release ID")
            connection.execute("""INSERT INTO game_releases VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(release_id) DO UPDATE SET status=excluded.status, aliases_json=excluded.aliases_json""",
                (release.release_id, *expected, release.status.value, json.dumps(aliases)))

    _CONFIRMED_ENTRIES = """SELECT g.canonical_name, r.platform, r.aliases_json,
                g.aliases_json, g.game_id, r.release_id, r.edition, r.media_format
                FROM game_releases r JOIN games g ON g.game_id=r.game_id
                WHERE g.status='confirmed' AND r.status='confirmed'"""

    def list_games(self) -> tuple[GameCatalogEntry, ...]:
        with closing(sqlite3.connect(self.database_path)) as connection:
            rows = connection.execute(
                f"{self._CONFIRMED_ENTRIES} ORDER BY g.game_id, r.release_id"
            ).fetchall()
        return tuple(self._entry(row) for row in rows)

    def names_for(self, game: DetectedGame) -> tuple[str, ...]:
        """Current names of exactly this release, including aliases learned later."""
        if game.release_identity is None:
            return ()  # every registered entry has a stable release identity
        with closing(sqlite3.connect(self.database_path)) as connection:
            rows = connection.execute(
                f"{self._CONFIRMED_ENTRIES} AND r.release_id=?",
                (game.release_identity.release_id,),
            ).fetchall()
        return names_of_identity((self._entry(row) for row in rows), game)

    @staticmethod
    def _entry(row: tuple[Any, ...]) -> GameCatalogEntry:
        return GameCatalogEntry(
            canonical_name=row[0], platform=Platform(row[1]),
            detection_aliases=tuple(dict.fromkeys([*json.loads(row[2]), *json.loads(row[3])])),
            release_identity=ReleaseIdentity(row[4], row[5], Platform(row[1]), row[6], MediaFormat(row[7])),
        )

    def record_resolution(
        self, listing: CandidateListing, query: str, platform: Platform,
        status: str, candidates: tuple[GameMetadata, ...],
        selected: GameMetadata | None = None,
    ) -> GameCatalogEntry | None:
        """Store provider evidence and identity together, never overwrite a local identity."""
        if (selected is not None) != (status == "confirmed"):
            raise ValueError("Confirmed resolutions require selected metadata")
        if selected is not None and (selected not in candidates or platform not in selected.platforms):
            raise ValueError("Selected metadata must support this platform")
        entry = None
        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE")
            if selected is not None:
                ref = connection.execute(
                    "SELECT game_id FROM external_game_references WHERE provider=? AND external_id=?",
                    (selected.provider, selected.external_id),
                ).fetchone()
                if ref is None:
                    # Name equality alone cannot merge two provider identities or a local seed.
                    collisions = connection.execute(
                        """SELECT g.canonical_name, g.aliases_json, r.aliases_json
                           FROM games g LEFT JOIN game_releases r ON r.game_id=g.game_id
                           WHERE g.status='confirmed'"""
                    ).fetchall()
                    normalize = PlatformLexicalMatcher.normalize_text
                    existing_names = {
                        normalize(name) for row in collisions
                        for name in (row[0], *json.loads(row[1]), *json.loads(row[2] or "[]"))
                    }
                    # 3B-7: the same alias screens as lot-title learning; 3B-8: collisions
                    # are checked on the screened aliases (a discarded one blocks nothing).
                    kept, discarded = self._screened_aliases(selected, candidates, selected.name,
                                                             existing_names)
                    proposed_names = {normalize(name) for name in (selected.name, *kept)}
                    if any(has_name(existing_names, name) for name in proposed_names):
                        status = "ambiguous"
                    else:
                        game_id = str(uuid4())
                        self._record_discards(connection, selected, discarded)
                        connection.execute("""INSERT INTO games (game_id, canonical_name, aliases_json,
                            status, source, learned_at) VALUES (?, ?, ?, 'confirmed', 'igdb', ?)""",
                                           (game_id, selected.name, json.dumps(kept),
                                            datetime.now(UTC).isoformat()))
                        connection.execute("INSERT INTO external_game_references VALUES (?, ?, ?)",
                                           (selected.provider, selected.external_id, game_id))
                        ref = (game_id,)
                else:
                    # Refresh only the same external identity; never learn seller text.
                    other_names = connection.execute("""SELECT g.canonical_name,g.aliases_json,r.aliases_json
                        FROM games g LEFT JOIN game_releases r ON r.game_id=g.game_id
                        WHERE g.status='confirmed' AND g.game_id<>?""", (ref[0],)).fetchall()
                    normalize = PlatformLexicalMatcher.normalize_text
                    occupied_names = {
                        normalize(name) for row in other_names
                        for name in (row[0], *json.loads(row[1]), *json.loads(row[2] or "[]"))
                    }
                    previous = connection.execute("SELECT canonical_name,aliases_json FROM games WHERE game_id=?",
                                                  (ref[0],)).fetchone()
                    kept, discarded = self._screened_aliases(selected, candidates, previous[0],
                                                             occupied_names)
                    incoming_names = {normalize(name) for name in (selected.name, *kept)}
                    if any(has_name(occupied_names, name) for name in incoming_names):
                        status = "ambiguous"
                        ref = None
                    else:
                        self._record_discards(connection, selected, discarded)
                        aliases = tuple(dict.fromkeys((*json.loads(previous[1]), *kept)))
                        connection.execute("UPDATE games SET aliases_json=? WHERE game_id=?",
                                           (json.dumps(aliases), ref[0]))
                if ref is not None:
                    game_id = ref[0]
                    game = connection.execute(
                        "SELECT canonical_name, aliases_json, status FROM games WHERE game_id=?", (game_id,)
                    ).fetchone()
                    if game[2] != "confirmed":
                        raise ValueError("External reference belongs to an unconfirmed local identity")
                    release = connection.execute(
                        """SELECT release_id, status FROM game_releases WHERE game_id=? AND platform=?
                           AND edition='standard' AND media_format='physical'""", (game_id, platform.value)
                    ).fetchone()
                    if release is None:
                        release = (str(uuid4()), "confirmed")
                        connection.execute("INSERT INTO game_releases VALUES (?, ?, ?, 'standard', 'physical', 'confirmed', '[]')",
                                           (release[0], game_id, platform.value))
                    if release[1] != "confirmed":
                        raise ValueError("Cannot silently confirm an existing provisional release")
                    entry = GameCatalogEntry(game[0], platform, tuple(json.loads(game[1])),
                                             ReleaseIdentity(game_id, release[0], platform))
            connection.execute("""INSERT INTO metadata_resolutions
                (listing_id,title,description,query,platform,status,candidates_json,game_id,release_id,attempted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
                    # ROB-2: seller text is stored without contact data.
                    listing.listing_id, redact_contact_data(listing.title),
                    redact_contact_data(listing.description), query, platform.value, status,
                    json.dumps([asdict(candidate) for candidate in candidates], ensure_ascii=False),
                    entry.release_identity.game_id if entry and entry.release_identity else None,
                    entry.release_identity.release_id if entry and entry.release_identity else None,
                    datetime.now(UTC).isoformat(),
                ))
        return entry

    @staticmethod
    def _screened_aliases(
        selected: GameMetadata,
        candidates: tuple[GameMetadata, ...],
        canonical: str,
        occupied: set[str],
    ) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
        """B09 aliases through every screen of lot-title learning: (kept, discarded).

        ``occupied`` holds the normalized names of the OTHER games. The provider's own
        name is offered too: it becomes an alias when it differs from the canonical name.
        """
        screened, refused = screen_learned_aliases(
            selected, candidates, (canonical,), frozenset(occupied)
        )
        kept, discarded = filter_aliases(canonical, (selected.name, *screened), occupied)
        return kept, (*refused, *discarded)

    @staticmethod
    def _record_discards(
        connection: sqlite3.Connection,
        selected: GameMetadata,
        discarded: tuple[tuple[str, str], ...],
    ) -> None:
        now = datetime.now(UTC).isoformat()
        connection.executemany(
            "INSERT OR REPLACE INTO discarded_aliases VALUES (?, ?, ?, ?, ?)",
            ((selected.provider, selected.external_id, alias, why, now) for alias, why in discarded),
        )

    def known_releases(self, query: str, platform: Platform) -> tuple[GameCatalogEntry, ...]:
        """Confirmed releases of this platform whose game has exactly this normalized name.

        One entry per game: two different games with the name are two entries.
        3B-10: the IDENTICAL normalized name only. KNOWN confirms an identity without
        IGDB, so a name that is only equivalent by the form of a numeral ("mega man 10"
        for "Mega Man X") is not KNOWN: IGDB is asked and the usual rules apply.
        """
        normalize = PlatformLexicalMatcher.normalize_text
        with closing(sqlite3.connect(self.database_path)) as connection:
            rows = connection.execute(
                f"{self._CONFIRMED_ENTRIES} AND r.platform=? ORDER BY g.game_id, r.release_id",
                (platform.value,),
            ).fetchall()
        found: dict[str, GameCatalogEntry] = {}
        for row in rows:
            entry = self._entry(row)
            names = (entry.canonical_name, *entry.detection_aliases)
            if row[4] not in found and query in {normalize(name) for name in names}:
                found[row[4]] = entry
        return tuple(found.values())

    def confirmed_release(self, release_id: str) -> GameCatalogEntry | None:
        """The entry of one confirmed release of a confirmed game, or None."""
        with closing(sqlite3.connect(self.database_path)) as connection:
            row = connection.execute(
                f"{self._CONFIRMED_ENTRIES} AND r.release_id=?", (release_id,)
            ).fetchone()
        return None if row is None else self._entry(row)

    def learn_lot_title(
        self,
        listing_id: str,
        query: str,
        platform: Platform,
        status: str,
        candidates: tuple[GameMetadata, ...],
        selected: GameMetadata | None = None,
    ) -> LotTitleOutcome:
        """Learn (or link) the selected identity and record the evidence, atomically.

        The evidence of a lot title keeps the listing id, the normalized title and the
        platform; never the seller's title or description (3B-2 rule 11). An outcome
        that is not learned or known leaves the games untouched.
        """
        if (selected is None) == (status == "confirmed"):
            raise ValueError("A selected identity goes with the 'confirmed' status only")
        # 3B-5: a same-name port joins its parent, so the selected identity is a
        # candidate's identity (by id) carrying the platforms of both rows.
        if selected is not None and (
            selected.external_id not in {candidate.external_id for candidate in candidates}
            or platform not in selected.platforms
        ):
            raise ValueError("Selected metadata must be a candidate of this platform")
        now = datetime.now(UTC).isoformat()
        outcome = LotTitleOutcome(status, status)
        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE")
            if selected is not None:
                connection.execute("SAVEPOINT learn_lot_title")
                outcome = learn(connection, platform, selected, now, candidates)
                if outcome.entry is None:
                    connection.execute("ROLLBACK TO learn_lot_title")
                connection.execute("RELEASE learn_lot_title")
            identity = outcome.entry.release_identity if outcome.entry else None
            connection.execute(
                """INSERT INTO metadata_resolutions
                (listing_id,title,description,query,platform,status,candidates_json,game_id,
                 release_id,attempted_at,subject)
                VALUES (?, '', '', ?, ?, ?, ?, ?, ?, ?, 'lot_title')""",
                (
                    listing_id,
                    query,
                    platform.value,
                    outcome.status,
                    json.dumps([asdict(candidate) for candidate in candidates], ensure_ascii=False),
                    identity.game_id if identity else None,
                    identity.release_id if identity else None,
                    now,
                ),
            )
        return outcome
