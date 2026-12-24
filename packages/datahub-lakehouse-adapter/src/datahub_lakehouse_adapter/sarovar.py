"""Reads Sarovar's HTTP API without making DataHub's pages wait for its slow answers.

Sarovar can take minutes to report that a database is down. So its health run is fetched in the
background, and a slower answer to any other request is kept for the next attempt.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import tzinfo
from pathlib import Path
from typing import Any

import requests

from datahub_lakehouse_adapter.content import Busy, Outage
from datahub_lakehouse_adapter.policies import effective
from datahub_lakehouse_adapter.tables import Limits, evaluated
from datahub_lakehouse_adapter.values import Row

logger = logging.getLogger(__name__)

REFRESH_SECONDS = 240
RETRY_SECONDS = 30
KEEP_SECONDS = 300


@dataclass(frozen=True)
class HealthRun:
    """Sarovar's latest health run. It is empty until the collector has run once."""

    records: list[Row]
    limits: Limits
    collected: str | None
    problem: str | None = None  # why this run could not be refreshed since


def wait(answer: Future[Any], deadline: float) -> Any:
    try:
        return answer.result(max(0, deadline - time.monotonic()))
    except TimeoutError:
        raise Busy from None


class Sarovar:
    """`zone` is that of Sarovar's times without an offset, or None for this computer's."""

    def __init__(
        self, url: str, ca_file: Path | None = None, zone: tzinfo | None = None
    ) -> None:
        self.zone = zone
        self._url = url.rstrip("/")
        self._session = requests.Session()
        self._session.trust_env = False  # an internal service, so never use a proxy
        self._session.verify = str(ca_file) if ca_file else True
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="sarovar")
        self._lock = threading.Lock()
        self._answers: dict[tuple[Any, ...], tuple[float, Future[Any]]] = {}
        self._run: HealthRun | None = None
        self._problem: str | None = None
        self._attempted = threading.Event()

    def _request(
        self, method: str, path: str, arguments: Row, timeout: float = 150
    ) -> Any:
        """The JSON answer. Sarovar's own error texts can hold hosts and SQL, so only log them."""
        values = {"json" if method == "POST" else "params": arguments}
        try:
            response = self._session.request(
                method,
                f"{self._url}{path}",
                timeout=(3, timeout),
                allow_redirects=False,
                **values,  # type: ignore[arg-type]
            )
        except OSError as error:  # includes every requests.RequestException
            logger.warning("Sarovar %s failed: %s", path, error)
            raise Outage(
                "Sarovar did not answer. Check that it runs and that this computer can reach it"
            ) from error
        if response.status_code != 200:
            logger.warning("Sarovar %s returned HTTP %s", path, response.status_code)
            raise Outage(f"Sarovar answered with HTTP status {response.status_code}")
        try:
            return response.json()
        except ValueError as error:
            raise Outage("SAROVAR_URL is not the address of Sarovar") from error

    def refresh(self) -> bool:
        """Fetch the latest health run. A failure keeps the previous one."""
        try:
            limits = self._request("GET", "/api/config", {}, 30)["thresholds"]
            latest = self._request("GET", "/api/tables/latest", {})
            error, records = latest.get("error"), latest["tables"]
            if error and error != "waiting":  # "waiting" means no health run yet
                logger.warning("Sarovar has no health data: %s", error)
                raise Outage("Sarovar is running but could not read its health data")
            times = [evaluated(record, self.zone) for record in records]
            self._run = HealthRun(
                records,
                effective(limits, self._saved_thresholds()),
                max(filter(None, times), default=None),
            )
            self._problem = None
        except Outage as error:
            self._problem = str(error)
        except Exception:
            logger.exception("Unexpected health data")
            self._problem = "Sarovar's health data is not in the expected format"
        self._attempted.set()
        return self._problem is None

    def _saved_thresholds(self) -> list[Row]:
        """Sarovar keeps these in another database, without which it uses its built-in limits."""
        try:
            answer = self._request("GET", "/api/settings/thresholds", {}, 30)
        except Outage:
            return []
        return answer["thresholds"]

    def refresh_forever(self, then: Callable[[HealthRun], None]) -> None:
        while True:
            done = self.refresh()
            if done and self._run is not None:
                try:
                    then(self._run)
                except Exception:
                    logger.exception("Could not process Sarovar's health run")
                    done = False
            time.sleep(REFRESH_SECONDS if done else RETRY_SECONDS)

    def health_run(self, deadline: float) -> HealthRun:
        if not self._attempted.wait(max(0, deadline - time.monotonic())):
            raise Busy
        run, problem = self._run, self._problem
        if run is None:
            raise Outage(problem or "Sarovar has not answered yet")
        return replace(run, problem=problem)

    @property
    def state(self) -> str:
        return self._problem or ("connected" if self._attempted.is_set() else "waiting")

    def ask(self, method: str, path: str, **arguments: Any) -> Future[Any]:
        """One shared request per question, whose answer is kept for five minutes."""
        key = (method, path, *sorted(arguments.items()))
        now = time.monotonic()
        with self._lock:
            self._answers = {
                name: (started, answer)
                for name, (started, answer) in self._answers.items()
                if not answer.done()
                or (now - started < KEEP_SECONDS and answer.exception() is None)
            }
            if key not in self._answers:
                # Sarovar answers nothing else while its AI works, so ask only one question.
                if method == "POST" and any(
                    name[0] == "POST" and not other.done()
                    for name, (_, other) in self._answers.items()
                ):
                    raise Busy
                answer = self._pool.submit(self._request, method, path, arguments)
                self._answers[key] = (now, answer)
            return self._answers[key][1]

    def fetch(self, method: str, path: str, deadline: float, **arguments: Any) -> Any:
        return wait(self.ask(method, path, **arguments), deadline)
