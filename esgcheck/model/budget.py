"""The limits of one run and what was spent, shared by every client that sends requests."""

import logging
import threading

from esgcheck.documents import COST_LIMIT, REQUEST_LIMIT
from esgcheck.model.spend import Spend
from esgcheck.settings import Settings


class Budget:
    def __init__(self, settings: Settings, logger: logging.Logger) -> None:
        self._settings = settings
        self._logger = logger
        self._lock = threading.Lock()  # guards the counters and the spend
        self._spend: dict[str, Spend] = {}  # by prompt version
        self._sent = 0
        self.refused = 0  # requests not sent because of a limit

    def admit(self, label: str) -> str | None:
        """Count a request as sent, or give the limit that forbids sending it.

        Checking and counting are one step under the lock, so that parallel requests cannot
        pass the limit together.
        """
        with self._lock:
            reached = self._reached_limit()
            if reached is None:
                self._sent += 1
                self._add(label, Spend(requests=1))
                return None
            self.refused += 1
            first = self.refused == 1
        if first:
            self._logger.warning("%s: no more model requests are sent", reached)
        return reached

    def record(self, label: str, spend: Spend) -> None:
        """Add what an answer to a request with this label was billed for."""
        with self._lock:
            self._add(label, spend)

    def by_prompt(self) -> dict[str, Spend]:
        with self._lock:
            return dict(self._spend)

    def total(self) -> Spend:
        return sum(self.by_prompt().values(), Spend())

    def _reached_limit(self) -> str | None:
        """The limit that forbids another request; the caller holds the lock.

        The cost is that of the answers received, so requests still open can end above it.
        """
        if self._sent >= self._settings.max_model_requests:
            return REQUEST_LIMIT
        spent = sum(spend.cost_usd for spend in self._spend.values())
        if spent >= self._settings.max_run_cost_usd:
            return COST_LIMIT
        return None

    def _add(self, label: str, spend: Spend) -> None:
        """Add to the spend of a label; the caller holds the lock."""
        self._spend[label] = self._spend.get(label, Spend()) + spend
