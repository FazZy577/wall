"""Marketplace listing search interface (port)."""

from abc import ABC, abstractmethod
from typing import Any

from domain.entities.search_coverage import (
    MarketplaceCategory,
    MarketplaceSearchBatch,
    SearchCoverage,
)


class IMarketplaceSearch(ABC):
    """Minimal async contract for searching marketplace listings."""

    async def search_with_scope(
        self,
        keywords: str,
        latitude: float,
        longitude: float,
        max_results: int,
        *,
        category: MarketplaceCategory | None = None,
        max_pages: int | None = None,
    ) -> MarketplaceSearchBatch:
        """Compatibility path reports unknown coverage; never drops category filters.

        ``max_pages`` (5-1) overrides the client's own page limit for this search;
        the compatibility path asks one page.
        """
        del max_pages  # one page: the compatibility path has no paging
        if category is not None:
            raise NotImplementedError("This marketplace client does not support discovery categories")
        listings = await self.search_listings(
            keywords=keywords, latitude=latitude, longitude=longitude, max_results=max_results
        )
        return MarketplaceSearchBatch(tuple(listings), SearchCoverage())

    @abstractmethod
    async def search_listings(
        self,
        keywords: str,
        latitude: float,
        longitude: float,
        max_results: int,
    ) -> list[dict[str, Any]]:
        """Return normalized raw listings matching the search criteria."""
        pass
