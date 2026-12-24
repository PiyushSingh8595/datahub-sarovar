"""Local HTTP servers that answer like Sarovar and DataHub, with made-up tables."""

import copy
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl, urlsplit

LIMITS = {
    "target_mb": 512,
    "small_file_pct": 0.125,
    "healthy_avg_pct": 0.75,
    "avg_file_warn_mb": 128,
    "avg_file_crit_mb": 32,
    "small_ratio_warn": 30,
    "small_ratio_crit": 60,
    "files_per_part_warn": 500,
    "files_per_part_crit": 2000,
    "partition_skew_warn": 10,
    "partition_skew_crit": 50,
    "snapshot_warn_batch": 100,
    "snapshot_warn_stream": 500,
    "snapshot_crit_batch": 500,
    "snapshot_crit_stream": 2000,
    "manifest_warn": 200,
    "manifest_crit": 1000,
    "delete_ratio_warn": 10,
    "delete_ratio_crit": 30,
    "metadata_warn_mb": 50,
    "metadata_crit_mb": 200,
    "orphan_pct_warn": 10,
    "orphan_pct_crit": 25,
    "freshness_warn_ratio": 2.0,
    "freshness_crit_ratio": 5.0,
}


def record(name: str, **values: Any) -> dict[str, Any]:
    """A row of /api/tables/latest. Sarovar stores 0 for whatever it did not measure."""
    catalog, schema, table = name.split(".")
    numbers = """data_files data_total_gb data_avg_mb latest_n_files latest_avg_mb latest_min_mb
        latest_max_mb latest_small_files latest_pct_small eq_delete_files pos_delete_files
        delete_files delete_total_mb delete_ratio snapshots_24h commits_per_hour snapshot_count
        oldest_snapshot_age_days manifest_count manifest_total_size_mb manifest_entry_count
        manifest_avg_entries partition_count partition_skew files_per_partition_max
        orphan_files_estimated statistics_files metadata_log_size_mb freshness_hours health_score"""
    return {
        **dict.fromkeys(numbers.split(), 0),
        "catalog_name": catalog,
        "schema_name": schema,
        "table_name": table,
        "full_table_name": name,
        "table_format": "iceberg",
        "table_type": "partitioned",
        "target_mb": 512,
        "health": "HEALTHY",
        "status": "HEALTHY",
        "data_health": "HEALTHY",
        "delete_health": "N/A",
        "snapshot_health": "N/A",
        "previous_health": "",
        "health_message": "",
        "issues": "",
        "insight_ids": "",
        "latest_partition": "",
        "last_10_partitions": "",
        "run_id": "health_20261223_060506",
        "checked_at": "2026-12-23T04:05:06.000",
        "check_date": "2026-12-23",
        "compaction_status": "No",
        **values,
    }


ORDERS = record(
    "demo.sales.orders",
    health="UNHEALTHY",
    status="CRITICAL",
    data_health="UNHEALTHY",
    previous_health="WARNING",
    health_score=20.4,
    latest_partition="day=2",
    latest_n_files=100,
    latest_avg_mb=10.5,
    latest_min_mb=0.25,
    latest_max_mb=600,
    latest_small_files=90,
    latest_pct_small=90.0,
    data_files=5000,
    data_total_gb=51.5,
    data_avg_mb=10.5,
    eq_delete_files=3,
    pos_delete_files=4,
    delete_files=7,
    delete_ratio=35.0,
    snapshot_count=650,
    oldest_snapshot_age_days=30.5,
    manifest_count=1200,
    manifest_total_size_mb=8.0,
    manifest_entry_count=5000,
    manifest_avg_entries=4.2,
    partition_count=10,
    partition_skew=12.5,
    files_per_partition_max=700,
    metadata_log_size_mb=75.0,
    freshness_hours=130.0,
    health_message="[IN-01,IN-06] · No compaction — 90.0% of 100 files too small",
    issues="Partition day=2 UNHEALTHY: U1:90.0% small, U2:avg=10.5MB<128MB | 100 files, "
    "avg=10.5MB, 90.0% small (<64MB). Compaction needed. [identity(day:date)]",
    insight_ids="IN-01,IN-06",
    last_10_partitions=json.dumps(
        [
            {
                "partition": "day=2",
                "n_files": 100,
                "avg_mb": 10.5,
                "min_mb": 0.0,
                "max_mb": 600.0,
                "small_files": 90,
                "pct_small": 90.0,
                "health": "UNHEALTHY",
            },
            {"partition": "day=1", "n_files": 2, "avg_mb": 0.0, "health": "HEALTHY"},
        ]
    ),
    compaction_status="Yes",
)
TINY = record(
    "demo.sales.tiny",
    health_score=95,
    latest_n_files=2,
    latest_avg_mb=0.5,
    latest_min_mb=0.4,
    latest_max_mb=0.6,
    latest_small_files=2,
    latest_pct_small=100,
    data_files=2,
    data_avg_mb=0.5,
    snapshot_count=3,
    manifest_count=2,
    freshness_hours=2,
    issues="Partition day=2 HEALTHY via escape hatch (H1:≤3 files, H2:total<512MB) despite "
    "U1:100.0% small. Compaction cannot improve further.",
    last_10_partitions="[]",
)
EVENTS = record(
    "stream.web.events",
    status="STABLE",
    health_score=88,
    latest_n_files=10,
    latest_avg_mb=400,
    latest_max_mb=500,
    data_files=1000,
    data_total_gb=390.5,
    data_avg_mb=400,
    snapshot_count=400,
    manifest_count=50,
    freshness_hours=3.5,
    issues="Partition day=2 healthy (10 files, avg=400MB, 0.0% small). Rules: H4:avg≥384MB.",
    last_10_partitions="not a list",
)
SKIPPED = record(
    "demo.sales.skipped", health="SKIPPED", status="SKIPPED", data_health="UNKNOWN"
)

QUERIES: dict[str, Any] = {
    "total": 12,
    "failed": 2,
    "failure_rate": 16.7,
    "trend": [
        {"day": "2026-12-23", "state": "FAILED", "queries": 2},
        {"day": "2026-12-23", "state": "FINISHED", "queries": 10},
    ],
    "by_host": [{"host": f"host{i}", "queries": 300 - i} for i in range(250)],
    "by_source": [{"source": "notebook", "queries": 8}],
    "hourly": [{"hour": 4, "queries": 12}],
    "failure_trend": [{"day": "2026-12-23", "total": 12, "failed": 2, "rate": 16.7}],
    "failure_reasons": [
        {"error_type": "USER_ERROR", "error_code": "SYNTAX_ERROR", "count": 1},
        {"error_type": None, "error_code": None, "count": 1},
    ],
    "phase": {"queued": 100, "analysis": 200, "planning": 300, "execution": 8400},
    "total_compute_ms": 9000,
    "avg_queue_wait_ms": 10,
    "resources": {
        "peak_mem_max": 2**30,
        "cpu_total": 50000,
        "input_bytes": 10**9,
        "input_rows": 100,
        "output_bytes": 0,
        "output_rows": 0,
    },
    "latency": {"p50": 900, "p90": 40000, "p99": 61000, "avg": 5000},
    "latency_dist": [{"bucket": "<100ms", "count": 1}, {"bucket": "1-5s", "count": 11}],
    "slowest": [
        {
            "query_id": "q1",
            "user": "alice",
            "elapsed_ms": 61000,
            "created": "2026-12-23 04:05:06",
            "query_preview": "SELECT hidden",
        }
    ],
    "top_mem_queries": [
        {
            "query_id": "q1",
            "user": "alice",
            "peak_mem": 2**30,
            "cpu_ms": 700,
            "created": "2026-12-23 04:05:06",
        }
    ],
    "max_concurrent": 12,
    "join_partners": [{"table_name": "demo.sales.customers", "count": 5}],
    "recent": [
        {
            "query_id": "q1",
            "user": "alice",
            "state": "FINISHED",
            "created": "2026-12-23 04:05:06",
            "duration_ms": 61000,
            "error": None,
            "query_preview": "SELECT hidden",
        },
        {
            "query_id": "q2",
            "user": "bob",
            "state": "FAILED",
            "created": "2026-12-23 05:05:06",
            "duration_ms": None,
            "error": None,
            "query_preview": "SELECT hidden",
        },
    ],
    "notice": None,
}


def no_queries(notice: str | None) -> dict[str, Any]:
    """Sarovar's answer when its lookups found nothing, or failed."""
    empty: dict[str, Any] = {
        key: [] if isinstance(value, list) else 0 for key, value in QUERIES.items()
    }
    for key in ("phase", "resources", "latency"):
        empty[key] = dict.fromkeys(QUERIES[key], 0)
    return {**empty, "notice": notice}


USERS: dict[str, Any] = {
    "top_users": [
        {"user": "alice", "queries": 10, "failed": 0},
        {"user": "bob", "queries": 2, "failed": 2},
    ],
    "top_users_cpu": [{"user": "alice", "cpu_total": 50000, "cpu_avg": 5555}],
    "top_users_mem": [{"user": "alice", "peak_mem_max": 2**30, "peak_mem_avg": 2**29}],
    "sources": [{"source": "notebook", "queries": 12}],
    "failure_rate": [{"user": "bob", "total": 2, "failed": 2, "failure_pct": 100.0}],
}


class Server:
    """Subclasses return the JSON answer, or an int to send that HTTP status."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def respond(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                parts = urlsplit(self.path)
                server.calls.append(parts.path)
                answer = server.answer(
                    parts.path,
                    body or dict(parse_qsl(parts.query)),
                    self.headers.get("Authorization", ""),
                )
                data = json.dumps(answer).encode()
                self.send_response(answer if isinstance(answer, int) else 200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = respond

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(
            target=self._server.serve_forever, args=(0.01,), daemon=True
        ).start()

    def answer(self, path: str, arguments: Any, authorization: str) -> Any:
        raise NotImplementedError

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


class FakeSarovar(Server):
    def __init__(self) -> None:
        super().__init__()
        self.answers: dict[str, Any] = {
            "/api/config": {"thresholds": LIMITS},
            "/api/tables/latest": {
                "tables": copy.deepcopy([ORDERS, TINY, EVENTS, SKIPPED]),
                "run_time": "2026-12-23 04:05:06.123456",
            },
            "/api/tables/history": {
                "history": [
                    {"date": "2026-12-23", "health": "UNHEALTHY"},
                    {"date": "2026-12-22", "health": "WARNING"},
                ]
            },
            "/api/query-metrics": QUERIES,
            "/api/user-metrics": USERS,
            "/api/settings/thresholds": {"thresholds": []},
            "/api/settings/rules": {"rules": []},
            "/api/settings/audit": {"entries": []},
            "/api/glm/detail-analysis": {"ok": True, "text": "Too many small files."},
            "/api/glm/query-metrics-analysis": {
                "ok": True,
                "text": "Alice ran 9 slow queries; malice did not.",
            },
            "/api/glm/user-metrics-analysis": {"ok": True, "text": "Alice is busy."},
        }
        self.arguments: dict[str, Any] = {}
        self.authorizations: set[str] = set()

    def answer(self, path: str, arguments: Any, authorization: str) -> Any:
        self.arguments[path] = arguments
        self.authorizations.add(authorization)
        answer = self.answers[path]
        return answer() if isinstance(answer, Callable) else answer  # type: ignore[arg-type]


def urn(name: str, environment: str = "PROD") -> str:
    return f"urn:li:dataset:(urn:li:dataPlatform:iceberg,{name},{environment})"


SYSTEM = "Basic __datahub_system:system-secret"


class FakeDataHub(Server):
    """Tokens are user names. `hidden` holds the table names a user may not see."""

    def __init__(self) -> None:
        super().__init__()
        self.admins = {"admin"}
        self.analysts = {"admin", "analyst"}
        self.hidden: dict[str, set[str]] = {}
        self.names = {
            "demo.sales.orders",
            "demo.sales.tiny",
            "demo.sales.skipped",
            "stream.web.events",
        }
        self.removed: set[str] = set()
        self.stored: set[str] = set()  # also what the search index doesn't have yet
        self.created: dict[str, dict[str, Any]] = {}

    def answer(self, path: str, arguments: Any, authorization: str) -> Any:
        if path.startswith("/openapi/v3/entity/"):
            if authorization != SYSTEM:
                return 403
            if path.endswith("/batchGet"):
                return [item for item in arguments if item["urn"] in self.stored]
            self.created |= {entity["urn"]: entity for entity in arguments}
            return arguments
        user = authorization.removeprefix("Bearer ")
        if authorization != SYSTEM and user not in {"admin", "analyst", "reader"}:
            return 401
        query, variables = arguments["query"], arguments["variables"]
        if "scrollAcrossEntities" in query:
            return {"data": {"scrollAcrossEntities": self._page(user, variables)}}
        data: dict[str, Any] = {
            "me": {
                "corpUser": {"urn": f"urn:li:corpuser:{user}"},
                "platformPrivileges": {
                    "viewAnalytics": user in self.analysts,
                    "manageIdentities": user in self.admins,
                },
            }
        }
        if "urn" in variables:
            name = variables["urn"].split(",")[1]
            data["dataset"] = {
                "exists": name in self.names,
                "env": "" if name in self.hidden.get(user, ()) else "PROD",
                "privileges": {
                    "canViewQueries": user in self.analysts,
                    "canViewDatasetUsage": user in self.analysts,
                },
            }
        return {"data": data}

    def _page(self, user: str, variables: dict[str, Any]) -> dict[str, Any]:
        """One dataset per page, to cover reading more than one page."""
        names = sorted(self.names | (self.removed if variables["removed"] else set()))
        start = int(variables["scroll"] or 0)
        results = [
            {"entity": self._entity(user, name)} for name in names[start : start + 1]
        ]
        after = str(start + 1) if start + 1 < len(names) else None
        return {"nextScrollId": after, "searchResults": results}

    def _entity(self, user: str, name: str) -> dict[str, Any]:
        if name in self.hidden.get(user, ()):
            return {"urn": urn(name), "env": "", "domain": None, "ownership": None}
        domain = {"urn": "urn:li:domain:web", "properties": {"name": "Web"}}
        owner = {
            "urn": "urn:li:corpuser:carol",
            "username": "carol",
            "properties": {"displayName": "Carol Demo", "fullName": None},
        }
        web = name.startswith("stream.web.")
        return {
            "urn": urn(name),
            "env": "PROD",
            "domain": {"domain": domain} if web else None,
            "ownership": {"owners": [{"owner": owner}]} if web else None,
        }
