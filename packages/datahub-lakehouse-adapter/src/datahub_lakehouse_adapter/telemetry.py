"""Sarovar's query and user telemetry, which it reports for one table at a time."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Set
from typing import Any

from datahub_lakehouse_adapter.content import Content, Outage, bars, largest
from datahub_lakehouse_adapter.values import (
    Row,
    notes,
    number,
    positive,
    text,
    timestamp,
)


def _by(items: list[Row], name: str, value: str) -> list[Row]:
    return bars(
        largest((str(item[name]), number(item[value])) for item in items), "queries"
    )


def _partners(partners: list[Row], hidden: Set[str]) -> list[Row]:
    """Tables in the same queries, without the names of those the caller may not see."""
    counts: Counter[str] = Counter()
    for partner in partners:
        name = str(partner["table_name"])
        shown = "Other tables" if name.lower() in hidden else name
        counts[shown] += int(number(partner["count"]) or 0)
    return bars(largest(counts.items()), "queries")


def queries(metrics: Mapping[str, Any], hidden: Set[str] = frozenset()) -> Content:
    """`hidden` has the lower-case names of tables that the caller may not see."""
    if metrics.get("error"):
        raise Outage("Sarovar could not read this table's query history")
    total, notice = number(metrics.get("total")), text(metrics.get("notice"))
    if not total:
        # Sarovar explains a table without queries in `notice`. If all its lookups failed, it
        # returns the same zeros without one.
        if notice is None:
            raise Outage("Sarovar could not read this table's query history")
        if "None to None" in notice:
            return Content(
                coverage="Sarovar found no query history for this table. It reports a failed "
                "lookup the same way, so this is not proof of zero queries"
            )
        return Content(
            summary={"queries": 0, "succeeded": 0, "failed": 0},
            coverage="No query used this table in this period",
        )

    trend = metrics["trend"]
    counted = sum(day["queries"] for day in trend)
    complete = abs(counted - total) <= max(2, total * 0.02)
    finished = sum(day["queries"] for day in trend if day["state"] == "FINISHED")
    # A failed lookup leaves zeros. Real queries always have some latency and resource use.
    resources, latency = metrics["resources"], metrics["latency"]
    if not any(resources.values()) and not metrics["top_mem_queries"]:
        resources = {}
    if not any(bucket["count"] for bucket in metrics["latency_dist"]):
        latency = {}
    phase = metrics["phase"] if any(metrics["phase"].values()) else {}
    summary = {
        "queries": total,
        "succeeded": finished if complete else None,
        "failed": number(metrics["failed"]),
        "failurePercent": number(metrics["failure_rate"]),
        "peakHourly": positive(metrics["max_concurrent"]),
        "p50Ms": number(latency.get("p50")),
        "p90Ms": number(latency.get("p90")),
        "p99Ms": number(latency.get("p99")),
        "durationMs": number(latency.get("avg")),
        "cpuMs": number(resources.get("cpu_total")),
        "memoryBytes": number(resources.get("peak_mem_max")),
        "inputBytes": number(resources.get("input_bytes")),
        "outputBytes": number(resources.get("output_bytes")),
        "inputRows": number(resources.get("input_rows")),
        "outputRows": number(resources.get("output_rows")),
        "queueMs": number(phase.get("queued")),
        "analysisMs": number(phase.get("analysis")),
        "planningMs": number(phase.get("planning")),
        "executionMs": number(phase.get("execution")),
        "wallMs": positive(metrics["total_compute_ms"]),
        "averageQueueMs": number(metrics["avg_queue_wait_ms"]) if phase else None,
    }

    # Each list has other measurements of the same queries, so combine them by query ID.
    known: dict[str, Row] = {}
    for query in metrics["slowest"]:
        known.setdefault(query["query_id"], {}).update(
            latencyMs=number(query["elapsed_ms"]), observed=timestamp(query["created"])
        )
    for query in metrics["top_mem_queries"]:
        known.setdefault(query["query_id"], {}).update(
            cpuMs=number(query["cpu_ms"]),
            memoryBytes=number(query["peak_mem"]),
            observed=timestamp(query["created"]),
        )

    def row(query: Row, **values: Any) -> Row:
        identifier = query["query_id"]
        return {"queryId": identifier, **known.get(identifier, {}), **values}

    recent = [
        row(
            query,
            observed=timestamp(query["created"]),
            latencyMs=positive(query["duration_ms"]),
            state=text(query["state"]),
            errorType=text(query["error"])
            or ("FAILED" if query["state"] == "FAILED" else None),
        )
        for query in metrics["recent"]
    ]

    def reason(error: Row) -> str:
        return notes(text(error["error_type"]), text(error["error_code"])) or "Unknown"

    daily: Counter[str] = Counter()
    for day in trend:
        daily[day["day"]] += day["queries"]
    hours = ((f"{hour['hour']:02d}:00", hour["queries"]) for hour in metrics["hourly"])
    buckets = ((item["bucket"], item["count"]) for item in metrics["latency_dist"])
    failures = ((day["day"], day["failed"]) for day in metrics["failure_trend"])
    errors = (
        (reason(error), number(error["count"])) for error in metrics["failure_reasons"]
    )
    charts = {
        "daily": bars(sorted(daily.items()), "queries"),
        "failures": bars(failures, "failed"),
        "hourly": bars(hours, "queries"),
        "buckets": bars(buckets, "queries") if latency else [],
        "errors": bars(largest(errors), "count"),
        "coaccess": _partners(metrics["join_partners"], hidden),
        "sources": _by(metrics["by_source"], "source", "queries"),
        "hosts": _by(metrics["by_host"], "host", "queries"),
    }
    missing = [
        name
        for name, found in (
            ("daily volume", complete),
            ("latency", latency),
            ("resource use", resources),
        )
        if not found
    ]
    return Content(
        summary=summary,
        rows=recent,
        charts=charts,
        evidence={
            "slowest": [row(query) for query in metrics["slowest"]],
            "highestMemory": [row(query) for query in metrics["top_mem_queries"]],
        },
        coverage=f"Sarovar did not return {', '.join(missing)}" if missing else None,
    )


def users(metrics: Mapping[str, Any], query_metrics: Mapping[str, Any]) -> Content:
    """`query_metrics` of the same table tell a table without users from a failed lookup."""
    if metrics.get("error"):
        raise Outage("Sarovar could not read this table's user history")
    if not any(metrics.values()):
        if number(query_metrics.get("total")):
            raise Outage("Sarovar could not read this table's user history")
        return Content(coverage=queries(query_metrics).coverage)

    rows: dict[str, Row] = {}
    for user in metrics["top_users"]:
        total, failed = number(user["queries"]) or 0, number(user["failed"]) or 0
        rows.setdefault(user["user"], {}).update(
            queries=total,
            failed=failed,
            failurePercent=round(failed * 100 / total, 1) if total else None,
        )
    for user in metrics["failure_rate"]:
        rows.setdefault(user["user"], {}).update(
            queries=number(user["total"]),
            failed=number(user["failed"]),
            failurePercent=number(user["failure_pct"]),
        )
    for user in metrics["top_users_cpu"]:
        rows.setdefault(user["user"], {}).update(
            cpuMs=number(user["cpu_total"]), averageCpuMs=number(user["cpu_avg"])
        )
    for user in metrics["top_users_mem"]:
        rows.setdefault(user["user"], {}).update(
            memoryBytes=number(user["peak_mem_max"]),
            averageMemoryBytes=number(user["peak_mem_avg"]),
        )

    def chart(source: str, value: str, metric: str) -> list[Row]:
        return bars(
            ((user["user"], number(user[value])) for user in metrics[source]), metric
        )

    missing = [
        name
        for name, source in (
            ("CPU", "top_users_cpu"),
            ("memory", "top_users_mem"),
            ("client", "sources"),
        )
        if not metrics[source]
    ]
    return Content(
        rows=[{"user": name, **row} for name, row in rows.items()],
        charts={
            "topUsers": chart("top_users", "queries", "queries"),
            "cpu": chart("top_users_cpu", "cpu_total", "cpuMs"),
            "memory": chart("top_users_mem", "peak_mem_max", "memoryBytes"),
            "clients": _by(metrics["sources"], "source", "queries"),
        },
        coverage=notes(
            "Up to 10 users per measure, not a complete user list",
            f"Sarovar did not return {', '.join(missing)} data" if missing else None,
        ),
    )
