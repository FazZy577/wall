"""3B-2: the lot title resolver learns games only on exact, unique, platform-checked evidence.

Offline: a FAKE provider returns synthetic IGDB-like answers. The registry is a real
SqliteGameRegistry behind a real ScheduledMetadataProvider (cache, lease, budget).
The single-game B09 path is not touched here; its tests stay as they were.
"""

import json
import re
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from application.interfaces.game_metadata import (
    GameMetadata,
    IGameMetadataProvider,
    MetadataTruncated,
    MetadataUnavailable,
)
from application.interfaces.title_resolver import (
    TitleResolution,
    TitleResolutionBudget,
    TitleResolutionStatus,
)
from domain.entities.detected_game import DetectedGame, DetectionMethod, Platform
from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.entities.game_record import ReleaseIdentity
from domain.entities.title_candidates import TitleCandidate
from infrastructure.catalogs import title_learning
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from infrastructure.metadata.igdb import IgdbMetadataProvider
from infrastructure.metadata.scheduled_provider import ScheduledMetadataProvider
from infrastructure.metadata.title_resolver import MetadataTitleResolver

pytestmark = pytest.mark.integration

S = TitleResolutionStatus
DAY = 86400
_ID_WITH_600 = uuid.UUID("69600d2f-2e8e-469a-a5e7-4ece7c64e3d9")
RELEASED = 1_500_000_000  # 2017-07-14: before the test clock


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeProvider(IGameMetadataProvider):
    """Synthetic answers by exact query; counts every real request."""

    def __init__(self, answers: dict[str, object] | None = None) -> None:
        self.answers = dict(answers or {})
        self.calls: list[str] = []

    async def search(self, name: str) -> tuple[GameMetadata, ...]:
        self.calls.append(name)
        answer = self.answers.get(name, ())
        if isinstance(answer, Exception):
            raise answer
        return answer  # type: ignore[return-value]


def game(
    external_id: str,
    name: str,
    platforms: tuple[Platform, ...],
    aliases: tuple[str, ...] = (),
    content_type: str = "main game",
    edition: bool = False,
) -> GameMetadata:
    # 3B-5: a released game (fix 2) whose aliases have an allowed kind (fix 5), so the
    # 3B-2 rules keep being tested on their own; the 3B-5 rules have their own tests.
    # 3B-7: the kind is a translated title, exempt from new_words, for the same reason
    # (test_alias_rule_3b7.py tests new_words).
    return GameMetadata(
        "igdb",
        external_id,
        name,
        platforms,
        aliases,
        content_type,
        edition,
        alias_kinds=("spanish title",) * len(aliases),
        first_release_date=RELEASED,
    )


class Setup:
    def __init__(
        self,
        tmp_path: Path,
        answers: dict[str, object] | None = None,
        budget: TitleResolutionBudget | None = None,
        **schedule: int,
    ) -> None:
        self.clock = Clock()
        self.registry = SqliteGameRegistry(tmp_path / "registry.sqlite3")
        self.provider = FakeProvider(answers)
        self.schedule = ScheduledMetadataProvider(
            self.provider, self.registry.database_path, clock=self.clock, **schedule
        )
        self.resolver = MetadataTitleResolver(
            self.schedule,
            self.registry,
            budget=budget or TitleResolutionBudget(),
            clock=self.clock,
        )

    def seed(self, game_id: str, name: str, *platforms: Platform) -> None:
        self.registry.import_seed(
            tuple(
                GameCatalogEntry(
                    name,
                    platform,
                    (),
                    ReleaseIdentity(game_id, f"{game_id}-{platform.name}", platform),
                )
                for platform in platforms
            )
        )

    async def resolve(
        self, *titles: str, platform: Platform | None = Platform.PS4, listing_id: str = "r1-001"
    ) -> tuple[TitleResolution, ...]:
        candidates = tuple(TitleCandidate(title, platform, f"- {title}") for title in titles)
        return await self.resolver.resolve_titles(listing_id, candidates)

    def rows(self, sql: str, *args: object) -> list[tuple[object, ...]]:
        with closing(sqlite3.connect(self.registry.database_path)) as connection:
            return connection.execute(sql, args).fetchall()


def statuses(results: tuple[TitleResolution, ...]) -> list[TitleResolutionStatus]:
    return [result.status for result in results]


# --- rules 1 and 2: exact name and platform ------------------------------------------


@pytest.mark.asyncio
async def test_learns_a_game_by_its_exact_name(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"horizon zero dawn": (game("1", "Horizon Zero Dawn", (Platform.PS4,)),)})
    (result,) = await s.resolve("horizon zero dawn")
    assert result.status is S.LEARNED
    assert result.entry is not None and result.entry.canonical_name == "Horizon Zero Dawn"
    assert s.rows("SELECT external_id FROM external_game_references") == [("1",)]


@pytest.mark.asyncio
async def test_learns_a_game_by_an_alternative_name(tmp_path: Path) -> None:
    answer = (game("2", "Dias de Gloria", (Platform.PS4,), ("Days Gone",)),)
    s = Setup(tmp_path, {"days gone": answer})
    (result,) = await s.resolve("days gone")
    assert result.status is S.LEARNED
    assert result.entry is not None and result.entry.canonical_name == "Dias de Gloria"


@pytest.mark.parametrize(
    ("query", "answer"),
    [
        ("elden ring", game("3", "Elden Ring Nightreign", (Platform.PS4,))),
        ("pikmin", game("4", "Pikmin 4", (Platform.SWITCH,))),
        ("pikmin", game("4", "Pikmin 4", (Platform.SWITCH,), ("Pikmin Four",))),
    ],
)
@pytest.mark.asyncio
async def test_never_learns_a_prefix_or_a_similar_name(
    tmp_path: Path, query: str, answer: GameMetadata
) -> None:
    s = Setup(tmp_path, {query: (answer,)})
    (result,) = await s.resolve(query, platform=answer.platforms[0])
    assert result.status is S.NOT_FOUND
    assert s.rows("SELECT * FROM external_game_references") == []


@pytest.mark.asyncio
async def test_elden_ring_is_not_elden_ring_nightreign(tmp_path: Path) -> None:
    answer = (
        game("5", "Elden Ring Nightreign", (Platform.PS4,)),
        game("6", "Elden Ring", (Platform.PS4,)),
    )
    s = Setup(tmp_path, {"elden ring": answer})
    (result,) = await s.resolve("elden ring")
    assert result.status is S.LEARNED
    assert s.rows("SELECT external_id FROM external_game_references") == [("6",)]


@pytest.mark.parametrize(
    ("platform", "igdb_platforms"),
    [
        (Platform.SWITCH_2, (Platform.SWITCH,)),
        (Platform.SWITCH, (Platform.SWITCH_2,)),
        (Platform.PS5, (Platform.PS4,)),
    ],
)
@pytest.mark.asyncio
async def test_the_candidate_platform_must_be_one_of_the_game(
    tmp_path: Path, platform: Platform, igdb_platforms: tuple[Platform, ...]
) -> None:
    s = Setup(tmp_path, {"zelda echoes": (game("7", "Zelda Echoes", igdb_platforms),)})
    (result,) = await s.resolve("zelda echoes", platform=platform)
    assert result.status is S.NOT_FOUND
    assert s.rows("SELECT * FROM games") == []


@pytest.mark.asyncio
async def test_a_candidate_without_platform_is_not_looked_up(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"kirby": (game("8", "Kirby", (Platform.SWITCH,)),)})
    (result,) = await s.resolve("kirby", platform=None)
    assert (result.status, result.reason) == (S.AMBIGUOUS, "no_platform")
    assert s.provider.calls == []


@pytest.mark.asyncio
async def test_a_one_letter_title_is_not_looked_up(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"x": (game("8", "X", (Platform.PS4,)),)})
    (result,) = await s.resolve("X")
    assert (result.status, result.reason) == (S.AMBIGUOUS, "too_short")
    assert s.provider.calls == []


# --- rule 3: exactly one candidate ---------------------------------------------------


@pytest.mark.parametrize(
    ("query", "answer"),
    [
        (
            "resident evil 4",
            (
                game("9", "Resident Evil 4", (Platform.PS4, Platform.PS2), content_type="port"),
                game("10", "Resident Evil 4", (Platform.PS4, Platform.PS5), content_type="remake"),
            ),
        ),
        (
            "doom",
            (
                game("11", "Doom", (Platform.PS4, Platform.SWITCH)),
                game("12", "Doom", (Platform.PS4,)),
            ),
        ),
    ],
)
@pytest.mark.asyncio
async def test_same_name_with_several_versions_on_the_platform_is_ambiguous(
    tmp_path: Path, query: str, answer: tuple[GameMetadata, ...]
) -> None:
    s = Setup(tmp_path, {query: answer})
    (result,) = await s.resolve(query)
    assert result.status is S.AMBIGUOUS
    assert s.rows("SELECT * FROM games") == []


@pytest.mark.asyncio
async def test_a_namesake_on_another_platform_does_not_make_it_ambiguous(tmp_path: Path) -> None:
    answer = (game("13", "Doom", (Platform.SWITCH,)), game("14", "Doom", (Platform.PS4,)))
    s = Setup(tmp_path, {"doom": answer})
    (result,) = await s.resolve("doom")
    assert result.status is S.LEARNED
    assert s.rows("SELECT external_id FROM external_game_references") == [("14",)]


# --- rule 4: only main games, remakes, remasters and ports -----------------------------


@pytest.mark.parametrize(
    "answer",
    [
        game("15", "Horizon Frozen Wilds", (Platform.PS4,), content_type="dlc"),
        game("16", "Horizon Frozen Wilds", (Platform.PS4,), content_type="bundle"),
        game("17", "Horizon Frozen Wilds", (Platform.PS4,), edition=True),
    ],
)
@pytest.mark.asyncio
async def test_dlc_bundle_and_edition_are_never_learned(
    tmp_path: Path, answer: GameMetadata
) -> None:
    s = Setup(tmp_path, {"horizon frozen wilds": (answer,)})
    (result,) = await s.resolve("horizon frozen wilds")
    assert result.status is S.NOT_FOUND
    assert result.reason == "unsupported_content"
    assert s.rows("SELECT * FROM games") == []


@pytest.mark.parametrize("content_type", ["main game", "remake", "remaster", "port"])
@pytest.mark.asyncio
async def test_main_games_remakes_remasters_and_ports_are_learned(
    tmp_path: Path, content_type: str
) -> None:
    s = Setup(
        tmp_path,
        {"shadow quest": (game("18", "Shadow Quest", (Platform.PS4,), content_type=content_type),)},
    )
    (result,) = await s.resolve("shadow quest")
    assert result.status is S.LEARNED


# --- rule 5: link with the seed ------------------------------------------------------------

FIFA = (
    game(
        "19",
        "FIFA 17",
        (Platform.PS3, Platform.PS4, Platform.XBOX_360, Platform.XBOX_ONE),
        ("FIFA 2017",),
    ),
)


@pytest.mark.asyncio
async def test_fifa_17_on_ps4_links_the_seed_game_without_duplicating_it(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"fifa 17": FIFA})
    s.seed("seed-fifa17", "FIFA 17", Platform.PS3, Platform.XBOX_360, Platform.XBOX_ONE)
    (result,) = await s.resolve("fifa 17")
    assert result.status is S.LEARNED and result.reason == "seed_link"
    assert s.rows("SELECT game_id, source FROM games") == [("seed-fifa17", "seed")]
    assert s.rows("SELECT game_id FROM external_game_references") == [("seed-fifa17",)]
    platforms = s.rows("SELECT platform FROM game_releases WHERE game_id='seed-fifa17' ORDER BY 1")
    assert platforms == [("PS3",), ("PS4",), ("Xbox 360",), ("Xbox One",)]
    assert result.entry is not None and result.entry.release_identity is not None
    assert result.entry.release_identity.game_id == "seed-fifa17"


@pytest.mark.asyncio
async def test_two_seed_games_with_that_name_are_ambiguous(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"fifa 17": FIFA})
    s.seed("seed-a", "FIFA 17", Platform.PS3)
    s.seed("seed-b", "FIFA 17", Platform.XBOX_360)
    (result,) = await s.resolve("fifa 17")
    assert result.status is S.AMBIGUOUS
    assert s.rows("SELECT * FROM external_game_references") == []


@pytest.mark.asyncio
async def test_a_seed_game_with_an_igdb_reference_is_ambiguous(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"fifa 17": FIFA})
    s.seed("seed-fifa17", "FIFA 17", Platform.PS3)
    with closing(sqlite3.connect(s.registry.database_path)) as connection, connection:
        connection.execute(
            "INSERT INTO external_game_references VALUES ('igdb', '999', 'seed-fifa17')"
        )
    (result,) = await s.resolve("fifa 17")
    assert result.status is S.AMBIGUOUS
    assert s.rows("SELECT external_id FROM external_game_references") == [("999",)]


@pytest.mark.asyncio
async def test_an_igdb_reference_of_a_provisional_game_is_ambiguous(tmp_path: Path) -> None:
    # Like B09, an unconfirmed local identity is never confirmed through a lot title.
    s = Setup(tmp_path, {"moon fall": (game("41", "Moon Fall", (Platform.PS4,)),)})
    with closing(sqlite3.connect(s.registry.database_path)) as connection, connection:
        connection.execute(
            "INSERT INTO games (game_id, canonical_name, aliases_json, status) "
            "VALUES ('prov-1', 'moon fall ps4', '[]', 'provisional')"
        )
        connection.execute("INSERT INTO external_game_references VALUES ('igdb', '41', 'prov-1')")
    (result,) = await s.resolve("moon fall")
    assert (result.status, result.reason) == (S.AMBIGUOUS, "unconfirmed_game")
    assert s.rows("SELECT * FROM game_releases") == []


@pytest.mark.asyncio
async def test_a_seed_game_on_a_platform_outside_igdb_is_ambiguous(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"fifa 17": FIFA})
    s.seed("seed-fifa17", "FIFA 17", Platform.PS3, Platform.SWITCH)
    (result,) = await s.resolve("fifa 17")
    assert result.status is S.AMBIGUOUS
    assert s.rows("SELECT * FROM external_game_references") == []


@pytest.mark.asyncio
async def test_a_seed_alias_with_the_name_is_a_clash_not_a_link(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"fifa 17": FIFA})
    s.registry.import_seed(
        (
            GameCatalogEntry(
                # 3B-9: not "FIFA Seventeen", which is now the same name as "FIFA 17"
                # (seventeen = 17) and would rightly link; the point is a seed ALIAS.
                "EA Sports Football Seventeen",
                Platform.PS3,
                ("FIFA 17",),
                ReleaseIdentity("seed-x", "seed-x-ps3", Platform.PS3),
            ),
        )
    )
    (result,) = await s.resolve("fifa 17")
    assert result.status is S.AMBIGUOUS
    assert s.rows("SELECT * FROM external_game_references") == []


@pytest.mark.asyncio
async def test_a_known_game_on_the_platform_is_known_without_the_provider(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"fifa 17": FIFA})
    s.seed("seed-fifa17", "FIFA 17", Platform.PS4)
    (result,) = await s.resolve("fifa 17")
    assert result.status is S.KNOWN
    assert s.provider.calls == []


@pytest.mark.asyncio
async def test_a_learned_game_on_a_new_platform_gets_a_release_not_a_new_game(
    tmp_path: Path,
) -> None:
    answer = (game("20", "Sea Quest", (Platform.PS4, Platform.PS5)),)
    s = Setup(tmp_path, {"sea quest": answer})
    assert statuses(await s.resolve("sea quest")) == [S.LEARNED]
    second = await s.resolve("sea quest", platform=Platform.PS5, listing_id="r1-002")
    assert statuses(second) == [S.LEARNED] and second[0].reason == "new_release"
    assert len(s.rows("SELECT * FROM games")) == 1
    assert len(s.rows("SELECT * FROM game_releases")) == 2


# --- rule 6: alias filter ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_aliases_are_filtered_and_every_discard_is_recorded(tmp_path: Path) -> None:
    aliases = (
        "SQ",  # short
        "2017",  # numeric
        "PlayStation 4",  # platform
        "Deluxe",  # generic word
        "Other Game",  # another identity
        "Sea Quest Saga",  # kept
    )
    s = Setup(tmp_path, {"sea quest": (game("21", "Sea Quest", (Platform.PS4,), aliases),)})
    s.seed("seed-other", "Other Game", Platform.PS4)
    (result,) = await s.resolve("sea quest")
    assert result.status is S.LEARNED
    assert result.entry is not None and result.entry.detection_aliases == ("Sea Quest Saga",)
    discarded = s.rows("SELECT alias, reason FROM discarded_aliases ORDER BY alias")
    assert discarded == [
        ("2017", "numeric"),
        ("Deluxe", "generic"),
        ("Other Game", "collision"),
        ("PlayStation 4", "platform"),
        ("SQ", "short"),
    ]


@pytest.mark.asyncio
async def test_names_for_returns_the_name_and_the_filtered_aliases(tmp_path: Path) -> None:
    answer = (game("22", "Sea Quest", (Platform.PS4,), ("Sea Quest Saga", "SQ")),)
    s = Setup(tmp_path, {"sea quest": answer})
    (result,) = await s.resolve("sea quest")
    assert result.entry is not None and result.entry.release_identity is not None
    detected = DetectedGame(
        "Sea Quest",
        "sea quest",
        Platform.PS4,
        1.0,
        DetectionMethod.EXACT_MATCH,
        result.entry.release_identity,
    )
    assert s.registry.names_for(detected) == ("Sea Quest", "Sea Quest Saga")
    assert any(entry.canonical_name == "Sea Quest" for entry in s.registry.list_games())


@pytest.mark.asyncio
async def test_learned_games_carry_source_and_learned_at(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"sea quest": (game("23", "Sea Quest", (Platform.PS4,)),)})
    await s.resolve("sea quest")
    ((source, learned_at),) = s.rows("SELECT source, learned_at FROM games")
    assert source == "igdb"
    assert isinstance(learned_at, str) and learned_at.endswith("+00:00")


# --- rule 7: truncated answers -------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_truncated_answer_is_ambiguous_and_expires_instead_of_retrying(
    tmp_path: Path,
) -> None:
    s = Setup(tmp_path, {"mario": MetadataTruncated("too many rows")})
    (result,) = await s.resolve("mario", platform=Platform.SWITCH)
    assert result.status is S.AMBIGUOUS and result.reason == "truncated"
    s.clock.advance(300)
    (again,) = await s.resolve("mario", platform=Platform.SWITCH, listing_id="r1-002")
    assert again.status is S.AMBIGUOUS
    assert s.provider.calls == ["mario"]
    ((expires_at,),) = s.rows("SELECT expires_at FROM lot_title_resolutions")
    assert expires_at == pytest.approx(s.clock.now - 300 + 7 * DAY)


@pytest.mark.asyncio
async def test_igdb_reports_a_truncated_answer_as_truncated() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "id.twitch.tv":
            return httpx.Response(200, json={"access_token": "token", "expires_in": 3600})
        row = {"id": 1, "name": "Mario", "platforms": [], "game_type": {"type": "Main Game"}}
        return httpx.Response(200, json=[row] * 50)

    provider = IgdbMetadataProvider("id", "secret", httpx.MockTransport(respond))
    with pytest.raises(MetadataTruncated):
        await provider.search("Mario")


# --- rule 8: cache by normalized text and platform ------------------------------------------


@pytest.mark.asyncio
async def test_a_cache_hit_does_not_call_the_provider(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"lost title": ()})
    assert statuses(await s.resolve("lost title")) == [S.NOT_FOUND]
    assert statuses(await s.resolve("Lost  Title", listing_id="r1-002")) == [S.NOT_FOUND]
    assert s.provider.calls == ["lost title"]


@pytest.mark.asyncio
async def test_a_cached_identity_keeps_its_entry_when_the_alias_was_discarded(
    tmp_path: Path,
) -> None:
    # "Kart" is a local game on PS4: the IGDB alias "Kart" of the Switch game is a
    # collision, so it is not stored and the registry cannot find the title by name.
    # The cached answer must still carry the learned identity, not an empty LEARNED.
    s = Setup(tmp_path, {"kart": (game("31", "Kart Racer", (Platform.SWITCH,), ("Kart",)),)})
    s.seed("seed-kart", "Kart", Platform.PS4)
    (first,) = await s.resolve("kart", platform=Platform.SWITCH)
    (again,) = await s.resolve("kart", platform=Platform.SWITCH, listing_id="r1-002")
    assert first.status is S.LEARNED and first.entry is not None
    assert again.status is S.LEARNED and again.entry == first.entry
    assert s.provider.calls == ["kart"]


@pytest.mark.asyncio
async def test_a_negative_expires_after_seven_days(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"lost title": ()})
    await s.resolve("lost title")
    s.clock.advance(7 * DAY - 1)
    await s.resolve("lost title")
    assert len(s.provider.calls) == 1
    s.clock.advance(1)
    await s.resolve("lost title")
    assert len(s.provider.calls) == 2


@pytest.mark.asyncio
async def test_the_title_expiry_is_configurable(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"lost title": ()})
    s.resolver = MetadataTitleResolver(s.schedule, s.registry, clock=s.clock, title_ttl_seconds=DAY)
    await s.resolve("lost title")
    s.clock.advance(DAY)
    await s.resolve("lost title")
    assert len(s.provider.calls) == 2


@pytest.mark.asyncio
async def test_the_same_query_on_another_platform_is_another_key(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"sky race": (game("24", "Sky Race", (Platform.SWITCH,)),)})
    assert statuses(await s.resolve("sky race", platform=Platform.PS4)) == [S.NOT_FOUND]
    assert statuses(await s.resolve("sky race", platform=Platform.SWITCH)) == [S.LEARNED]
    keys = s.rows("SELECT query, platform FROM lot_title_resolutions ORDER BY platform")
    assert keys == [("sky race", "Nintendo Switch"), ("sky race", "PS4")]


# --- rule 9: budgets -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_listing_budget_defers_what_does_not_fit(tmp_path: Path) -> None:
    budget = TitleResolutionBudget(per_run=20, per_listing=2)
    s = Setup(tmp_path, budget=budget)
    results = await s.resolve("title a", "title b", "title c")
    assert statuses(results) == [S.NOT_FOUND, S.NOT_FOUND, S.DEFERRED]
    assert len(s.provider.calls) == 2
    next_listing = await s.resolve("title c", listing_id="r1-002")
    assert statuses(next_listing) == [S.NOT_FOUND]


@pytest.mark.asyncio
async def test_the_run_budget_defers_until_the_next_run(tmp_path: Path) -> None:
    s = Setup(tmp_path, budget=TitleResolutionBudget(per_run=2, per_listing=15))
    first = await s.resolve("title a", "title b")
    second = await s.resolve("title c", listing_id="r1-002")
    assert statuses(first) == [S.NOT_FOUND, S.NOT_FOUND]
    assert statuses(second) == [S.DEFERRED]
    s.resolver.begin_run()
    assert statuses(await s.resolve("title c", listing_id="r1-002")) == [S.NOT_FOUND]


@pytest.mark.asyncio
async def test_cache_hits_and_known_titles_do_not_spend_budget(tmp_path: Path) -> None:
    s = Setup(tmp_path, budget=TitleResolutionBudget(per_run=1, per_listing=1))
    s.seed("seed-fifa17", "FIFA 17", Platform.PS4)
    assert statuses(await s.resolve("title a", "fifa 17")) == [S.NOT_FOUND, S.KNOWN]
    s.resolver.begin_run()
    assert statuses(await s.resolve("title a", "title b")) == [S.NOT_FOUND, S.NOT_FOUND]


def test_budgets_must_be_positive() -> None:
    for per_run, per_listing in ((0, 15), (20, 0), (-1, 1)):
        with pytest.raises(ValueError):
            TitleResolutionBudget(per_run=per_run, per_listing=per_listing)


# --- rule 10: unavailable provider -------------------------------------------------------------


@pytest.mark.asyncio
async def test_without_credentials_every_title_is_unavailable_without_exceptions(
    tmp_path: Path,
) -> None:
    s = Setup(tmp_path)
    s.schedule.provider = IgdbMetadataProvider("", "")
    results = await s.resolve("title a", "title b")
    assert statuses(results) == [S.UNAVAILABLE, S.UNAVAILABLE]
    assert s.rows("SELECT * FROM lot_title_resolutions") == []


@pytest.mark.asyncio
async def test_a_failing_provider_is_unavailable_and_retried_next_run(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"title a": MetadataUnavailable("down")})
    assert statuses(await s.resolve("title a", "title b")) == [S.UNAVAILABLE, S.UNAVAILABLE]
    assert s.provider.calls == ["title a"]
    s.provider.answers = {}
    s.clock.advance(301)
    s.resolver.begin_run()
    assert statuses(await s.resolve("title a")) == [S.NOT_FOUND]


# --- rule 11: privacy of the evidence ------------------------------------------------------------


@pytest.mark.asyncio
async def test_lot_title_evidence_keeps_no_seller_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The ids are fixed and contain "600" on purpose: the check looks for the
    # seller's text and phone, never for a digit run a random UUID can produce.
    monkeypatch.setattr(title_learning, "uuid4", lambda: _ID_WITH_600)
    s = Setup(tmp_path, {"sea quest": (game("25", "Sea Quest", (Platform.PS4,)),)})
    candidate = TitleCandidate("sea quest", Platform.PS4, "- Sea Quest (llamar al 600 000 000)")
    await s.resolver.resolve_titles("r1-077", (candidate,))
    ((listing_id, title, description, query, platform, subject),) = s.rows(
        "SELECT listing_id, title, description, query, platform, subject FROM metadata_resolutions"
    )
    assert (listing_id, query, platform, subject) == ("r1-077", "sea quest", "PS4", "lot_title")
    assert title == "" and description == ""
    dump = json.dumps(s.rows("SELECT * FROM metadata_resolutions"))
    dump += json.dumps(s.rows("SELECT * FROM lot_title_resolutions"))
    assert str(_ID_WITH_600) in dump
    # The phone above in any spelling: with spaces, dots, dashes or none.
    assert not re.search(r"600[ .-]?000", dump)
    for seller_text in ("llamar", "Sea Quest ("):
        assert seller_text not in dump


@pytest.mark.asyncio
async def test_results_follow_the_candidates_and_duplicates_are_resolved_once(
    tmp_path: Path,
) -> None:
    s = Setup(tmp_path, {"sea quest": (game("26", "Sea Quest", (Platform.PS4,)),)})
    results = await s.resolve("sea quest", "lost title", "sea quest")
    assert [result.title for result in results] == ["sea quest", "lost title", "sea quest"]
    assert statuses(results) == [S.LEARNED, S.NOT_FOUND, S.LEARNED]
    assert s.provider.calls == ["sea quest", "lost title"]
