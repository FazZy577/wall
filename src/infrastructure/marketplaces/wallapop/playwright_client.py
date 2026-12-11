"""Production Wallapop search client backed by Playwright."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Final, Protocol, TypeVar
from urllib.parse import urlencode, urlsplit

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    Response,
    async_playwright,
)
from playwright.async_api import (
    TimeoutError as PlaywrightTimeoutError,
)

from domain.entities.request_run import RequestKind, RequestOutcome, RequestRefusedError
from domain.entities.search_coverage import (
    MarketplaceCategory,
    MarketplaceSearchBatch,
    MarketplaceSearchFailure,
    SearchCoverage,
    SearchStopReason,
)
from domain.interfaces.marketplace_search import IMarketplaceSearch
from domain.interfaces.request_pacer import IRequestPacer
from infrastructure.marketplaces.wallapop.listing_id import (
    normalize_wallapop_listing_id,
)

logger = logging.getLogger(__name__)

_T = TypeVar("_T")

# ROB-1: signals of a challenge or captcha page. Wallapop's own anti-bot page has
# never been observed here, so these are the generic marks of common providers:
# "captcha" in a URL (reCAPTCHA, hCaptcha, DataDome's geo.captcha-delivery.com) or
# "challenge" (Cloudflare's challenges.cloudflare.com and /cdn-cgi/challenge-platform/),
# and the titles of Cloudflare's interstitial and block pages and of a plain denial.
# A false positive only stops the run, which is the safe side.
_CHALLENGE_URL_MARKERS: Final = ("captcha", "challenge")
_CHALLENGE_TITLE_MARKERS: Final = (
    "captcha", "just a moment", "attention required", "access denied",
)
_BLOCK_STATUSES: Final = frozenset({403, 429})


class PlaywrightStarter(Protocol):
    """Structural type returned by ``async_playwright``."""

    async def start(self) -> Playwright:
        """Start Playwright without entering a context manager."""
        ...


PlaywrightFactory = Callable[[], PlaywrightStarter]


class WallapopPlaywrightError(MarketplaceSearchFailure):
    """Base exception for Playwright-backed Wallapop searches."""


class WallapopSearchTimeoutError(WallapopPlaywrightError):
    """Raised when Wallapop does not produce a search response in time."""


class WallapopSearchHTTPError(WallapopPlaywrightError):
    """Raised when the captured search endpoint returns a non-200 status."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"Wallapop search returned HTTP {status_code}")


class WallapopSearchResponseError(WallapopPlaywrightError):
    """Raised when a captured response cannot be decoded or is malformed."""


class WallapopBlockedError(WallapopPlaywrightError):
    """ROB-1: the page navigation itself answered 403 or 429."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"Wallapop search page returned HTTP {status_code}")


class WallapopChallengeError(WallapopPlaywrightError):
    """ROB-1: Wallapop showed a captcha or challenge page."""


def _detail(error: BaseException) -> str:
    """A short, data-free description of a failed request for the run status."""
    if isinstance(error, WallapopPlaywrightError):
        return f"{type(error).__name__}: {error}"[:200]
    return type(error).__name__  # browser errors may carry URLs or page text


class WallapopPlaywrightClient(IMarketplaceSearch):
    """Search Wallapop by capturing its browser API responses.

    One browser, context, and page are opened lazily and reused for every
    search until :meth:`close` is called. Pagination is triggered through the
    Wallapop page itself, so the opaque ``meta.next_page`` token is never
    decoded or reconstructed by this client.

    ROB-1: every request (the search navigation and each page scroll) goes through
    ``_send``, which first waits for the pacer; each answer is classified and
    recorded once. After a block signal or an error the pacer refuses every later
    request: no retries, no evasion.
    """

    API_HOST = "api.wallapop.com"
    API_PATH = "/api/v3/search/section"
    SEARCH_URL = "https://es.wallapop.com/app/search"
    DEFAULT_TIMEOUT_MS = 30_000.0
    DEFAULT_MAX_PAGES = 3
    DEFAULT_USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )

    def __init__(
        self,
        *,
        pacer: IRequestPacer,
        timeout_ms: float = DEFAULT_TIMEOUT_MS,
        max_pages: int = DEFAULT_MAX_PAGES,
        headless: bool = False,
        debug_response_dir: Path | str | None = None,
        playwright_factory: PlaywrightFactory = async_playwright,
    ) -> None:
        if timeout_ms <= 0:
            raise ValueError("timeout_ms must be greater than zero")
        if max_pages <= 0:
            raise ValueError("max_pages must be greater than zero")
        if not isinstance(pacer, IRequestPacer):
            raise TypeError("pacer must be IRequestPacer")

        self._pacer = pacer
        self.timeout_ms = timeout_ms
        self.max_pages = max_pages
        self.headless = headless
        self.debug_response_dir = (
            Path(debug_response_dir) if debug_response_dir is not None else None
        )
        self._playwright_factory = playwright_factory
        self._playwright_manager: PlaywrightStarter | None = None
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._search_lock = asyncio.Lock()
        self._debug_search_number = 0
        self._last_response_urls: list[str] = []

    @property
    def is_open(self) -> bool:
        """Whether the reusable browser session is currently open."""
        return self._browser is not None and self._context is not None and self._page is not None

    @property
    def last_response_urls(self) -> tuple[str, ...]:
        """Endpoint responses captured during the most recent search."""
        return tuple(self._last_response_urls)

    async def __aenter__(self) -> "WallapopPlaywrightClient":
        await self.start()
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.close()

    async def start(self) -> None:
        """Open Chromium once; repeated calls reuse the existing session."""
        if self.is_open:
            return

        logger.info("Starting reusable Chromium session for Wallapop")
        try:
            manager = self._playwright_factory()
            self._playwright_manager = manager
            self._playwright = await manager.start()
            self._browser = await self._playwright.chromium.launch(headless=self.headless)
            self._context = await self._browser.new_context(
                viewport={"width": 1440, "height": 900},
                locale="es-ES",
                user_agent=self.DEFAULT_USER_AGENT,
            )
            await self._context.grant_permissions(
                ["geolocation"],
                origin="https://es.wallapop.com",
            )
            self._page = await self._context.new_page()
        except Exception as error:
            await self.close()
            raise WallapopPlaywrightError("Unable to start Chromium") from error

    async def close(self) -> None:
        """Close context, browser, and Playwright even after partial failures."""
        context, browser, playwright = self._context, self._browser, self._playwright
        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None
        self._playwright_manager = None

        for resource_name, close_operation in (
            ("browser context", context.close if context is not None else None),
            ("browser", browser.close if browser is not None else None),
            ("Playwright", playwright.stop if playwright is not None else None),
        ):
            if close_operation is None:
                continue
            try:
                await close_operation()
            except Exception:
                logger.exception("Failed to close %s", resource_name)

    async def search_listings(
        self,
        keywords: str,
        latitude: float,
        longitude: float,
        max_results: int,
    ) -> list[dict[str, Any]]:
        """Search and normalize listings captured from the real API endpoint.

        Used for the comparables of a detected game (ROB-2: labelled so in the log).
        """
        batch = await self._search(
            keywords, latitude, longitude, max_results, None, RequestKind.COMPARABLES
        )
        return list(batch.listings)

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
        """Capture data and coverage atomically under the same browser lock.

        ``max_pages`` (5-1) is this search's own page limit; None keeps the client's.
        """
        return await self._search(
            keywords, latitude, longitude, max_results, category, RequestKind.SEARCH, max_pages
        )

    async def _search(
        self,
        keywords: str,
        latitude: float,
        longitude: float,
        max_results: int,
        category: MarketplaceCategory | None,
        first_kind: RequestKind,
        max_pages: int | None = None,
    ) -> MarketplaceSearchBatch:
        if max_pages is not None and (type(max_pages) is not int or max_pages <= 0):
            raise ValueError("max_pages must be greater than zero")
        if category is not None and category is not MarketplaceCategory.CONSOLES_AND_VIDEO_GAMES:
            raise ValueError("Unsupported discovery category")
        if not keywords.strip() and category is None:
            raise ValueError("keywords cannot be empty")
        if max_results <= 0:
            raise ValueError("max_results must be greater than zero")
        if not -90 <= latitude <= 90:
            raise ValueError("latitude must be between -90 and 90")
        if not -180 <= longitude <= 180:
            raise ValueError("longitude must be between -180 and 180")

        async with self._search_lock:
            await self.start()
            if self._page is None or self._context is None:
                raise WallapopPlaywrightError("Chromium session was not initialized")

            self._last_response_urls = []
            self._debug_search_number += 1
            await self._context.set_geolocation({"latitude": latitude, "longitude": longitude})
            return await self._capture_search(
                page=self._page,
                keywords=keywords,
                latitude=latitude,
                longitude=longitude,
                max_results=max_results,
                category=category,
                first_kind=first_kind,
                max_pages=self.max_pages if max_pages is None else max_pages,
            )

    async def _capture_search(
        self,
        *,
        page: Page,
        keywords: str,
        latitude: float,
        longitude: float,
        max_results: int,
        category: MarketplaceCategory | None = None,
        first_kind: RequestKind = RequestKind.SEARCH,
        max_pages: int | None = None,
    ) -> MarketplaceSearchBatch:
        page_limit = self.max_pages if max_pages is None else max_pages
        response_queue: asyncio.Queue[Response] = asyncio.Queue()

        def handle_response(response: Response) -> None:
            if self._is_search_response(response.url):
                response_queue.put_nowait(response)

        page.on("response", handle_response)
        parameters: dict[str, str | float] = {
            "keywords": keywords, "latitude": latitude, "longitude": longitude,
        }
        if category is MarketplaceCategory.CONSOLES_AND_VIDEO_GAMES:
            # Official SEO landing's search parameters, checked 2026-10-02.
            parameters.update(category_id="24200", subcategory_ids="24203")
        query = urlencode(parameters)
        search_url = f"{self.SEARCH_URL}?{query}"
        received = 0
        pages_received = 0
        pending = False  # a request was made and its outcome is not recorded yet

        try:
            pending = True
            try:
                navigation = await self._send(
                    keywords,
                    first_kind,
                    lambda: page.goto(
                        search_url,
                        wait_until="domcontentloaded",
                        timeout=self.timeout_ms,
                    ),
                )
            except PlaywrightTimeoutError as error:
                raise WallapopSearchTimeoutError(
                    "Wallapop search page navigation timed out"
                ) from error
            status = getattr(navigation, "status", None)
            if type(status) is int and status in _BLOCK_STATUSES:
                raise WallapopBlockedError(status)
            if type(status) is int and status >= 400:
                raise WallapopSearchHTTPError(status)  # recorded as ERROR
            signal = await self._challenge_signal(page, keywords)
            if signal is not None:
                raise WallapopChallengeError(f"Wallapop showed a challenge page ({signal})")

            listings: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            stop_reason = SearchStopReason.UNREPORTED

            for page_number in range(1, page_limit + 1):
                try:
                    response = await self._next_response(response_queue)
                except WallapopSearchTimeoutError:
                    signal = await self._challenge_signal(page, keywords)
                    if signal is not None:
                        raise WallapopChallengeError(
                            f"Wallapop showed a challenge page ({signal})"
                        ) from None
                    raise
                self._last_response_urls.append(response.url)
                payload = await self._read_payload(response)
                await self._save_debug_payload(payload, page_number)
                page_items, next_page = self._extract_page(payload)
                pending = False
                self._pacer.record(RequestOutcome.OK, keywords)
                pages_received = page_number
                received += len(page_items)

                for item in page_items:
                    normalized = self._normalize_item(item)
                    if normalized is None:
                        continue
                    listing_id = normalized["id"]
                    if listing_id in seen_ids:
                        continue
                    seen_ids.add(listing_id)
                    listings.append(normalized)
                    if len(listings) >= max_results:
                        return MarketplaceSearchBatch(tuple(listings[:max_results]), SearchCoverage(
                            pages_received, page_limit, received, SearchStopReason.RESULT_LIMIT
                        ))

                if not next_page:
                    pagination_declared = (
                        "next_page" in payload["data"]["section"]
                        or "next_page" in payload.get("meta", {})
                    )
                    stop_reason = (
                        SearchStopReason.EXHAUSTED if pagination_declared
                        else SearchStopReason.PAGINATION_UNKNOWN
                    )
                    break
                if page_number >= page_limit:
                    stop_reason = SearchStopReason.PAGE_LIMIT
                    break

                # The pause between pages is the pacer's, like between searches.
                pending = True
                await self._send(
                    keywords,
                    RequestKind.PAGE,
                    lambda: page.evaluate("window.scrollTo(0, document.body.scrollHeight)"),
                )

            return MarketplaceSearchBatch(tuple(listings[:max_results]), SearchCoverage(
                pages_received, page_limit, received, stop_reason
            ))
        except RequestRefusedError:
            raise  # refused before any request: nothing to record
        except Exception as error:
            if pending:
                self._pacer.record(self._outcome_of(error), keywords, _detail(error))
            if isinstance(error, WallapopPlaywrightError):
                error.coverage = SearchCoverage(
                    pages_received, page_limit, received, SearchStopReason.ERROR
                )
            raise
        finally:
            page.remove_listener("response", handle_response)

    async def _send(
        self, search: str, kind: RequestKind, request: Callable[[], Awaitable[_T]]
    ) -> _T:
        """The one way to reach Wallapop: wait for the pacer, then make the request."""
        await self._pacer.acquire(search, kind)
        return await request()

    @staticmethod
    def _outcome_of(error: BaseException) -> RequestOutcome:
        """Classify a failed request (ROB-1). Only a captured JSON is OK."""
        if isinstance(error, WallapopChallengeError):
            return RequestOutcome.BLOCKED_CHALLENGE
        if isinstance(error, WallapopBlockedError):
            return RequestOutcome.BLOCKED_HTTP
        if isinstance(error, WallapopSearchHTTPError) and error.status_code in _BLOCK_STATUSES:
            return RequestOutcome.BLOCKED_HTTP
        if isinstance(error, WallapopSearchTimeoutError):
            return RequestOutcome.NO_RESPONSE
        return RequestOutcome.ERROR

    @staticmethod
    async def _challenge_signal(page: Page, keywords: str = "") -> str | None:
        """The challenge signal the page shows, or None (see _CHALLENGE_* markers).

        Only the host and path of a URL are named (never its query) and only the
        marker of a title: nothing of the page is kept.
        """
        urls = [page.url, *(getattr(frame, "url", "") for frame in page.frames)]
        for url in urls:
            if isinstance(url, str):
                parsed = urlsplit(url.casefold())
                where = f"{parsed.hostname or ''}{parsed.path}"
                if any(marker in where for marker in _CHALLENGE_URL_MARKERS):
                    return f"url {where[:120]}"
        try:
            title = await page.title()
        except Exception:
            return None  # an unreadable title is no signal; a missing JSON still stops
        if not isinstance(title, str):
            return None
        # The searched words can appear in the title: they are not a signal.
        folded = title.casefold()
        if keywords.strip():
            folded = folded.replace(keywords.strip().casefold(), " ")
        marker = next((m for m in _CHALLENGE_TITLE_MARKERS if m in folded), None)
        return None if marker is None else f"title contains {marker!r}"

    async def _next_response(
        self,
        response_queue: asyncio.Queue[Response],
    ) -> Response:
        try:
            return await asyncio.wait_for(
                response_queue.get(),
                timeout=self.timeout_ms / 1000,
            )
        except TimeoutError as error:
            raise WallapopSearchTimeoutError(
                f"No response captured from {self.API_PATH}"
            ) from error

    async def _read_payload(self, response: Response) -> dict[str, Any]:
        if response.status != 200:
            raise WallapopSearchHTTPError(response.status)
        try:
            payload: Any = await response.json()
        except Exception as error:
            raise WallapopSearchResponseError("Wallapop returned malformed JSON") from error
        if not isinstance(payload, dict):
            raise WallapopSearchResponseError("Wallapop response root is not an object")
        return payload

    @classmethod
    def _is_search_response(cls, url: str) -> bool:
        parsed = urlsplit(url)
        return parsed.hostname == cls.API_HOST and parsed.path == cls.API_PATH

    @staticmethod
    def _extract_page(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], str | None]:
        """Extract one page using the gateway's defensive nested schema."""
        if "data" not in payload:
            raise WallapopSearchResponseError(
                "Wallapop response field 'data' is missing"
            )
        data = payload["data"]
        if not isinstance(data, dict):
            raise WallapopSearchResponseError(
                "Wallapop response field 'data' is not an object"
            )

        if "section" not in data:
            raise WallapopSearchResponseError(
                "Wallapop response field 'data.section' is missing"
            )
        section = data["section"]
        if not isinstance(section, dict):
            raise WallapopSearchResponseError(
                "Wallapop response field 'data.section' is not an object"
            )

        if "items" not in section:
            raise WallapopSearchResponseError(
                "Wallapop response field 'data.section.items' is missing"
            )
        raw_items = section["items"]
        if not isinstance(raw_items, list):
            raise WallapopSearchResponseError(
                "Wallapop response field 'data.section.items' is not an array"
            )
        items = [item for item in raw_items if isinstance(item, dict)]

        section_next_page = WallapopPlaywrightClient._validate_next_page(
            section,
            "data.section.next_page",
        )
        meta_next_page: str | None = None
        if "meta" in payload:
            meta = payload["meta"]
            if not isinstance(meta, dict):
                raise WallapopSearchResponseError(
                    "Wallapop response field 'meta' is not an object"
                )
            meta_next_page = WallapopPlaywrightClient._validate_next_page(
                meta,
                "meta.next_page",
            )

        return items, meta_next_page or section_next_page

    @staticmethod
    def _validate_next_page(container: dict[str, Any], field_path: str) -> str | None:
        if "next_page" not in container:
            return None
        next_page = container["next_page"]
        if next_page is None or next_page == "":
            return None
        if not isinstance(next_page, str):
            raise WallapopSearchResponseError(
                f"Wallapop response field '{field_path}' has invalid type"
            )
        return next_page

    @staticmethod
    def _normalize_item(item: dict[str, Any]) -> dict[str, Any] | None:
        normalized: dict[str, Any] = dict(item)
        listing_id = normalize_wallapop_listing_id(item.get("id"))
        if listing_id is None:
            return None
        normalized["id"] = listing_id
        price = item.get("price")
        if isinstance(price, dict):
            normalized["price"] = price.get("amount")
            normalized["currency"] = price.get("currency")
        else:
            normalized["currency"] = item.get("currency")
        return normalized

    async def _save_debug_payload(
        self,
        payload: dict[str, Any],
        page_number: int,
    ) -> None:
        if self.debug_response_dir is None:
            return
        self.debug_response_dir.mkdir(parents=True, exist_ok=True)
        output_path = self.debug_response_dir / (
            f"search_{self._debug_search_number:03d}_page_{page_number:02d}.json"
        )
        with output_path.open("w", encoding="utf-8") as output_file:
            json.dump(payload, output_file, ensure_ascii=False, indent=2)
        logger.debug("Saved debug response to %s", output_path)
