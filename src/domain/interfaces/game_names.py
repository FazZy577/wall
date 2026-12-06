"""Port for every known name of one game identity (canonical name and aliases)."""

from abc import ABC, abstractmethod
from collections.abc import Iterable

from domain.entities.detected_game import DetectedGame
from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.entities.game_identity import GameIdentity


class IGameNameSource(ABC):
    """Names under which one exact game identity is known.

    Implemented by the game registry in use, so names learned later (for
    example from external metadata) are seen without changing the callers.
    """

    @abstractmethod
    def names_for(self, game: DetectedGame) -> tuple[str, ...]:
        """Return the canonical name and every alias of exactly this identity.

        Never names of another identity; an empty tuple when it is unknown.
        """


def identity_of(entry: GameCatalogEntry) -> GameIdentity | None:
    """The entry's valuation identity, or None when it has no usable one."""
    try:
        return GameIdentity(entry.canonical_name, entry.platform, entry.release_identity)
    except (TypeError, ValueError):
        return None


def names_of_identity(entries: Iterable[GameCatalogEntry], game: DetectedGame) -> tuple[str, ...]:
    """Names of the entries whose identity equals the game's (GameIdentity rules)."""
    try:
        identity = GameIdentity.from_game(game)
    except (TypeError, ValueError):
        return ()
    names: list[str] = []
    for entry in entries:
        if identity_of(entry) == identity:
            names.extend((entry.canonical_name, *entry.detection_aliases))
    return tuple(dict.fromkeys(names))
