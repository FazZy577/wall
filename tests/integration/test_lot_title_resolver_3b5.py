"""3B-5: corrections from the first real IGDB test (3B-4), offline and SYNTHETIC.

The answers imitate patterns seen in real IGDB answers (a generic name with 22
namesakes, editions carrying the base name, ports with ``parent_game``, codename
aliases, executables) but no recorded IGDB response is versioned: every row here
is written by hand.
"""

import json
import logging
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from application.interfaces.game_metadata import (
    GameMetadata,
    MetadataAuthRejected,
    MetadataUnavailable,
)
from application.interfaces.title_resolver import TitleResolutionStatus
from domain.entities.detected_game import Platform
from infrastructure.metadata.igdb import IgdbMetadataProvider
from infrastructure.metadata.title_resolver import (
    CREDENTIALS_REJECTED_NOTICE,
    MetadataTitleResolver,
    select_title_match,
)
from presentation.cli.config import MetadataConfig
from tests.integration.test_lot_title_resolution_pipeline import (
    CLIENT_ID,
    CLIENT_SECRET,
    RAYMAN,
    Pipeline,
    reports,
)
from tests.integration.test_lot_title_resolver import RELEASED, FakeProvider, Setup

pytestmark = pytest.mark.integration

S = TitleResolutionStatus
NOW = 1_800_000_000.0  # the Clock of test_lot_title_resolver
P = Platform


def meta(
    external_id: str,
    name: str,
    platforms: tuple[Platform, ...] = (P.PS4,),
    *,
    content_type: str = "main game",
    edition: bool = False,
    parent: str = "",
    aliases: tuple[str, ...] = (),
    kinds: tuple[str, ...] | None = None,
    released: int | None = RELEASED,
    status: str = "",
) -> GameMetadata:
    return GameMetadata(
        "igdb",
        external_id,
        name,
        platforms,
        aliases,
        content_type,
        edition,
        parent_external_id=parent,
        alias_kinds=("abbreviation",) * len(aliases) if kinds is None else kinds,
        first_release_date=released,
        release_status=status,
    )


# --- fix 1: generic names ------------------------------------------------------------------

OLD_PLATFORMS = (P.PS2, P.PS3, P.PSP, P.WII, P.XBOX_360, P.NINTENDO_DS, P.GAMECUBE, P.XBOX)


def namesakes(count: int, name: str = "Monopoly") -> tuple[GameMetadata, ...]:
    """``count`` different games with exactly this name; only the first is on Switch."""
    rows = [meta("900", name, (P.SWITCH, P.PS4, P.XBOX_SERIES))]
    rows += [
        meta(str(901 + index), name, (OLD_PLATFORMS[index % len(OLD_PLATFORMS)],))
        for index in range(count - 1)
    ]
    return tuple(rows)


@pytest.mark.asyncio
async def test_a_name_with_22_namesakes_is_generic_even_when_unique_on_the_platform(
    tmp_path: Path,
) -> None:
    bundle = meta("950", "Monopoly and Monopoly Madness", (P.SWITCH,), content_type="bundle")
    s = Setup(tmp_path, {"monopoly": (bundle, *namesakes(22))})
    (result,) = await s.resolve("monopoly", platform=P.SWITCH)
    assert (result.status, result.reason) == (S.AMBIGUOUS, "generic_name")
    assert s.rows("SELECT * FROM games WHERE source='igdb'") == []


@pytest.mark.parametrize(("count", "learned"), [(1, True), (2, True), (3, False)])
def test_the_generic_threshold_is_three_namesakes_by_default(count: int, learned: bool) -> None:
    status, selected = select_title_match("monopoly", P.SWITCH, namesakes(count), now=NOW)
    assert (status == "confirmed") is learned
    assert status in {"confirmed", "generic_name"}


def test_the_generic_threshold_is_configurable() -> None:
    assert (
        select_title_match("monopoly", P.SWITCH, namesakes(3), now=NOW, generic_threshold=4)[0]
        == "confirmed"
    )
    assert (
        select_title_match("monopoly", P.SWITCH, namesakes(4), now=NOW, generic_threshold=4)[0]
        == "generic_name"
    )


def test_the_generic_threshold_is_validated(tmp_path: Path) -> None:
    s = Setup(tmp_path)
    for invalid in (1, 0, "3", 3.0):
        with pytest.raises(ValueError):
            MetadataTitleResolver(s.schedule, s.registry, generic_threshold=invalid)  # type: ignore[arg-type]


def test_editions_packs_and_dlc_with_the_same_name_are_not_namesakes() -> None:
    rows = (
        meta("1", "Monopoly", (P.SWITCH,)),
        meta("2", "Monopoly", (P.PS4,), content_type="dlc", parent="1"),
        meta("3", "Monopoly", (P.PS4,), content_type="pack / addon", parent="1"),
        meta("4", "Monopoly", (P.PS4,), edition=True, parent="1"),
        meta("5", "Monopoly", (P.PS4,), content_type="bundle"),
    )
    assert select_title_match("monopoly", P.SWITCH, rows, now=NOW)[0] == "confirmed"


def test_ports_and_remasters_of_the_same_game_count_once() -> None:
    rows = (
        meta("1", "Monopoly", (P.PS2,)),
        meta("2", "Monopoly", (P.WII,), content_type="port", parent="1"),
        meta("3", "Monopoly", (P.PS4,), content_type="remaster", parent="1"),
    )
    status, selected = select_title_match("monopoly", P.PS2, rows, now=NOW)
    assert status == "confirmed" and selected is not None and selected.external_id == "1"


def test_only_the_exact_name_counts_not_an_alias() -> None:
    rows = (
        meta("1", "Monopoly", (P.SWITCH,)),
        meta("2", "Monopoly Deluxe", (P.PS2,), aliases=("Monopoly",)),
        meta("3", "Monopoly Party", (P.PS2,), aliases=("Monopoly",)),
    )
    # Not generic, but the aliases are on another platform: one match on Switch.
    assert select_title_match("monopoly", P.SWITCH, rows, now=NOW)[0] == "confirmed"


# --- fix 2: unreleased games -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("released", "status"),
    [
        (None, ""),  # no release date at all
        (int(NOW) + 86400, ""),  # a future date
        (RELEASED, "cancelled"),
        (RELEASED, "rumored"),
        (RELEASED, "alpha"),
        (RELEASED, "beta"),
        (RELEASED, "early access"),
    ],
)
@pytest.mark.asyncio
async def test_an_unreleased_game_is_never_learned(
    tmp_path: Path, released: int | None, status: str
) -> None:
    answer = (meta("1", "Star Racer Galactic", released=released, status=status),)
    s = Setup(tmp_path, {"star racer galactic": answer})
    (result,) = await s.resolve("star racer galactic")
    assert (result.status, result.reason) == (S.NOT_FOUND, "unreleased")
    assert s.rows("SELECT * FROM games WHERE source='igdb'") == []


@pytest.mark.parametrize("status", ["", "released", "delisted", "offline"])
def test_a_released_game_is_learned(status: str) -> None:
    rows = (meta("1", "Star Racer Galactic", status=status),)
    assert select_title_match("star racer galactic", P.PS4, rows, now=NOW)[0] == "confirmed"


def test_the_release_date_is_compared_with_the_resolver_clock() -> None:
    rows = (meta("1", "Star Racer Galactic", released=int(NOW) - 1),)
    assert select_title_match("star racer galactic", P.PS4, rows, now=NOW)[0] == "confirmed"
    assert select_title_match("star racer galactic", P.PS4, rows, now=NOW - 2)[0] == "unreleased"


# --- fix 3: editions do not compete with their own game -----------------------------------------

JUST_CAUSE = (
    meta("70001", "Just Cause 4"),
    # Pattern seen in 3B-4: editions whose foreign-script aliases normalize to the
    # base name (invented text here).
    meta(
        "70002",
        "Just Cause 4: Gold Edition",
        edition=True,
        parent="70001",
        aliases=("Just Cause 4 - ゴールド版",),
    ),
    meta(
        "70003",
        "Just Cause 4: Complete Edition",
        edition=True,
        parent="70001",
        aliases=("Just Cause 4 - 完全版",),
    ),
    meta(
        "70004",
        "Just Cause 4: Reloaded",
        edition=True,
        parent="70001",
        aliases=("Just Cause 4 再装填",),
    ),
    meta(
        "70005",
        "Just Cause 4: Pack",
        content_type="pack / addon",
        parent="70001",
        aliases=("Just Cause 4",),
    ),
)


@pytest.mark.asyncio
async def test_a_main_game_with_its_own_editions_is_learned(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"just cause 4": JUST_CAUSE})
    (result,) = await s.resolve("just cause 4")
    assert (result.status, result.reason) == (S.LEARNED, "new_game")
    assert result.entry is not None and result.entry.canonical_name == "Just Cause 4"
    assert s.rows("SELECT external_id FROM external_game_references") == [("70001",)]


def test_an_edition_of_another_game_still_competes() -> None:
    rows = (
        meta("1", "Sea Quest"),
        meta("2", "Ocean Saga: Gold", edition=True, parent="99", aliases=("Sea Quest",)),
    )
    assert select_title_match("sea quest", P.PS4, rows, now=NOW)[0] == "ambiguous"


def test_a_dlc_of_the_same_game_still_competes() -> None:
    rows = (
        meta("1", "Sea Quest"),
        meta("2", "Sea Quest: Abyss", content_type="dlc", parent="1", aliases=("Sea Quest",)),
    )
    assert select_title_match("sea quest", P.PS4, rows, now=NOW)[0] == "ambiguous"


def test_two_different_main_games_stay_ambiguous() -> None:
    rows = (
        meta("1", "Sea Quest"),
        meta("2", "Sea Quest"),
        meta("3", "Sea Quest: Gold", edition=True, parent="1"),
    )
    assert select_title_match("sea quest", P.PS4, rows, now=NOW)[0] == "ambiguous"


def test_an_edition_alone_on_the_platform_is_still_not_learnable() -> None:
    rows = (
        meta("1", "Sea Quest", (P.PS3,)),
        meta("2", "Sea Quest: Gold", edition=True, parent="1", aliases=("Sea Quest",)),
    )
    assert select_title_match("sea quest", P.PS4, rows, now=NOW)[0] == "unsupported_content"


# --- fix 4: parent_game no longer makes a remaster or a port an edition ----------------------------


def igdb_rows(*rows: dict[str, object]) -> httpx.MockTransport:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "id.twitch.tv":
            return httpx.Response(200, json={"access_token": "token", "expires_in": 3600})
        return httpx.Response(200, json=list(rows))

    return httpx.MockTransport(respond)


def raw(id: int, game_type: str, **fields: object) -> dict[str, object]:
    return {
        "id": id,
        "name": f"Game {id}",
        "platforms": [{"name": "PlayStation 4"}],
        "game_type": {"type": game_type},
        **fields,
    }


@pytest.mark.parametrize(
    ("row", "edition", "parent"),
    [
        (raw(1, "Remaster", parent_game=70100), False, "70100"),
        (raw(2, "Port", parent_game=70008), False, "70008"),
        (raw(3, "Remake", parent_game=70010), False, "70010"),
        (raw(4, "Main Game", parent_game=7), False, "7"),
        (raw(5, "Main Game", version_parent=70001, version_title="Gold Edition"), True, "70001"),
        (raw(6, "Main Game", version_title="Day One"), True, ""),
        (raw(7, "DLC", parent_game=70001), False, "70001"),
        (raw(8, "Main Game"), False, ""),
    ],
)
@pytest.mark.asyncio
async def test_only_version_parent_or_version_title_make_an_edition(
    row: dict[str, object], edition: bool, parent: str
) -> None:
    (parsed,) = await IgdbMetadataProvider("id", "secret", igdb_rows(row)).search("Game")
    assert (parsed.edition, parsed.parent_external_id) == (edition, parent)


@pytest.mark.asyncio
async def test_a_remaster_with_another_name_is_a_new_game(tmp_path: Path) -> None:
    answer = (
        meta(
            "70006",
            "Need for Speed: Hot Pursuit - Remastered",
            content_type="remaster",
            parent="70100",
        ),
    )
    s = Setup(tmp_path, {"need for speed hot pursuit remastered": answer})
    (result,) = await s.resolve("need for speed hot pursuit remastered")
    assert (result.status, result.reason) == (S.LEARNED, "new_game")
    assert s.rows("SELECT external_id FROM external_game_references") == [("70006",)]


FIFA_18 = (
    meta("70007", "FIFA 18", (P.SWITCH,), content_type="port", parent="70008"),
    meta("70008", "FIFA 18", (P.PS4, P.XBOX_ONE)),
    meta("70009", "FIFA 18: ICON Edition", (P.PS4,), edition=True, parent="70008"),
)


@pytest.mark.asyncio
async def test_a_port_with_the_same_name_joins_its_parent_game(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"fifa 18": FIFA_18})
    (switch,) = await s.resolve("fifa 18", platform=P.SWITCH)
    assert (switch.status, switch.reason) == (S.LEARNED, "new_game")
    (ps4,) = await s.resolve("fifa 18", platform=P.PS4, listing_id="r1-002")
    assert (ps4.status, ps4.reason) == (S.LEARNED, "new_release")
    assert switch.entry is not None and ps4.entry is not None
    assert switch.entry.release_identity is not None and ps4.entry.release_identity is not None
    assert switch.entry.release_identity.game_id == ps4.entry.release_identity.game_id
    assert s.rows("SELECT count(*) FROM games WHERE canonical_name='FIFA 18'") == [(1,)]
    assert s.rows("SELECT external_id FROM external_game_references") == [("70008",)]
    assert sorted(s.rows("SELECT platform FROM game_releases")) == [("Nintendo Switch",), ("PS4",)]


@pytest.mark.asyncio
async def test_a_port_with_the_same_name_links_the_seed_game(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"fifa 18": FIFA_18})
    s.seed("seed-fifa-18", "FIFA 18", P.PS4)
    (result,) = await s.resolve("fifa 18", platform=P.SWITCH)
    assert (result.status, result.reason) == (S.LEARNED, "seed_link")
    assert s.rows("SELECT count(*) FROM games WHERE canonical_name='FIFA 18'") == [(1,)]
    assert s.rows("SELECT game_id, external_id FROM external_game_references") == [
        ("seed-fifa-18", "70008")
    ]


def test_a_port_without_its_parent_in_the_answer_is_its_own_game() -> None:
    # Without the parent row the names cannot be compared: the port keeps its own
    # identity (never a merge); a later clash by name stays name_taken, never a link.
    port = meta("70007", "FIFA 18", (P.SWITCH,), content_type="port", parent="70008")
    assert select_title_match("fifa 18", P.SWITCH, (port,), now=NOW) == ("confirmed", port)


def test_a_same_name_remake_is_its_own_game_never_merged_into_the_original() -> None:
    original = meta("70010", "Ratchet & Clank", (P.PS2,))
    remake = meta("70011", "Ratchet & Clank", (P.PS4,), content_type="remake", parent="70010")
    assert select_title_match("ratchet clank", P.PS4, (original, remake), now=NOW) == (
        "confirmed",
        remake,
    )


@pytest.mark.asyncio
async def test_a_same_name_remake_after_its_original_is_a_name_clash_not_a_merge(
    tmp_path: Path,
) -> None:
    original = meta("70010", "Ratchet & Clank", (P.PS2,))
    remake = meta("70011", "Ratchet & Clank", (P.PS4,), content_type="remake", parent="70010")
    s = Setup(tmp_path, {"ratchet clank": (original, remake)})
    (ps2,) = await s.resolve("ratchet clank", platform=P.PS2)
    (ps4,) = await s.resolve("ratchet clank", platform=P.PS4, listing_id="r1-002")
    assert (ps2.status, ps4.status, ps4.reason) == (S.LEARNED, S.AMBIGUOUS, "name_taken")
    assert s.rows("SELECT external_id FROM external_game_references") == [("70010",)]


def test_two_versions_with_the_same_name_on_the_platform_are_ambiguous() -> None:
    rows = (
        meta("70010", "Ratchet & Clank", (P.PS2,)),
        meta("70012", "Ratchet & Clank", (P.PS3,), content_type="remaster", parent="70010"),
        meta("70011", "Ratchet & Clank", (P.PS4, P.PS5), content_type="remake", parent="70010"),
        meta("70013", "Ratchet & Clank", (P.PS4, P.PS5), content_type="port", parent="70010"),
    )
    assert select_title_match("ratchet clank", P.PS4, rows, now=NOW)[0] == "ambiguous"
    # On PS3 the remaster is alone: it joins the PS2 game.
    status, selected = select_title_match("ratchet clank", P.PS3, rows, now=NOW)
    assert status == "confirmed" and selected is not None
    assert (selected.external_id, set(selected.platforms)) == ("70010", {P.PS2, P.PS3})


# --- fix 5: alias kinds, file names and other games' names ------------------------------------------

WARFARE = (
    meta(
        "70014",
        "Call of Duty: Modern Warfare",
        (P.PS4, P.XBOX_ONE),
        aliases=(
            "CoD MW",  # 3B-7: "CoD MW 2019" brings a new word (2019)
            "Call of Duty: Warzone",
            "Olympus",
            "bootstrapper.exe",
            "Call of Duty 2019",
            "Llamada del Deber: Guerra Moderna",
        ),
        kinds=(
            "Abbreviation",
            "Alternative spelling",
            "Working title",
            "Alternative spelling",
            "",
            "Spanish title",
        ),
    ),
    meta("70015", "Call of Duty: Warzone", (P.PS4,)),
)


@pytest.mark.asyncio
async def test_codenames_file_names_other_games_and_untyped_aliases_are_not_stored(
    tmp_path: Path,
) -> None:
    s = Setup(tmp_path, {"call of duty modern warfare": WARFARE})
    (result,) = await s.resolve("call of duty modern warfare")
    assert result.status is S.LEARNED and result.entry is not None
    assert result.entry.detection_aliases == ("CoD MW", "Llamada del Deber: Guerra Moderna")
    assert sorted(s.rows("SELECT alias, reason FROM discarded_aliases")) == [
        ("Call of Duty 2019", "no_kind"),
        ("Call of Duty: Warzone", "other_game"),
        ("Olympus", "name_kind"),
        ("bootstrapper.exe", "file_name"),
    ]


@pytest.mark.asyncio
async def test_the_alias_kind_and_the_release_fields_are_requested_from_igdb() -> None:
    bodies: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "id.twitch.tv":
            return httpx.Response(200, json={"access_token": "token", "expires_in": 3600})
        bodies.append(request.content.decode())
        return httpx.Response(200, json=[])

    await IgdbMetadataProvider("id", "secret", httpx.MockTransport(respond)).search("Game")
    (body,) = bodies
    for field in ("alternative_names.comment", "first_release_date", "game_status.status"):
        assert field in body, f"IGDB query does not ask for {field}"


@pytest.mark.asyncio
async def test_igdb_alias_kinds_and_release_fields_are_parsed() -> None:
    row = raw(
        9,
        "Main Game",
        alternative_names=[{"name": "G9", "comment": "Acronym"}, {"name": "Game Nine"}],
        first_release_date=1_500_000_000,
        game_status={"status": "Released"},
    )
    (parsed,) = await IgdbMetadataProvider("id", "secret", igdb_rows(row)).search("Game")
    assert parsed.aliases == ("G9", "Game Nine")
    assert parsed.alias_kinds == ("acronym", "")
    assert (parsed.first_release_date, parsed.release_status) == (1_500_000_000, "released")


@pytest.mark.asyncio
async def test_a_row_without_the_release_date_is_unreleased_never_assumed_released() -> None:
    # If IGDB stops sending first_release_date (or the field name is wrong), nothing
    # is learned: the safe side, and every resolution says "unreleased".
    (parsed,) = await IgdbMetadataProvider("id", "secret", igdb_rows(raw(10, "Main Game"))).search(
        "Game"
    )
    assert parsed.first_release_date is None
    assert select_title_match("game 10", P.PS4, (parsed,), now=NOW)[0] == "unreleased"


def test_alias_kinds_must_match_the_aliases() -> None:
    with pytest.raises(ValueError):
        meta("1", "Sea Quest", aliases=("SQ Saga",), kinds=("abbreviation", "acronym"))
    with pytest.raises(ValueError):
        GameMetadata("igdb", "1", "Sea Quest", (P.PS4,), first_release_date=True)  # type: ignore[arg-type]


# --- fix 6: rejected credentials ---------------------------------------------------------------------


def twitch(status: int, igdb_status: int = 200) -> tuple[httpx.MockTransport, list[str]]:
    hosts: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == "id.twitch.tv":
            if status != 200:
                return httpx.Response(status, text=f"bad {CLIENT_ID} {CLIENT_SECRET}")
            return httpx.Response(200, json={"access_token": "tok-1234", "expires_in": 3600})
        return httpx.Response(igdb_status, json=[])

    return httpx.MockTransport(respond), hosts


@pytest.mark.parametrize("status", [400, 401, 403])
@pytest.mark.asyncio
async def test_twitch_rejecting_the_credentials_stops_asking(status: int) -> None:
    transport, hosts = twitch(status)
    provider = IgdbMetadataProvider(CLIENT_ID, CLIENT_SECRET, transport)
    assert provider.credentials_rejected is False
    for _ in range(2):
        with pytest.raises(MetadataAuthRejected) as error:
            await provider.search("Game")
        assert CLIENT_ID not in str(error.value) and CLIENT_SECRET not in str(error.value)
    assert provider.credentials_rejected is True
    assert hosts == ["id.twitch.tv"]  # no second token request, no IGDB request


@pytest.mark.asyncio
async def test_igdb_forbidding_the_client_is_a_rejection() -> None:
    transport, _ = twitch(200, igdb_status=403)
    provider = IgdbMetadataProvider(CLIENT_ID, CLIENT_SECRET, transport)
    with pytest.raises(MetadataAuthRejected):
        await provider.search("Game")
    assert provider.credentials_rejected is True


@pytest.mark.asyncio
async def test_igdb_unauthorized_twice_with_fresh_tokens_is_a_rejection() -> None:
    transport, hosts = twitch(200, igdb_status=401)
    provider = IgdbMetadataProvider(CLIENT_ID, CLIENT_SECRET, transport)
    with pytest.raises(MetadataUnavailable) as first:
        await provider.search("Game")
    assert not isinstance(first.value, MetadataAuthRejected)  # maybe just an expired token
    with pytest.raises(MetadataAuthRejected):
        await provider.search("Game")
    assert provider.credentials_rejected is True
    assert hosts.count("id.twitch.tv") == 2


@pytest.mark.asyncio
async def test_temporary_failures_are_not_a_rejection() -> None:
    for status in (429, 500):
        transport, _ = twitch(status)
        provider = IgdbMetadataProvider(CLIENT_ID, CLIENT_SECRET, transport)
        with pytest.raises(MetadataUnavailable) as error:
            await provider.search("Game")
        assert not isinstance(error.value, MetadataAuthRejected)
        assert provider.credentials_rejected is False


@pytest.mark.asyncio
async def test_the_resolver_carries_the_rejection_notice(tmp_path: Path) -> None:
    s = Setup(tmp_path)
    transport, _ = twitch(400)
    s.schedule.provider = IgdbMetadataProvider(CLIENT_ID, CLIENT_SECRET, transport)
    assert s.resolver.notice is None
    results = await s.resolve("title a", "title b")
    assert [result.status for result in results] == [S.UNAVAILABLE, S.UNAVAILABLE]
    assert s.resolver.notice == CREDENTIALS_REJECTED_NOTICE


@pytest.mark.parametrize(
    ("raw_id", "raw_secret"),
    [
        (f" {CLIENT_ID} ", CLIENT_SECRET),
        (CLIENT_ID, f"{CLIENT_SECRET}\n"),
        (f"\t{CLIENT_ID}", f" {CLIENT_SECRET} "),
    ],
)
def test_the_composition_strips_the_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw_id: str, raw_secret: str
) -> None:
    pipeline = Pipeline(
        tmp_path, monkeypatch, FakeProvider(RAYMAN), credentials=(raw_id, raw_secret)
    )
    assert pipeline.built_with == [(CLIENT_ID, CLIENT_SECRET)]


@pytest.mark.asyncio
async def test_rejected_credentials_give_one_visible_notice_and_no_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    transport, hosts = twitch(400)
    provider = IgdbMetadataProvider(CLIENT_ID, CLIENT_SECRET, transport)
    pipeline = Pipeline(tmp_path, monkeypatch, provider)  # type: ignore[arg-type]
    with caplog.at_level(logging.DEBUG):
        generation, execution = await pipeline.run()
    assert hosts == ["id.twitch.tv"]  # one rejected token request, then as without credentials
    assert [record.listing_id for record in execution.ambiguous_candidates] == ["lot-1"]
    terminal, report = reports(generation, execution)
    assert terminal.count(CREDENTIALS_REJECTED_NOTICE) == 1
    assert json.loads(report)["summary"]["lot_titles"]["notice"] == CREDENTIALS_REJECTED_NOTICE
    logged = [
        r.getMessage() for r in caplog.records if CREDENTIALS_REJECTED_NOTICE in r.getMessage()
    ]
    assert logged == [CREDENTIALS_REJECTED_NOTICE]
    for text in (terminal, report, caplog.text):
        assert CLIENT_ID not in text and CLIENT_SECRET not in text and "tok-1234" not in text


def test_the_generic_threshold_setting_defaults_to_three_and_is_validated() -> None:
    assert MetadataConfig().lot_title_generic_threshold == 3
    for invalid in (1, 0, 51, "3"):
        with pytest.raises(ValidationError):
            MetadataConfig(lot_title_generic_threshold=invalid)


def test_the_composition_passes_the_generic_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = Pipeline(tmp_path, monkeypatch, FakeProvider(), lot_title_generic_threshold=4)
    resolver = pipeline.runtime.search_orchestrator.title_resolver
    assert isinstance(resolver, MetadataTitleResolver)
    assert resolver.generic_threshold == 4


def test_the_example_configurations_document_the_generic_threshold() -> None:
    root = Path(__file__).parents[2]
    for name in ("config.example.toml", "config.discovery.example.toml"):
        # 3B-6, user decision: the examples use 4 (with 3, Killer Instinct for Xbox One,
        # a correct learning, was lost); the code default stays 3.
        assert "lot_title_generic_threshold = 4" in (root / name).read_text(encoding="utf-8")
