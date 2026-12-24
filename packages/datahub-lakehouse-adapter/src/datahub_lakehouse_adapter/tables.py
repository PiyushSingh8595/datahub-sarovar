"""Sarovar's table health records as rows for DataHub's Lakehouse Operations pages."""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import tzinfo
from functools import cached_property
from typing import Any

from datahub_lakehouse_adapter.values import (
    DAY_MS,
    GB,
    HOUR_MS,
    MB,
    Number,
    Row,
    number,
    positive,
    scaled,
    shown,
    text,
    timestamp,
)

Limits = Mapping[str, Number]

# Sarovar stores 0 for whatever it could not measure, so these tables have no measurements.
UNMEASURED = frozenset({"SKIPPED", "ERROR", "UNKNOWN"})

# How each rule appears in `issues`. An H rule named there passed and a U rule named there fired.
RULE_MARKS = {
    "H1": ("h1:", "≤3 files"),
    "H2": ("h2:", "total<", "<512mb"),
    "H3": ("h3:", "<2 small"),
    "H4": ("h4:", "avg≥"),
    "U1": ("u1:", ">75% small"),
    "U2": ("u2:", "avg<256"),
}

# What the collector's insight IDs mean. Sarovar's Insights page, and so `findings`, uses some of
# the same numbers for other conditions, so DataHub shows these as words only.
INSIGHTS = {
    "IN-01": "Small-file explosion",
    "IN-02": "Files shrinking",
    "IN-03": "Partition skew",
    "IN-05": "Manifest sprawl",
    "IN-06": "Snapshot backlog",
    "IN-07": "Metadata file bloat",
    "IN-08": "Delete-file buildup",
    "IN-10": "Stale table",
    "IN-16": "Estimated orphan files",
}

COMPACT = "Run compaction."
COMPACT_MANIFESTS = "Compact manifests."
EXPIRE_SNAPSHOTS = "Consider running snapshot expiry."
REWRITE_DELETES = "Consider a rewrite to clean up delete files."
MAINTENANCE = {
    COMPACT: "Compaction",
    COMPACT_MANIFESTS: "Manifest compaction",
    EXPIRE_SNAPSHOTS: "Snapshot expiry",
    REWRITE_DELETES: "Delete-file rewrite",
}

# The collector lists and counts at most this many partitions.
PARTITIONS = 10

WORKLOADS = {"stream": True, "streaming": True, "batch": False}


@dataclass(frozen=True)
class Dataset:
    """A DataHub dataset the caller may see. Owners are lower-case names and URNs."""

    urn: str
    domain: str | None = None
    domain_urn: str | None = None
    owners: frozenset[str] = frozenset()


def evaluated(record: Mapping[str, Any], zone: tzinfo | None) -> str | None:
    """When the collector checked the table.

    `checked_at` has no offset and depends on the time zones of the collector and its database.
    The run ID has the same time as the collector's clock showed it.
    """
    clock = re.fullmatch(r"health_(\d{8})_(\d{6})", text(record.get("run_id")) or "")
    source = f"{clock[1]}T{clock[2]}" if clock else record.get("checked_at")
    return timestamp(source, zone)


class Table:
    """One table of Sarovar's latest health run."""

    def __init__(
        self,
        record: Mapping[str, Any],
        dataset: Dataset,
        limits: Limits,
        streaming: bool,
        zone: tzinfo | None = None,
    ) -> None:
        self.record = record
        self.dataset = dataset
        self.limits = limits
        self.streaming = streaming
        self.name: str = record["full_table_name"]
        self.identity: Row = {"dataset": self.name, "urn": dataset.urn}
        status = text(record.get("status"))
        self.status = status or "UNKNOWN"
        self.verdict = text(record.get("health"))
        self.measured = self.verdict is not None and not (
            {self.verdict, status} & UNMEASURED
        )
        self.evaluated = evaluated(record, zone)
        message = text(record.get("health_message")) or text(record.get("issues"))
        self.message = text(re.sub(r"^\[[^\]]*\]( ·)?", "", message or ""))
        self.compacted = record.get("compaction_status") == "Yes"
        self.target = positive(record.get("target_mb")) or limits["target_mb"]

    def number(self, key: str) -> Number | None:
        return number(self.record.get(key)) if self.measured else None

    def positive(self, key: str) -> Number | None:
        return self.number(key) or None

    def scaled(self, key: str, factor: int) -> int | None:
        return scaled(self.number(key), factor)

    @cached_property
    def bytes(self) -> int | None:
        """Sarovar rounds the total in GB and the average in MB to one digit: use the better one."""
        files = self.number("data_files")
        total, average = self.number("data_total_gb"), self.number("data_avg_mb")
        if files and average and average > (total or 0):
            return round(files * average * MB)
        return None if files and not total else scaled(total, GB)

    @cached_property
    def latest(self) -> Row:
        """The latest partition's files. Sarovar's rules judge only this partition."""
        files, average = self.positive("latest_n_files"), self.number("latest_avg_mb")
        if files is None:
            keys = "files bytes averageBytes minBytes maxBytes smallFiles smallPercent"
            return dict.fromkeys(keys.split())
        return {
            "files": files,
            "bytes": round(files * average * MB) if average else None,
            "averageBytes": self.scaled("latest_avg_mb", MB) or None,
            "minBytes": self.scaled("latest_min_mb", MB),
            "maxBytes": self.scaled("latest_max_mb", MB) or None,
            "smallFiles": self.number("latest_small_files"),
            "smallPercent": self.number("latest_pct_small"),
        }

    # Rows

    def summary(self) -> Row:
        return {
            **self.identity,
            "status": self.status,
            "verdict": self.verdict,
            "score": self.positive("health_score"),
            "bytes": self.bytes,
            "files": self.number("data_files"),
            "averageBytes": self.scaled("data_avg_mb", MB) or None,
            "smallFiles": self.latest["smallFiles"],
            "smallPercent": self.latest["smallPercent"],
            "snapshots": self.number("snapshot_count"),
            "manifests": self.number("manifest_count"),
            "configured": self.compacted,
            "evaluated": self.evaluated,
            "message": self.message,
        }

    def layout(self) -> Row:
        """Totals of the whole table, with file size limits of its latest partition."""
        count = self.number("partition_count")
        return {
            **self.identity,
            "files": self.number("data_files"),
            "bytes": self.bytes,
            "averageBytes": self.scaled("data_avg_mb", MB) or None,
            "minBytes": self.latest["minBytes"],
            "maxBytes": self.latest["maxBytes"],
            "smallFiles": self.latest["smallFiles"],
            "smallPercent": self.latest["smallPercent"],
            "targetBytes": round(self.target * MB),
            "partitions": count if count and count < PARTITIONS else None,
            "skew": self.positive("partition_skew"),
            "maxFiles": self.positive("files_per_partition_max"),
        }

    def snapshots(self) -> Row:
        count = self.number("snapshot_count")
        limits = self.limits
        return {
            **self.identity,
            "snapshots": count,
            "created": self.positive("snapshots_24h"),
            "frequency": self.positive("commits_per_hour"),
            "oldestMs": self.scaled("oldest_snapshot_age_days", DAY_MS)
            if count
            else None,
            "freshnessMs": self.scaled("freshness_hours", HOUR_MS) if count else None,
            "batchThreshold": f"{limits['snapshot_warn_batch']} / {limits['snapshot_crit_batch']}",
            "streamThreshold": f"{limits['snapshot_warn_stream']} / {limits['snapshot_crit_stream']}",
            "status": self.status,
        }

    def manifests(self) -> Row:
        return {
            **self.identity,
            "manifests": self.number("manifest_count"),
            "manifestBytes": self.scaled("manifest_total_size_mb", MB) or None,
            "entries": self.positive("manifest_entry_count"),
            "averageEntries": self.positive("manifest_avg_entries"),
            "warningLimit": self.limits["manifest_warn"],
            "criticalLimit": self.limits["manifest_crit"],
            "status": self.status,
        }

    def storage(self) -> Row:
        equality = self.number("eq_delete_files")
        position = self.number("pos_delete_files")
        files = self.number("delete_files")
        return {
            **self.identity,
            "liveBytes": self.bytes,
            "deleteFiles": files or (equality or 0) + (position or 0)
            if self.measured
            else None,
            "equalityDeletes": equality,
            "positionDeletes": position,
            "deleteBytes": self.scaled("delete_total_mb", MB) or None,
            "deletePercent": self.number("delete_ratio"),
            "logBytes": self.scaled("metadata_log_size_mb", MB) or None,
            "statistics": self.positive("statistics_files"),
            "estimatedOrphans": self.positive("orphan_files_estimated"),
        }

    def maintenance(self) -> Row:
        return {
            **self.identity,
            "operation": "Compaction",
            "configured": self.compacted,
            "eligible": self.eligible,
            "recommendation": " ".join(self.fixes) or None,
        }

    def latest_partition(self) -> list[Row]:
        name = text(self.record.get("latest_partition"))
        if not self.measured or (name is None and self.latest["files"] is None):
            return []
        row = {key: value for key, value in self.latest.items() if key != "smallFiles"}
        return [
            {
                **self.identity,
                "partition": name,
                "partitionHealth": self.verdict,
                **row,
                "skew": self.positive("partition_skew"),
                "insightIds": self.insight_ids,
            }
        ]

    def recent_partitions(self) -> list[Row] | None:
        """The last partitions, or None if Sarovar's list cannot be read."""
        items = _parse_list(self.record.get("last_10_partitions"))
        if items is None:
            return None
        rows = []
        for item in items[:PARTITIONS]:
            if not isinstance(item, dict):
                rows.append({**self.identity, "partition": _label(item)})
                continue
            files, average = number(item.get("n_files")), positive(item.get("avg_mb"))
            rows.append(
                {
                    **self.identity,
                    "partition": _label(item.get("partition") or item),
                    "partitionHealth": text(item.get("health")),
                    "files": files,
                    "bytes": round(files * average * MB) if files and average else None,
                    "averageBytes": scaled(average, MB),
                    "minBytes": scaled(item.get("min_mb"), MB),
                    "maxBytes": scaled(item.get("max_mb"), MB) or None,
                    "smallPercent": number(item.get("pct_small")),
                }
            )
        return rows

    # Rules and findings

    @cached_property
    def insight_ids(self) -> str | None:
        """What the collector noticed, in words."""
        found = re.findall(r"IN-\d+", text(self.record.get("insight_ids")) or "")
        return ", ".join(INSIGHTS.get(name, name) for name in found) or None

    @cached_property
    def reported_rules(self) -> set[str]:
        issues = str(self.record.get("issues") or "").lower().split(" | ")
        return {
            rule
            for rule, marks in RULE_MARKS.items()
            if any(mark in issue for issue in issues for mark in marks)
        }

    @cached_property
    def eligible(self) -> bool | None:
        """Whether the rules call for compaction: both U rules fired and no H rule passed."""
        return None if self.latest["files"] is None else self.verdict == "UNHEALTHY"

    @cached_property
    def fixes(self) -> list[str]:
        suggested = {finding["remediation"] for finding in self.findings}
        if self.eligible:
            suggested.add(COMPACT)
        return [fix for fix in MAINTENANCE if fix in suggested]

    def rules(self) -> list[Row]:
        target, latest = self.target, self.latest
        size = None if latest["bytes"] is None else latest["bytes"] / MB
        average = (
            None if latest["averageBytes"] is None else latest["averageBytes"] / MB
        )
        healthy = target * self.limits["healthy_avg_pct"]
        rows = [
            (
                "H1",
                "At most 3 files in the partition",
                "<= 3 files",
                shown(latest["files"], " files"),
                "Compaction needs at least 2 small files to merge.",
            ),
            (
                "H2",
                "Partition smaller than the target file size",
                f"< {target:g} MB",
                shown(size, " MB"),
                "There is not enough data to fill one target-size file.",
            ),
            (
                "H3",
                "Fewer than 2 small files",
                "< 2 small files",
                shown(latest["smallFiles"], " small files"),
                "A single small file has nothing to merge with.",
            ),
            (
                "H4",
                "Average file size at least 75% of target",
                f">= {healthy:g} MB",
                shown(average, " MB"),
                "The partition is already compact.",
            ),
            (
                "U1",
                "More than 75% of files are small",
                "> 75%",
                shown(latest["smallPercent"], "%"),
                "Most files are fragmented. Compaction is needed if U2 fires too.",
            ),
            (
                "U2",
                "Average file size below the warning limit",
                f"< {self.limits['avg_file_warn_mb']:g} MB",
                shown(average, " MB"),
                "Files are too small overall. Compaction is needed if U1 fires too.",
            ),
        ]
        reported = self.reported_rules
        passed = any(rule[0] == "H" for rule in reported)
        return [
            {
                "rule": rule,
                "description": description,
                "threshold": threshold,
                "measured": measured,
                "result": "Not reported"
                if rule not in reported
                else "PASSED"
                if rule[0] == "H"
                else "TRIGGERED",
                "suppressed": rule in reported and passed if rule[0] == "U" else None,
                "explanation": explanation,
            }
            for rule, description, threshold, measured, explanation in rows
        ]

    @cached_property
    def findings(self) -> list[Row]:
        """The conditions on Sarovar's Insights and Hygiene pages, with the same limits."""
        limits = self.limits
        found: list[Row] = []

        def add(
            finding: str,
            severity: str,
            condition: str,
            measured: str | None,
            threshold: str,
            explanation: str | None = None,
            remediation: str | None = None,
            partition: str | None = None,
        ) -> None:
            found.append(
                {
                    **self.identity,
                    "finding": finding,
                    "severity": severity,
                    "partition": partition,
                    "condition": condition,
                    "measured": measured,
                    "threshold": threshold,
                    "first": None,  # Sarovar doesn't record when a condition began
                    "last": self.evaluated,
                    "explanation": explanation,
                    "remediation": remediation,
                }
            )

        def above(
            finding: str,
            value: Number | None,
            warning: Number,
            critical: Number,
            unit: str,
            condition: str,
            remediation: str | None,
            explanation: str | None = None,
            partition: str | None = None,
        ) -> None:
            if value is not None and value > warning:
                add(
                    finding,
                    "CRITICAL" if value > critical else "WARNING",
                    condition,
                    shown(value, unit),
                    f"Warning > {warning:g}{unit} · Critical > {critical:g}{unit}",
                    explanation,
                    remediation,
                    partition,
                )

        if self.status == "CRITICAL":
            add(
                "IN-02 Critical Status",
                "CRITICAL",
                "Unified status is CRITICAL",
                self.status,
                "Status = CRITICAL",
                text(self.record.get("issues")) or "Unhealthy today or extreme counts.",
                "Review the rule evaluation and the other findings for this table.",
            )
        latest = self.latest
        small = f"{latest['smallFiles']} of {latest['files']} files are small."
        if not self.eligible:
            small += " Sarovar's rules do not call for compaction."
        above(
            "IN-01 Small File Problem",
            latest["smallPercent"],
            limits["small_ratio_warn"],
            limits["small_ratio_crit"],
            "%",
            "Share of small files in the latest partition",
            COMPACT if self.eligible else None,
            small,
            text(self.record.get("latest_partition")),
        )
        score = self.positive("health_score")
        if score is not None and score < 50:
            add(
                "IN-05 Low Health Score",
                "CRITICAL" if score < 25 else "WARNING",
                "Health score below 50",
                shown(score),
                "Warning < 50 · Critical < 25",
                self.message,
                "Review the rule evaluation.",
            )
        above(
            "IN-06 Excessive Manifests",
            self.number("manifest_count"),
            limits["manifest_warn"],
            limits["manifest_crit"],
            "",
            "Manifest count",
            COMPACT_MANIFESTS,
        )
        workload = "stream" if self.streaming else "batch"
        above(
            "IN-07 Snapshot Accumulation",
            self.number("snapshot_count"),
            limits[f"snapshot_warn_{workload}"],
            limits[f"snapshot_crit_{workload}"],
            "",
            f"Snapshot count ({workload} table)",
            EXPIRE_SNAPSHOTS,
        )
        above(
            "IN-08 High Delete Ratio",
            self.number("delete_ratio"),
            limits["delete_ratio_warn"],
            limits["delete_ratio_crit"],
            "%",
            "Delete file ratio",
            REWRITE_DELETES,
        )
        above(
            "IN-10 Partition Skew",
            self.number("partition_skew"),
            limits["partition_skew_warn"],
            limits["partition_skew_crit"],
            "x",
            "Largest partition compared with the median",
            "Review the partition layout.",
        )
        above(
            "IN-16 Orphan Files",
            self.number("orphan_pct"),
            limits["orphan_pct_warn"],
            limits["orphan_pct_crit"],
            "%",
            "Orphan file ratio",
            None,
        )
        size = self.number("data_total_gb") or 0
        if self.record.get("table_type") == "unpartitioned" and size > 1:
            add(
                "IN-03 Unpartitioned Table",
                "WARNING",
                "Unpartitioned and larger than 1 GB",
                shown(size, " GB"),
                "> 1 GB",
                remediation="Consider adding partition columns.",
            )
        cadence = 1 if self.streaming else 24
        above(
            "Stale Table",
            self.number("freshness_hours") if self.number("snapshot_count") else None,
            limits["freshness_warn_ratio"] * cadence,
            limits["freshness_crit_ratio"] * cadence,
            " h",
            f"Hours since the last commit ({workload} table, expected every {cadence} h)",
            "Check the pipeline that writes this table.",
        )
        above(
            "Large Metadata Log",
            self.number("metadata_log_size_mb"),
            limits["metadata_warn_mb"],
            limits["metadata_crit_mb"],
            " MB",
            "Metadata log size",
            EXPIRE_SNAPSHOTS,
        )
        return found

    # Filters

    def matches(self, filters: Mapping[str, str], environment: str) -> bool:
        """Whether the table passes every filter. An unknown filter value matches nothing."""
        wanted = {key: value.lower() for key, value in filters.items()}
        catalog, _, rest = self.name.lower().partition(".")
        schema = rest.rpartition(".")[0]
        score = self.positive("health_score")
        low, high = number(wanted.get("minScore")), number(wanted.get("maxScore"))
        run = str(self.record.get("check_date") or "")[:10]
        status = wanted.get("status", "").upper()
        checks = {
            "search": lambda value: value in self.name.lower(),
            "catalog": lambda value: value == catalog,
            "schema": lambda value: value in (schema, f"{catalog}.{schema}"),
            "domain": lambda value: (
                value in _lowered(self.dataset.domain, self.dataset.domain_urn)
            ),
            "owner": lambda value: value in self.dataset.owners,
            "environment": lambda value: value == environment.lower(),
            "workload": lambda value: WORKLOADS.get(value) == self.streaming,
            "status": lambda _: (
                status == self.status
                or (status == "INCOMPLETE" and self.status in UNMEASURED)
                or status == self.record.get("data_health") == "EMPTY"
            ),
            "minScore": lambda _: (
                score is not None and low is not None and score >= low
            ),
            "maxScore": lambda _: (
                score is not None and high is not None and score <= high
            ),
            "from": lambda value: run >= value,
            "to": lambda value: run <= value,
        }
        return all(checks[key](value) for key, value in wanted.items())


def _lowered(*values: str | None) -> list[str]:
    return [value.lower() for value in values if value]


def _parse_list(raw: Any) -> list[Any] | None:
    """`last_10_partitions` is JSON, or a Python literal if the collector stored `str(list)`."""
    if isinstance(raw, list):
        return raw
    source = text(raw)
    if source is None:
        return []
    for load in (json.loads, ast.literal_eval):
        try:
            value = load(source)
        except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
            continue
        if isinstance(value, list):
            return value
    return None


def _label(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)
