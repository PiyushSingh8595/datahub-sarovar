"""Conversions and rules that a wrong unit or a stored 0 would silently break."""

from datetime import timedelta, timezone

import pytest
from helpers import EVENTS, LIMITS, ORDERS, SKIPPED, TINY, record

from datahub_lakehouse_adapter.tables import Dataset, Table
from datahub_lakehouse_adapter.values import MB, number, timestamp

DAY = 24 * 60 * 60 * 1000


def table(source: dict, streaming: bool = False) -> Table:
    zone = timezone(timedelta(hours=2))
    return Table(source, Dataset("urn:li:dataset:x"), LIMITS, streaming, zone)


def test_units() -> None:
    orders = table(ORDERS)
    snapshots = orders.snapshots()
    assert snapshots["oldestMs"] == 30.5 * DAY
    assert snapshots["freshnessMs"] == 130 * DAY / 24
    assert orders.storage()["logBytes"] == 75 * 2**20
    assert orders.summary()["evaluated"] == "2026-12-23T04:05:06.000Z"


def test_values_that_the_collector_does_not_measure() -> None:
    orders = table(ORDERS)
    snapshots, storage = orders.snapshots(), orders.storage()
    assert snapshots["created"] is snapshots["frequency"] is None
    assert storage["deleteBytes"] is storage["estimatedOrphans"] is None
    assert orders.layout()["partitions"] is None  # it stops counting at 10
    assert table(record("a.b.c", partition_count=9)).layout()["partitions"] == 9


def test_unmeasured_tables_have_no_zeros() -> None:
    skipped = table(SKIPPED)
    for row in (skipped.summary(), skipped.layout(), skipped.storage()):
        found = {key: value for key, value in row.items() if value == 0}
        assert set(found) <= {"configured"}
    assert skipped.latest_partition() == []
    assert skipped.eligible is None


@pytest.mark.parametrize(
    ("files", "average", "total", "expected"),
    [
        (2, 0.5, 0, MB),
        (1, 60, 0.1, 60 * MB),
        (5000, 0.1, 0.3, round(0.3 * 1024 * MB)),
        (2, 0, 0, None),
        (0, 0, 0, 0),
    ],
)
def test_size_from_rounded_numbers(
    files: int, average: float, total: float, expected: int | None
) -> None:
    source = record("a.b.c", data_files=files, data_avg_mb=average, data_total_gb=total)
    assert table(source).summary()["bytes"] == expected


def test_rules_read_from_the_issue_text() -> None:
    results = {rule["rule"]: rule for rule in table(TINY).rules()}
    assert results["H1"]["result"] == "PASSED"
    assert results["U1"]["result"] == "TRIGGERED"
    assert results["U1"]["suppressed"] is True
    assert results["U2"]["result"] == "Not reported"
    assert table(TINY).eligible is False
    assert table(ORDERS).eligible is True
    rules = {rule["rule"]: rule for rule in table(ORDERS).rules()}
    assert rules["U2"]["threshold"] == "< 128 MB"
    assert rules["U2"]["result"] == "TRIGGERED"


def test_one_u_rule_does_not_call_for_compaction() -> None:
    source = record(
        "a.b.c",
        health="WARNING",
        data_health="MODERATE",
        latest_n_files=100,
        latest_avg_mb=200,
        latest_pct_small=80,
        issues="Partition day=2 MODERATE: U1:80.0% small | 100 files, avg=200MB",
    )
    assert table(source).eligible is False
    assert "Run compaction." not in table(source).fixes
    assert table(source).latest_partition()[0]["partitionHealth"] == "WARNING"


def test_empty_and_unpartitioned_tables() -> None:
    empty = table(record("a.b.c", data_health="EMPTY"))
    assert empty.matches({"status": "EMPTY"}, "PROD")
    large = record("a.b.c", table_type="unpartitioned", data_total_gb=2048)
    assert "Unpartitioned Table" in str(table(large).findings)


def test_findings_use_sarovars_limits() -> None:
    severities = {
        finding["finding"][:5]: finding["severity"]
        for finding in table(ORDERS).findings
    }
    assert severities["IN-01"] == "CRITICAL"  # 90 % small, above 60
    assert severities["IN-10"] == "WARNING"  # skew 12.5, above 10
    assert table(ORDERS).fixes[0] == "Run compaction."
    # 400 snapshots are many for a batch table, but not for a streaming one.
    assert "IN-07" in str(table(EVENTS).findings)
    assert "IN-07" not in str(table(EVENTS, streaming=True).findings)


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ("[{'partition': 'p1', 'n_files': 2}]", ["p1"]),
        ('[{"partition": "p2"}, "p3"]', ["p2", "p3"]),
        ("", []),
    ],
)
def test_recent_partitions(stored: str, expected: list[str]) -> None:
    rows = table(record("a.b.c", last_10_partitions=stored)).recent_partitions()
    assert rows is not None
    assert [row["partition"] for row in rows] == expected


def test_recent_partition_measurements() -> None:
    first, second = table(ORDERS).recent_partitions() or []
    assert first["partitionHealth"] == "UNHEALTHY"
    assert first["bytes"] == 1050 * MB
    assert first["averageBytes"] == 10.5 * MB
    assert first["maxBytes"] == 600 * MB
    assert first["smallPercent"] == 90
    assert second["bytes"] is second["averageBytes"] is None


def test_unreadable_partitions() -> None:
    assert table(EVENTS).recent_partitions() is None


@pytest.mark.parametrize("value", [None, "", "abc", -1, True, float("nan"), "inf"])
def test_not_a_measurement(value: object) -> None:
    assert number(value) is None


def test_timestamps() -> None:
    assert timestamp("2026-12-23 04:05:06.123456789") == "2026-12-23T04:05:06.123Z"
    zone = timezone(timedelta(hours=2))
    assert timestamp("2026-12-23 04:05:06", zone) == "2026-12-23T02:05:06.000Z"
    assert timestamp("2026-12-23 04:05:06", None) is not None
    assert timestamp("2026-12-23T04:05:06+05:30") == "2026-12-22T22:35:06.000Z"
    assert timestamp("1970-01-01 00:00:00") is None
    assert timestamp("soon") is None
