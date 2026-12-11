"""3B-2 rule 6: IGDB aliases are filtered before they are stored, each discard with a reason."""

from pathlib import Path

import pytest

from application.interfaces.game_metadata import GameMetadata
from domain.entities import sale_text_lexicon as lexicon
from domain.entities.detected_game import Platform
from infrastructure.catalogs.alias_filter import (
    ALLOWED_ALIAS_KINDS,
    filter_aliases,
    foreign_names,
    screen_provider_aliases,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("alias", "reason"),
    [
        ("SQ", "short"),
        ("G.T", "short"),
        ("2017", "numeric"),
        ("1 2 3 4", "numeric"),
        ("PlayStation 4", "platform"),
        ("Nintendo Switch 2", "platform"),
        ("Xbox One", "platform"),
        ("PS Vita", "platform"),
        ("Deluxe", "generic"),
        ("Game of the Year Edition", "generic"),
        ("REMASTERED", "generic"),
        ("Other Game", "collision"),
    ],
)
def test_each_discard_reason(alias: str, reason: str) -> None:
    kept, discarded = filter_aliases("Sea Quest", (alias,), occupied={"other game"})
    assert kept == ()
    assert discarded == ((alias, reason),)


def test_good_aliases_are_kept_once_in_order() -> None:
    kept, discarded = filter_aliases(
        "Sea Quest", ("Sea Quest Saga", "SQ Saga", "sea quest saga", "Sea Quest"), occupied=set()
    )
    assert kept == ("Sea Quest Saga", "SQ Saga")
    assert discarded == ()


def test_a_title_that_only_contains_a_generic_word_is_kept() -> None:
    kept, _ = filter_aliases("Sea Quest", ("Sea Quest Deluxe", "Deluxe Racing"), occupied=set())
    assert kept == ("Sea Quest Deluxe", "Deluxe Racing")


def test_generic_alias_words_are_documented() -> None:
    readme = (Path(__file__).parents[2] / "docs" / "lexicon" / "README.md").read_text(
        encoding="utf-8"
    )
    section = readme.split("## Alias de IGDB (3B-2)", 1)[1].split("\n## ", 1)[0]
    for word in lexicon.GENERIC_ALIAS_WORDS:
        assert f"`{word}`" in section, word
    for word in ("collection", "edition", "remastered", "deluxe", "goty", "complete", "definitive"):
        assert word in lexicon.GENERIC_ALIAS_WORDS


# --- 3B-5: alias kinds, file names and other games of the same answer ---------------------


@pytest.mark.parametrize(
    "kind",
    [
        "Abbreviation",
        "acronym",
        "Alternative spelling",
        "Stylized title",
        "Spanish title",
        "English title",
        "Spanish title - translated",
        "English title - localized",
        "Alternative title",  # 3B-6: seen in a real answer, allowed by the user
    ],
)
def test_allowed_alias_kinds_are_kept(kind: str) -> None:
    assert screen_provider_aliases(("Sea Quest Saga",), (kind,), frozenset()) == (
        ("Sea Quest Saga",),
        (),
    )


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        ("Working title", "name_kind"),
        ("Codename", "name_kind"),
        ("Code name", "name_kind"),
        ("Beta title", "name_kind"),
        ("Japanese title - romanization", "name_kind"),
        ("Other", "name_kind"),
        # 3B-6: real IGDB comments for titles in another script stay out.
        ("Chinese title - simplified", "name_kind"),
        ("Chinese title - traditional", "name_kind"),
        ("Japanese title - stylized", "name_kind"),
        ("Russian Title", "name_kind"),
        ("Korean title", "name_kind"),
        ("Czech title", "name_kind"),
        ("Polish title", "name_kind"),
        ("Windows Executable", "name_kind"),
        ("", "no_kind"),
        ("   ", "no_kind"),
    ],
)
def test_other_or_missing_alias_kinds_are_discarded(kind: str, reason: str) -> None:
    assert screen_provider_aliases(("Project Solstice",), (kind,), frozenset()) == (
        (),
        (("Project Solstice", reason),),
    )


def test_without_kinds_every_alias_is_discarded_by_default() -> None:
    kept, discarded = screen_provider_aliases(("Sea Quest Saga", "SQ Saga"), (), frozenset())
    assert kept == ()
    assert discarded == (("Sea Quest Saga", "no_kind"), ("SQ Saga", "no_kind"))


@pytest.mark.parametrize("alias", ["RiftApart.exe", "MONOPOLY.EXE", "Sea Quest.app", "game.apk"])
def test_file_names_are_discarded_whatever_their_kind(alias: str) -> None:
    assert screen_provider_aliases((alias,), ("Alternative spelling",), frozenset()) == (
        (),
        ((alias, "file_name"),),
    )


def test_a_title_with_a_dot_is_not_a_file_name() -> None:
    kept, _ = screen_provider_aliases(
        ("Sea Quest Vol.2", "Mr. Quest"), ("Abbreviation",) * 2, frozenset()
    )
    assert kept == ("Sea Quest Vol.2", "Mr. Quest")


def test_the_name_of_another_game_in_the_same_answer_is_discarded() -> None:
    kept, discarded = screen_provider_aliases(
        ("Call of Duty: Warzone", "CoD MW 2019"),
        ("Alternative spelling", "Abbreviation"),
        frozenset({"call of duty warzone"}),
    )
    assert kept == ("CoD MW 2019",)
    assert discarded == (("Call of Duty: Warzone", "other_game"),)


def test_foreign_names_leave_out_the_game_itself_and_its_own_family() -> None:
    def row(
        external_id: str, name: str, parent: str = "", aliases: tuple[str, ...] = ()
    ) -> GameMetadata:
        return GameMetadata(
            "igdb",
            external_id,
            name,
            (Platform.PS4,),
            aliases,
            parent_external_id=parent,
            alias_kinds=("abbreviation",) * len(aliases),
        )

    selected = row("1", "Sea Quest", aliases=("SQ Saga",))
    candidates = (
        selected,
        row("2", "Sea Quest: Gold", parent="1", aliases=("SQ Gold",)),
        row("3", "Ocean Saga", aliases=("Deep Quest",)),
    )
    assert foreign_names(selected, candidates) == frozenset({"ocean saga", "deep quest"})


def test_alias_kinds_are_documented() -> None:
    readme = (Path(__file__).parents[2] / "docs" / "lexicon" / "README.md").read_text(
        encoding="utf-8"
    )
    section = readme.split("## Tipos de alias de IGDB (3B-5)", 1)[1].split("\n## ", 1)[0]
    for kind in ALLOWED_ALIAS_KINDS:
        assert f"`{kind}`" in section, kind
    for word in ("SIN VERIFICAR", "working title", "file_name", "other_game", "no_kind"):
        assert word in section, word
    # 3B-6: the comment values seen in real IGDB answers are listed.
    for seen in ("`Alternative title`", "`Chinese title - simplified`", "`Windows Executable`"):
        assert seen in section, seen
