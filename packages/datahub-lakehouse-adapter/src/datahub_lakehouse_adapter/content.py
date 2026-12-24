"""What a page shows, before it is sorted and cut into pages."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from datahub_lakehouse_adapter.values import Number, Row

MAX_BARS = 50


class Missing(Exception):
    """There is nothing to show. The message tells the user why."""


class Outage(Missing):
    """Sarovar did not provide this data."""


class Busy(Exception):
    """Sarovar is still working on the answer, which a retry can pick up."""


@dataclass
class Content:
    summary: Row = field(default_factory=dict)
    rows: list[Row] = field(default_factory=list)
    charts: dict[str, list[Row]] = field(default_factory=dict)
    evidence: dict[str, list[Row]] = field(default_factory=dict)
    policies: list[Row] = field(default_factory=list)
    coverage: str | None = None
    collected: str | None = None


def bars(pairs: Iterable[tuple[Any, Any]], metric: str) -> list[Row]:
    return [{"label": str(label), metric: value} for label, value in pairs]


def largest(items: Iterable[tuple[str, Number | None]]) -> list[tuple[str, Number]]:
    """The largest totals per label, with the rest added up in one last bar."""
    totals: Counter[str] = Counter()
    for label, value in items:
        totals[label] += value or 0  # type: ignore[assignment]
    ranked: list[tuple[str, Number]] = [*totals.most_common()]
    if len(ranked) <= MAX_BARS:
        return ranked
    kept, rest = ranked[: MAX_BARS - 1], ranked[MAX_BARS - 1 :]
    return [*kept, (f"Other ({len(rest)})", sum(value for _, value in rest))]
