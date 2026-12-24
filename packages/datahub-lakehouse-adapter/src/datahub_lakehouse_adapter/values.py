"""Conversions from Sarovar's JSON values to the units and formats DataHub expects."""

from __future__ import annotations

import re
from datetime import datetime, timezone, tzinfo
from typing import Any

MB, GB = 1024**2, 1024**3
HOUR_MS, DAY_MS = 3_600_000, 86_400_000

Number = int | float
Row = dict[str, Any]


def number(value: Any) -> Number | None:
    """A measurement. Sarovar measures nothing below 0, so a negative value means "missing"."""
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not 0 <= result <= 1e18:  # also rejects NaN and infinity
        return None
    return int(result) if result.is_integer() else result


def positive(value: Any) -> Number | None:
    """A measurement for which a stored 0 can only mean "not measured"."""
    return number(value) or None


def scaled(value: Any, factor: int) -> int | None:
    result = number(value)
    return None if result is None else round(result * factor)


def text(value: Any) -> str | None:
    result = "" if value is None else str(value).strip()
    return None if result in ("", "None", "NULL", "NaT") else result


def timestamp(value: Any, zone: tzinfo | None = timezone.utc) -> str | None:
    """ISO 8601 in UTC. A time without an offset is in `zone`, or in this computer's if None."""
    source = text(value)
    if source is None:
        return None
    try:
        # Python reads at most microseconds, and ClickHouse can return nanoseconds.
        parsed = datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", source))
    except ValueError:
        return None
    if parsed.tzinfo is None and zone is not None:
        parsed = parsed.replace(tzinfo=zone)
    if parsed.year <= 1970:  # ClickHouse's default for a missing time
        return None
    parsed = parsed.astimezone(timezone.utc)
    return parsed.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def day(value: Any) -> str | None:
    """Midnight without an offset, so that browsers in every time zone show the same date."""
    date = (text(value) or "")[:10]
    return f"{date}T00:00:00" if re.fullmatch(r"\d{4}-\d\d-\d\d", date) else None


def shown(value: Number | None, unit: str = "") -> str | None:
    return None if value is None else f"{round(value, 1):,}{unit}"


def notes(*parts: str | None) -> str | None:
    return " · ".join(part for part in parts if part) or None
