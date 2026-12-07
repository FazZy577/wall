"""3B-2 PROPERTY: whatever the provider answers, two identities are never merged by name.

hypothesis is not installed, so the answers come from a seeded pseudo-random generator
(deterministic: the same seeds always produce the same cases). Names come from a tiny
vocabulary, so the same name, a namesake on another platform, an alias of another
game, a DLC or an edition with the same name appear all the time. After every
resolution the games table must keep these invariants:

1. one IGDB reference per game and per IGDB id (a seed game is linked at most once);
2. games only grow by LEARNED "new_game" results (a link or a release adds no game);
3. every LEARNED result is the ONE exact main game of that platform (precision 100 %);
4. the names of a game touched by the resolver never belong to another game.
"""

import random
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from application.interfaces.game_metadata import GameMetadata, MetadataTruncated
from application.interfaces.title_resolver import TitleResolutionBudget, TitleResolutionStatus
from domain.entities.detected_game import Platform
from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.entities.game_record import ReleaseIdentity
from domain.entities.title_candidates import TitleCandidate
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from infrastructure.matching.platform_lexical_matcher import PlatformLexicalMatcher
from infrastructure.metadata.scheduled_provider import ScheduledMetadataProvider
from infrastructure.metadata.title_resolver import MetadataTitleResolver
from tests.integration.test_lot_title_resolver import Clock, FakeProvider

pytestmark = pytest.mark.integration

NAMES = ("Star Road", "Star Road 2", "Moon Fall", "Doom", "Kart Party", "Kart")
PLATFORMS = (Platform.PS4, Platform.PS5, Platform.SWITCH, Platform.SWITCH_2)
TYPES = ("main game", "main game", "remake", "port", "dlc", "bundle")
LEARNABLE = {"main game", "remake", "remaster", "port"}
normalize = PlatformLexicalMatcher.normalize_text


def random_answer(rng: random.Random, next_id: list[int]) -> tuple[GameMetadata, ...]:
    games = []
    for _ in range(rng.randint(0, 4)):
        next_id[0] += 1
        aliases = tuple(rng.sample(NAMES + ("SR", "2", "PS4", "Deluxe"), rng.randint(0, 2)))
        games.append(
            GameMetadata(
                "igdb",
                str(rng.choice((next_id[0], rng.randint(1, 6)))),  # repeated ids happen
                rng.choice(NAMES),
                tuple(rng.sample(PLATFORMS, rng.randint(1, 3))),
                aliases,
                rng.choice(TYPES),
                rng.random() < 0.15,
            )
        )
    return tuple(games)


def seed_registry(registry: SqliteGameRegistry, rng: random.Random) -> None:
    entries = []
    for index in range(rng.randint(0, 4)):
        name = rng.choice(NAMES)
        for platform in rng.sample(PLATFORMS, rng.randint(1, 2)):
            entries.append(
                GameCatalogEntry(
                    name,
                    platform,
                    (),
                    ReleaseIdentity(f"seed-{index}", f"seed-{index}-{platform.name}", platform),
                )
            )
    registry.import_seed(tuple(entries))


def expected_unique_match(
    query: str, platform: Platform, answer: tuple[GameMetadata, ...]
) -> GameMetadata | None:
    matches = [
        game
        for game in answer
        if platform in game.platforms
        and query in {normalize(name) for name in (game.name, *game.aliases)}
    ]
    if len(matches) != 1 or matches[0].content_type not in LEARNABLE or matches[0].edition:
        return None
    return matches[0]


def names_by_game(path: Path) -> dict[str, set[str]]:
    import json

    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute(
            """SELECT g.game_id, g.canonical_name, g.aliases_json, r.aliases_json
               FROM games g LEFT JOIN game_releases r ON r.game_id = g.game_id
               WHERE g.status = 'confirmed'"""
        ).fetchall()
    names: dict[str, set[str]] = {}
    for game_id, canonical, game_aliases, release_aliases in rows:
        names.setdefault(game_id, set()).update(
            normalize(name)
            for name in (canonical, *json.loads(game_aliases), *json.loads(release_aliases or "[]"))
        )
    return names


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.asyncio
async def test_two_identities_are_never_merged_by_name(tmp_path: Path, seed: int) -> None:
    rng = random.Random(seed)
    clock = Clock()
    registry = SqliteGameRegistry(tmp_path / "registry.sqlite3")
    seed_registry(registry, rng)
    provider = FakeProvider()
    schedule = ScheduledMetadataProvider(
        provider, registry.database_path, clock=clock, max_queries=10_000
    )
    resolver = MetadataTitleResolver(
        schedule,
        registry,
        budget=TitleResolutionBudget(per_run=10_000, per_listing=10_000),
        clock=clock,
    )
    path = registry.database_path
    seed_names = names_by_game(path)
    touched: set[str] = set()
    next_id = [100]
    for step in range(40):
        query = normalize(rng.choice(NAMES))
        platform = rng.choice(PLATFORMS)
        answer = MetadataTruncated("big") if rng.random() < 0.05 else random_answer(rng, next_id)
        provider.answers = {query: answer}
        clock.advance(8 * 86400)  # every cache entry has expired: each step asks again
        games_before = len(names_by_game(path))
        (result,) = await resolver.resolve_titles(
            f"r1-{step:03d}", (TitleCandidate(query, platform, f"- {query}"),)
        )
        with closing(sqlite3.connect(path)) as connection:
            references = connection.execute(
                "SELECT external_id, game_id FROM external_game_references WHERE provider='igdb'"
            ).fetchall()
        games_after = names_by_game(path)
        # 1. one reference per game.
        assert len({game_id for _, game_id in references}) == len(references)
        # 2. games only grow by a new game.
        grew = len(games_after) - games_before
        assert grew == (
            result.status is TitleResolutionStatus.LEARNED and result.reason == "new_game"
        )
        # 3. precision: what is learned is the one exact main game of this platform.
        if result.status is TitleResolutionStatus.LEARNED:
            assert isinstance(answer, tuple)
            expected = expected_unique_match(query, platform, answer)
            assert expected is not None
            assert result.entry is not None and result.entry.release_identity is not None
            game_id = result.entry.release_identity.game_id
            assert (expected.external_id, game_id) in references
            touched.add(game_id)
        # 4. a touched game shares no name with any other game.
        for game_id in touched:
            for other, names in games_after.items():
                if other != game_id:
                    assert not games_after[game_id] & names, (seed, step, game_id, other)
    # The seed games themselves were never renamed or merged.
    for game_id, names in seed_names.items():
        assert names <= names_by_game(path)[game_id]
