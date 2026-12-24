"""The pages about table health: for all tables the caller may see, or for one dataset."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Mapping
from itertools import zip_longest

from datahub_lakehouse_adapter.content import MAX_BARS, Content, bars, largest
from datahub_lakehouse_adapter.reports import STATUSES, rank
from datahub_lakehouse_adapter.tables import MAINTENANCE, UNMEASURED, Limits, Table
from datahub_lakehouse_adapter.values import Number, Row, day, notes, text

TOP = 10


def _average(values: list[Number]) -> int | None:
    return math.floor(sum(values) / len(values) + 0.5) if values else None


def _findings(tables: list[Table]) -> Counter[str]:
    return Counter(finding["finding"] for table in tables for finding in table.findings)


def overview(tables: list[Table], limits: Limits, collected: str | None) -> Content:
    rows = [table.summary() for table in tables if table.measured]
    statuses = Counter(table.status for table in tables)
    findings = _findings(tables)

    def total(key: str) -> Number | None:
        values = [row[key] for row in rows if row[key] is not None]
        return sum(values) if values else None

    def chart(ranked: list[Row], metric: str) -> list[Row]:
        keys = ("dataset", "urn", metric)
        return [{key: row[key] for key in keys} for row in ranked[:TOP]]

    def top(metric: str) -> list[Row]:
        present = [row for row in rows if row[metric]]
        return chart(sorted(present, key=lambda row: -row[metric]), metric)

    low, high = limits["small_ratio_warn"], limits["small_ratio_crit"]
    shares = Counter(
        "Not measured"
        if (share := table.latest["smallPercent"]) is None
        else (share > low) + (share > high)
        for table in tables
    )
    share_names = {
        0: f"Up to {low}% small",
        1: f"{low}-{high}% small",
        2: f"Over {high}% small",
        "Not measured": "Not measured",
    }
    domains: dict[str, list[Number]] = defaultdict(list)
    for table in tables:
        score = table.positive("health_score")
        if table.dataset.domain and score is not None:
            domains[table.dataset.domain].append(score)
    by_domain = [(domain, _average(scores)) for domain, scores in domains.items()]
    stale = Counter(
        "Streaming tables" if table.streaming else "Batch tables"
        for table in tables
        for finding in table.findings
        if finding["finding"] == "Stale Table"
    )
    troubled = [
        row
        for row in rows
        if row["score"] and row["status"] in ("CRITICAL", "WARNING", "RECOVERING")
    ]
    return Content(
        summary={
            "monitored": len(tables),
            **{status.lower(): statuses[status] for status in STATUSES[:5]},
            "incomplete": sum(
                count for status, count in statuses.items() if status not in STATUSES
            ),
            "averageScore": _average([row["score"] for row in rows if row["score"]]),
            "bytes": total("bytes"),
            "files": total("files"),
            "estimatedSmallFiles": total("smallFiles"),
            "insights": findings.total(),
            "collected": collected,
        },
        charts={
            "distribution": bars(
                sorted(statuses.items(), key=lambda item: rank("status", item[0])),
                "count",
            ),
            "problem": chart(sorted(troubled, key=lambda row: row["score"]), "score"),
            "largest": top("bytes"),
            "small": bars(
                ((name, shares[key]) for key, name in share_names.items()), "count"
            ),
            "snapshotGrowth": top("snapshots"),
            "manifestGrowth": top("manifests"),
            "stale": bars(stale.most_common(), "count"),
            "domains": bars(
                sorted(by_domain, key=lambda item: item[1] or 0)[:MAX_BARS],
                "averageScore",
            ),
            "maintenance": bars(
                Counter(
                    MAINTENANCE[fix] for table in tables for fix in table.fixes
                ).most_common(),
                "count",
            ),
            "catalogs": bars(
                largest((table.name.partition(".")[0], 1) for table in tables), "count"
            ),
            "findings": bars(findings.most_common(), "count"),
        },
        coverage="Small files are counted in the latest partition of each table",
    )


def listing(
    action: str, tables: list[Table], limits: Limits, scope: str, search: str = ""
) -> Content:
    """The rows of a page, with the counters Sarovar shows above them as coverage."""
    findings = _findings(tables)

    def above(key: str, limit: Number) -> int:
        return sum((table.number(key) or 0) > limit for table in tables)

    count = f"{len(tables)} tables"
    if action == "tables":
        configured = sum(table.compacted for table in tables)
        return Content(
            rows=[table.summary() for table in tables],
            coverage=notes(count, f"compaction configured on {configured}"),
        )
    if action == "partitions":
        return partitions(tables, scope)
    if action == "snapshots":
        return Content(
            rows=[table.snapshots() for table in tables],
            coverage=notes(
                f"{above('snapshot_count', 0)} tables with snapshots",
                f"{findings['IN-07 Snapshot Accumulation']} above the warning limit",
                f"{findings['Stale Table']} stale",
            ),
        )
    if action == "manifests":
        critical = above("manifest_count", limits["manifest_crit"])
        warning = above("manifest_count", limits["manifest_warn"]) - critical
        return Content(
            rows=[table.manifests() for table in tables],
            coverage=notes(
                f"{above('manifest_count', 0)} tables with manifests",
                f"{critical} critical",
                f"{warning} warning",
            ),
        )
    if action == "storage":
        return Content(
            rows=[table.storage() for table in tables],
            coverage=notes(
                count,
                f"{findings['IN-08 High Delete Ratio']} with a high delete ratio",
                f"{findings['Large Metadata Log']} with a large metadata log",
                f"{findings['IN-10 Partition Skew']} skewed",
            ),
        )
    if action == "insights":
        return _insights(tables, search.lower())
    rows = [table.maintenance() for table in tables]
    needed = [
        row
        for row in rows
        if row["configured"] or row["eligible"] or row["recommendation"]
    ]
    return Content(
        rows=needed,
        coverage=notes(
            f"{len(needed)} of {count} have compaction configured or need maintenance",
            "Sarovar does not record maintenance jobs",
        ),
    )


def partitions(tables: list[Table], scope: str) -> Content:
    if scope == "latest":
        return Content(
            rows=[row for table in tables for row in table.latest_partition()],
            coverage="Latest partition of each table",
        )
    found = [table.recent_partitions() for table in tables if table.measured]
    unreadable, absent = found.count(None), found.count([])
    return Content(
        rows=[row for rows in found for row in rows or ()],
        coverage=notes(
            "Last ten partitions of each table",
            f"Sarovar has none for {absent} tables" if absent else None,
            f"unreadable for {unreadable} tables" if unreadable else None,
        ),
    )


def _insights(tables: list[Table], search: str) -> Content:
    """`search` finds a table or a finding here, because charts link to findings by name."""
    rows = [
        finding
        for table in tables
        for finding in table.findings
        if search in table.name.lower() or search in finding["finding"].lower()
    ]
    statuses = Counter(table.status for table in tables)
    # Sarovar's page has a rule for this, but its collector doesn't store what the rule needs.
    unmeasured = tables and not any("orphan_pct" in table.record for table in tables)
    return Content(
        rows=rows,
        coverage=notes(
            f"{len(rows)} findings across {len(tables)} tables",
            *(
                f"{statuses[status]} {status.lower()}"
                for status in ("CRITICAL", "WARNING", "STABLE")
            ),
            "Sarovar does not measure orphan files" if unmeasured else None,
        ),
    )


def health(table: Table, history: list[Row] | None) -> Content:
    """`history` is None if Sarovar could not provide it."""
    record, row = table.record, table.summary()
    names = {
        "File layout": "health",
        "Delete files": "delete_health",
        "Snapshots and metadata": "snapshot_health",
    }
    days = [(day(item["date"]), text(item["health"])) for item in history or ()]
    return Content(
        summary={
            **{
                key: row[key]
                for key in ("verdict", "status", "score", "message", "evaluated")
            },
            "previous": text(record.get("previous_health")),
            "insightIds": table.insight_ids,
            "catalog": text(record.get("catalog_name")),
            "schema": text(record.get("schema_name")),
        },
        evidence={
            "rules": table.rules(),
            "dimensions": [
                {"dimension": name, "explanation": f"Sarovar's verdict: {verdict}"}
                for name, key in names.items()
                if (verdict := text(record.get(key))) not in (None, "N/A")
            ],
            "insights": table.findings,
            "transitions": [
                {"observed": date, "verdict": verdict, "previous": previous}
                for (date, verdict), (_, previous) in zip_longest(
                    days, days[1:], fillvalue=(None, None)
                )
            ],
        },
        coverage=None if history else "The 7-day history is unavailable",
    )


def dataset(
    action: str, table: Table, scope: str, filters: Mapping[str, str]
) -> Content:
    """One table's page. Its search and status filters apply to the rows."""
    if action == "files":
        return Content(
            summary=table.layout(),
            coverage="Totals cover the whole table, and file sizes and small files "
            "its latest partition",
        )
    if action == "partitions":
        content = partitions([table], scope)
    else:
        rows = {
            "snapshots": table.snapshots,
            "manifests": table.manifests,
            "storage": table.storage,
            "maintenance": table.maintenance,
        }
        row = rows[action]()
        content = Content(summary=row, rows=[row])
    content.rows = filtered(content.rows, filters)
    return content


def filtered(rows: list[Row], filters: Mapping[str, str]) -> list[Row]:
    search = filters.get("search", "").lower()
    status = filters.get("status", "").upper()

    def has_text(row: Row) -> bool:
        return any(
            search in value.lower()
            for key, value in row.items()
            if key != "urn" and isinstance(value, str)
        )

    def has_status(row: Row) -> bool:
        found = row.get("status") or row.get("partitionHealth") or row.get("state")
        return found == status or (status == "INCOMPLETE" and found in UNMEASURED)

    return [
        row
        for row in rows
        if (not search or has_text(row)) and (not status or has_status(row))
    ]
