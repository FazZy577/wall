"""Learning one lot title in the registry, inside the caller's transaction (3B-2).

Rule 5: an IGDB identity is a NEW game only when no confirmed game already has its
name. A clash is a link only with exactly one seed game of that exact canonical
name, without an IGDB reference, whose platforms are all platforms of the IGDB
game; any other clash is ambiguous. Two identities are never merged by name.
Rule 6: aliases go through filter_aliases; each discard is recorded with its reason.
3B-5: before that, screen_provider_aliases keeps only aliases of an allowed kind that
are neither file names nor names of another game of the same answer; 3B-7 adds the
new_words text rule (screen_learned_aliases). 3B-9: "the same name" lets numerals
change form ("Black Ops III" = "Black Ops 3"), never value.
"""

import json
import sqlite3
from dataclasses import dataclass
from uuid import uuid4

from application.interfaces.game_metadata import GameMetadata
from domain.entities.detected_game import Platform
from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.entities.game_record import ReleaseIdentity
from domain.value_objects.numerals import has_name, same_name
from infrastructure.catalogs.alias_filter import (
    filter_aliases,
    screen_learned_aliases,
)
from infrastructure.matching.platform_lexical_matcher import PlatformLexicalMatcher

normalize = PlatformLexicalMatcher.normalize_text


@dataclass(frozen=True)
class LotTitleOutcome:
    """What the registry did with one lot title: learned, known or ambiguous, and why."""

    status: str
    reason: str
    entry: GameCatalogEntry | None = None


def names_by_game(connection: sqlite3.Connection) -> dict[str, set[str]]:
    """Normalized canonical, game and release names of every confirmed game."""
    names: dict[str, set[str]] = {}
    for game_id, canonical, game_aliases, release_aliases in connection.execute(
        """SELECT g.game_id, g.canonical_name, g.aliases_json, r.aliases_json
           FROM games g LEFT JOIN game_releases r ON r.game_id = g.game_id
           WHERE g.status = 'confirmed'"""
    ):
        names.setdefault(game_id, set()).update(
            normalize(name)
            for name in (canonical, *json.loads(game_aliases), *json.loads(release_aliases or "[]"))
        )
    return names


def learn(
    connection: sqlite3.Connection,
    platform: Platform,
    selected: GameMetadata,
    now: str,
    candidates: tuple[GameMetadata, ...] = (),
) -> LotTitleOutcome:
    """``candidates`` is the whole provider answer: other games' names are not aliases."""
    names = names_by_game(connection)
    name = normalize(selected.name)
    reference = connection.execute(
        "SELECT game_id FROM external_game_references WHERE provider=? AND external_id=?",
        (selected.provider, selected.external_id),
    ).fetchone()
    if reference is not None:
        game_id = reference[0]
        if game_id not in names:  # like B09: never confirm an unconfirmed local identity
            return LotTitleOutcome("ambiguous", "unconfirmed_game")
        if any(has_name(other, name) for key, other in names.items() if key != game_id):
            return LotTitleOutcome("ambiguous", "name_taken")
        return _attach(
            connection, game_id, platform, selected, names, now, "new_release", candidates
        )
    # 3B-9: names that differ only in the form of a numeral are the same name.
    owners = {game_id for game_id, game_names in names.items() if has_name(game_names, name)}
    if not owners:
        game_id = str(uuid4())
        connection.execute(
            """INSERT INTO games (game_id, canonical_name, aliases_json, status, source, learned_at)
               VALUES (?, ?, '[]', 'confirmed', 'igdb', ?)""",
            (game_id, selected.name, now),
        )
        _reference(connection, selected, game_id)
        return _attach(connection, game_id, platform, selected, names, now, "new_game", candidates)
    owner = min(owners)
    if len(owners) == 1 and _linkable(connection, owner, selected):
        _reference(connection, selected, owner)
        return _attach(connection, owner, platform, selected, names, now, "seed_link", candidates)
    return LotTitleOutcome("ambiguous", "name_taken")


def _linkable(connection: sqlite3.Connection, game_id: str, selected: GameMetadata) -> bool:
    """The one local game may take this IGDB identity: same canonical name, no IGDB
    reference yet and all its platforms among the IGDB platforms."""
    (canonical,) = connection.execute(
        "SELECT canonical_name FROM games WHERE game_id=?", (game_id,)
    ).fetchone()
    if not same_name(normalize(canonical), normalize(selected.name)):
        return False
    if connection.execute(
        "SELECT 1 FROM external_game_references WHERE game_id=? AND provider=?",
        (game_id, selected.provider),
    ).fetchone():
        return False
    platforms = {
        Platform(row[0])
        for row in connection.execute(
            "SELECT platform FROM game_releases WHERE game_id=?", (game_id,)
        )
    }
    return bool(platforms) and platforms <= set(selected.platforms)


def _reference(connection: sqlite3.Connection, selected: GameMetadata, game_id: str) -> None:
    connection.execute(
        "INSERT INTO external_game_references VALUES (?, ?, ?)",
        (selected.provider, selected.external_id, game_id),
    )


def _attach(
    connection: sqlite3.Connection,
    game_id: str,
    platform: Platform,
    selected: GameMetadata,
    names: dict[str, set[str]],
    now: str,
    reason: str,
    candidates: tuple[GameMetadata, ...],
) -> LotTitleOutcome:
    """Add the filtered aliases and the release of this platform to the game."""
    canonical, aliases_json = connection.execute(
        "SELECT canonical_name, aliases_json FROM games WHERE game_id=?", (game_id,)
    ).fetchone()
    occupied = set().union(*(other for key, other in names.items() if key != game_id))
    screened, refused = screen_learned_aliases(
        selected, candidates, (canonical,), frozenset(occupied)
    )
    kept, discarded = filter_aliases(canonical, (selected.name, *screened), occupied)
    discarded = (*refused, *discarded)
    connection.executemany(
        "INSERT OR REPLACE INTO discarded_aliases VALUES (?, ?, ?, ?, ?)",
        ((selected.provider, selected.external_id, alias, why, now) for alias, why in discarded),
    )
    aliases = tuple(dict.fromkeys((*json.loads(aliases_json), *kept)))
    connection.execute(
        "UPDATE games SET aliases_json=? WHERE game_id=?", (json.dumps(aliases), game_id)
    )
    release = connection.execute(
        """SELECT release_id, status FROM game_releases WHERE game_id=? AND platform=?
           AND edition='standard' AND media_format='physical'""",
        (game_id, platform.value),
    ).fetchone()
    status = "known"
    if release is None:
        release = (str(uuid4()), "confirmed")
        connection.execute(
            """INSERT INTO game_releases VALUES (?, ?, ?, 'standard', 'physical', 'confirmed', '[]')""",
            (release[0], game_id, platform.value),
        )
        status = "learned"
    if release[1] != "confirmed":
        return LotTitleOutcome("ambiguous", "provisional_release")
    entry = GameCatalogEntry(
        canonical, platform, aliases, ReleaseIdentity(game_id, release[0], platform)
    )
    return LotTitleOutcome(status, reason if status == "learned" else "known_release", entry)
