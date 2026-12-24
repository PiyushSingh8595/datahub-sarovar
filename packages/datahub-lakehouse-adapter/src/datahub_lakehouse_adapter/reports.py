"""The requests DataHub's gateway sends, and the reports its pages accept."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from datahub_lakehouse_adapter.content import Content
from datahub_lakehouse_adapter.values import Row

PAGE_SIZE = 20
MAX_GROUP = 200
MAX_TEXT = 2000

View = Literal[
    "overview",
    "tables",
    "health",
    "files",
    "partitions",
    "snapshots",
    "manifests",
    "storage",
    "queries",
    "users",
    "insights",
    "maintenance",
    "policies",
]
Topic = Literal[
    "health",
    "partitions",
    "snapshots",
    "manifests",
    "storage",
    "queries",
    "users",
    "maintenance",
    "impact",
]
FILTERS = frozenset(
    "search catalog schema domain owner environment workload status minScore maxScore from to".split()
)


class ReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    urn: str | None = None
    offset: int = Field(ge=0)
    limit: Literal[20]
    filters: dict[str, str]
    sort: str | None = None
    descending: bool = False
    scope: Literal["latest", "lastTen"] = "latest"

    @field_validator("filters")
    @classmethod
    def _known(cls, filters: dict[str, str]) -> dict[str, str]:
        """Only known filters that have a value, with dates as YYYY-MM-DD."""
        if not filters.keys() <= FILTERS:
            raise ValueError("unknown filter")
        filters = {key: value.strip() for key, value in filters.items()}
        for key in ("from", "to"):
            if filters.get(key):
                filters[key] = date.fromisoformat(filters[key]).isoformat()
        return {key: value for key, value in filters.items() if value}


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    urn: str
    topic: Topic


class UnknownColumn(ValueError):
    """The page has no such column to sort by."""


# The columns of each page, in datahub-web-react/src/app/lakehouse/metrics.ts.
COLUMNS = {
    "tables": "dataset status score verdict bytes files averageBytes smallFiles smallPercent snapshots manifests configured evaluated message",
    "partitions": "dataset partition partitionHealth files bytes averageBytes minBytes maxBytes smallPercent skew insightIds",
    "snapshots": "dataset snapshots created frequency oldestMs freshnessMs batchThreshold streamThreshold status",
    "manifests": "dataset manifests manifestBytes entries averageEntries warningLimit criticalLimit status",
    "storage": "dataset liveBytes deleteFiles equalityDeletes positionDeletes deleteBytes deletePercent logBytes statistics estimatedOrphans",
    "queries": "queryId state observed latencyMs cpuMs memoryBytes source host errorType errorCode",
    "users": "user queries failed failurePercent cpuMs memoryBytes durationMs averageCpuMs averageMemoryBytes",
    "insights": "dataset finding severity partition condition measured threshold first last explanation remediation",
    "maintenance": "dataset operation requested jobStatus configured eligible lastSuccess before after recommendation",
    "policies": "updated updatedBy version change",
}
# How rows are ordered until the user picks a column, and whether that is descending.
DEFAULT_ORDER = {
    "tables": ("dataset", False),
    "partitions": ("dataset", False),
    "snapshots": ("snapshots", True),
    "manifests": ("manifests", True),
    "storage": ("deletePercent", True),
    "queries": ("observed", True),
    "users": ("queries", True),
    "insights": ("severity", False),
    "maintenance": ("eligible", True),
    "policies": ("updated", True),
}

STATUSES = ("CRITICAL", "WARNING", "RECOVERING", "HEALTHY", "STABLE", "EMPTY")
VERDICTS = ("UNHEALTHY", "WARNING", "HEALTHY", "EMPTY")
RANKS = {
    "status": STATUSES,
    "severity": STATUSES,
    "verdict": VERDICTS,
    "partitionHealth": VERDICTS,
}


def rank(column: str, value: Any) -> Any:
    """What a column sorts by: the worst state first, and text regardless of case."""
    if column in RANKS:
        order = RANKS[column]
        return order.index(value) if value in order else len(order)
    return value.lower() if isinstance(value, str) else value


def _ordered(view: str, rows: list[Row], request: ReadRequest) -> list[Row]:
    column, descending = DEFAULT_ORDER.get(view, ("", False))
    if request.sort is not None:
        if request.sort not in COLUMNS.get(view, "").split():
            raise UnknownColumn(request.sort)
        column, descending = request.sort, request.descending

    def tie(row: Row) -> tuple[str, str]:
        name = row.get("finding") or row.get("queryId") or row.get("user")
        return str(row.get("dataset") or ""), str(name or "")

    rows = sorted(rows, key=tie)
    present = [row for row in rows if row.get(column) is not None]
    missing = [row for row in rows if row.get(column) is None]
    present.sort(key=lambda row: rank(column, row[column]), reverse=descending)
    return present + missing


def _shortened(row: Row) -> Row:
    return {
        key: f"{value[: MAX_TEXT - 1]}…"
        if isinstance(value, str) and len(value) > MAX_TEXT
        else value
        for key, value in row.items()
    }


def _groups(groups: dict[str, list[Row]]) -> dict[str, list[Row]]:
    return {
        name: [_shortened(row) for row in rows[:MAX_GROUP]]
        for name, rows in groups.items()
        if rows
    }


def report(view: str, request: ReadRequest, content: Content) -> Row:
    rows = _ordered(view, content.rows, request)
    page = rows[request.offset : request.offset + PAGE_SIZE]
    return {
        # The gateway compares this with the request, where it is absent for all datasets.
        **({} if request.urn is None else {"urn": request.urn}),
        "summary": _shortened(content.summary),
        "rows": [_shortened(row) for row in page],
        "total": len(rows),
        "collected": content.collected,
        "coverage": content.coverage,
        "charts": _groups(content.charts),
        "evidence": _groups(content.evidence),
        "policies": content.policies,
    }
