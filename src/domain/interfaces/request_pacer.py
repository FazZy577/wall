"""ROB-1: the single gate every marketplace request passes through (port)."""

from abc import ABC, abstractmethod

from domain.entities.request_run import RequestOutcome, RunStop


class IRequestPacer(ABC):
    """Pause before each request, count it against the run budget and stop for good
    after a block signal or an error."""

    @abstractmethod
    async def acquire(self, search: str) -> None:
        """Wait the pause, then allow one request for ``search``.

        Raises RequestRefusedError, without waiting or requesting, once the run is
        stopped or its budget is spent.
        """

    @abstractmethod
    def record(self, outcome: RequestOutcome, search: str, detail: str = "") -> None:
        """Record the answer of the request just made; any non-OK outcome stops the run."""

    @property
    @abstractmethod
    def stop(self) -> RunStop | None:
        """Why the run stopped, or None while it may go on."""

    @property
    @abstractmethod
    def requests_made(self) -> int:
        """Requests allowed so far in this run."""

    @property
    @abstractmethod
    def requests_refused(self) -> int:
        """Requests refused because the run was stopped or out of budget."""

    @property
    @abstractmethod
    def max_requests(self) -> int:
        """The request budget of the run."""
