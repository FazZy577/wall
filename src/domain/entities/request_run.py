"""ROB-1: the outcome of each marketplace request and the status of one run.

Every request to the marketplace is classified into a closed set of outcomes.
Only OK counts as results (an OK answer can hold zero items). Any other outcome
stops the run for good: no more requests, no retries.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from domain.entities.search_coverage import (
    MarketplaceSearchFailure,
    SearchCoverage,
    SearchStopReason,
)

# Fixed in code, not configurable: no configuration can ask for less than this
# pause between two requests to the marketplace.
MIN_REQUEST_DELAY_FLOOR: Final[float] = 2.0


class RequestOutcome(StrEnum):
    OK = "ok"  # the expected JSON was captured (zero items is still OK)
    BLOCKED_HTTP = "blocked_http"  # HTTP 403 or 429
    BLOCKED_CHALLENGE = "blocked_challenge"  # a captcha or challenge page
    NO_RESPONSE = "no_response"  # the expected JSON did not arrive in time
    ERROR = "error"  # anything else (other status, malformed JSON, browser error)


class RunStatus(StrEnum):
    COMPLETE = "complete"
    STOPPED_BLOCKED = "stopped_blocked"
    STOPPED_BUDGET = "stopped_budget"
    STOPPED_ERROR = "stopped_error"


_STATUS_BY_OUTCOME: Final = {
    RequestOutcome.BLOCKED_HTTP: RunStatus.STOPPED_BLOCKED,
    RequestOutcome.BLOCKED_CHALLENGE: RunStatus.STOPPED_BLOCKED,
    # A missing answer may be a silent block: it is treated as one.
    RequestOutcome.NO_RESPONSE: RunStatus.STOPPED_BLOCKED,
    RequestOutcome.ERROR: RunStatus.STOPPED_ERROR,
}


def stop_status(outcome: RequestOutcome) -> RunStatus | None:
    """The status a run stops with after this outcome; None for OK."""
    return _STATUS_BY_OUTCOME.get(outcome)


@dataclass(frozen=True)
class RunStop:
    """Why and where the run stopped. ``outcome`` is None for the budget."""

    status: RunStatus
    search: str
    outcome: RequestOutcome | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        if self.status is RunStatus.COMPLETE:
            raise ValueError("a stop cannot be COMPLETE")
        if (self.outcome is None) != (self.status is RunStatus.STOPPED_BUDGET):
            raise ValueError("only the budget stops without a request outcome")


class RequestRefusedError(MarketplaceSearchFailure):
    """The pacer refused a request because the run is stopped (no request was made)."""

    def __init__(self, stop: RunStop) -> None:
        self.stop = stop
        self.coverage = SearchCoverage(stop_reason=SearchStopReason.ERROR)
        super().__init__(f"Marketplace request refused: run {stop.status.value}")


@dataclass(frozen=True)
class RunStatusReport:
    """The run status shown in the terminal and JSON reports."""

    status: RunStatus
    requests_made: int
    requests_refused: int
    request_budget: int
    searches_not_run: int
    stopped_at_search: str | None = None
    outcome: RequestOutcome | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        for name in ("requests_made", "requests_refused", "request_budget", "searches_not_run"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if (self.status is RunStatus.COMPLETE) != (self.stopped_at_search is None):
            raise ValueError("only a stopped run names the search where it stopped")

    @property
    def partial(self) -> bool:
        return self.status is not RunStatus.COMPLETE

    @classmethod
    def from_stop(
        cls,
        stop: RunStop | None,
        *,
        requests_made: int,
        requests_refused: int,
        request_budget: int,
        searches_not_run: int,
    ) -> "RunStatusReport":
        if stop is None:
            return cls(
                RunStatus.COMPLETE,
                requests_made,
                requests_refused,
                request_budget,
                searches_not_run,
            )
        return cls(
            stop.status,
            requests_made,
            requests_refused,
            request_budget,
            searches_not_run,
            stop.search,
            stop.outcome,
            stop.detail,
        )
