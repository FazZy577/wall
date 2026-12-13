"""Provider-neutral metadata and unknown-game resolution ports (never prices)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, Platform
from domain.entities.game_catalog_entry import GameCatalogEntry


@dataclass(frozen=True)
class GameMetadata:
    provider: str
    external_id: str
    name: str
    platforms: tuple[Platform, ...]
    aliases: tuple[str, ...] = ()
    content_type: str = "unknown"
    edition: bool = False
    source_url: str = ""
    # 3B-5. The provider's id of the game this row derives from (an edition's
    # version_parent or a port's parent_game), empty for an independent game.
    parent_external_id: str = ""
    # The provider's kind of each alias, in the order of ``aliases`` (casefolded; ""
    # when the provider gave none). Empty: no alias has a known kind.
    alias_kinds: tuple[str, ...] = ()
    # First release date (Unix seconds) and release status (casefolded, "" when
    # absent). No date means "not known to be released": never learned.
    first_release_date: int | None = None
    release_status: str = ""

    def __post_init__(self) -> None:
        if any(not isinstance(value, str) or not value.strip()
               for value in (self.provider, self.external_id, self.name, self.content_type)):
            raise ValueError("Metadata requires non-empty identifiers, name and content type")
        if not isinstance(self.source_url, str) or not isinstance(self.edition, bool):
            raise ValueError("Invalid metadata source URL or edition flag")
        if isinstance(self.aliases, (str, bytes)) or isinstance(self.platforms, (str, bytes)):
            raise ValueError("Metadata names and platforms require sequences")
        if any(not isinstance(p, Platform) or p is Platform.UNKNOWN for p in self.platforms):
            raise ValueError("Metadata platforms must be concrete")
        if any(not isinstance(alias, str) or not alias.strip() for alias in self.aliases):
            raise ValueError("Metadata aliases must be non-empty strings")
        if not isinstance(self.parent_external_id, str) or not isinstance(self.release_status, str):
            raise ValueError("Invalid metadata parent or release status")
        if isinstance(self.alias_kinds, (str, bytes)) or any(
            not isinstance(kind, str) for kind in self.alias_kinds
        ):
            raise ValueError("Metadata alias kinds must be strings")
        if self.alias_kinds and len(tuple(self.alias_kinds)) != len(tuple(self.aliases)):
            raise ValueError("Metadata alias kinds must follow the aliases")
        if self.first_release_date is not None and type(self.first_release_date) is not int:
            raise ValueError("Metadata release date must be Unix seconds")
        object.__setattr__(self, "platforms", tuple(self.platforms))
        object.__setattr__(self, "aliases", tuple(self.aliases))
        object.__setattr__(self, "alias_kinds", tuple(self.alias_kinds))


class MetadataUnavailable(RuntimeError):
    """Safe, credential-free provider failure."""


class MetadataTruncated(MetadataUnavailable):
    """The provider hit its row limit: the answer is incomplete, never a partial success.

    A MetadataUnavailable for callers that do not tell it apart (B09); lot titles
    treat it as ambiguous and let it expire instead of retrying every few minutes.
    """


class MetadataAuthRejected(MetadataUnavailable):
    """The provider rejected the configured credentials: not retried in this process."""


class MetadataDeferred(RuntimeError):
    """Query awaits the next run's budget or another worker's active request."""


class MetadataBudgetExhausted(MetadataDeferred):
    """ROB-3: the run's request budget is spent. A warning for the run, never a failure."""


class IMetadataSchedule(ABC):
    @abstractmethod
    def begin_run(self) -> None:
        """Reset the request budget for one explicit scan."""

    @abstractmethod
    def remember(self, listing: CandidateListing, query: str, platform: Platform) -> None:
        """Retain a representative observation for later identity-only maintenance."""

    @abstractmethod
    def due_listings(self, limit: int) -> tuple[CandidateListing, ...]:
        """Return bounded observations whose metadata is due for another attempt."""

    @abstractmethod
    def resolution_status(self, query: str, status: str) -> None:
        """Apply the pending interval without extending it on cache hits."""


class IGameMetadataProvider(ABC):
    @property
    def credentials_rejected(self) -> bool:
        """Whether the provider rejected the credentials (3B-5); never their values."""
        return False

    @abstractmethod
    async def search(self, name: str) -> tuple[GameMetadata, ...]:
        """Return complete bounded candidate results or raise MetadataUnavailable."""


class IMetadataResolutionStore(ABC):
    @abstractmethod
    def record_resolution(
        self, listing: CandidateListing, query: str, platform: Platform,
        status: str, candidates: tuple[GameMetadata, ...],
        selected: GameMetadata | None = None,
    ) -> GameCatalogEntry | None:
        """Atomically persist evidence and an optional confirmed identity."""


class IUnknownGameResolver(ABC):
    async def begin_run(self) -> tuple[str, ...]:
        """Run bounded identity maintenance and return listing IDs with failures."""
        return ()

    @abstractmethod
    def needs_resolution(self, listing: CandidateListing, games: tuple[DetectedGame, ...]) -> bool:
        """Whether a locally matched title leaves a possible unknown sequel/subtitle."""

    @abstractmethod
    async def resolve(self, listing: CandidateListing) -> bool:
        """Confirm an unknown identity and refresh detection; return whether changed."""
