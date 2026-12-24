"""The adapter's endpoints, with Sarovar and DataHub replaced by local servers."""

import threading
from datetime import date, timedelta
from typing import Any

import pytest
from helpers import (
    ORDERS,
    TINY,
    FakeDataHub,
    FakeSarovar,
    no_queries,
    record,
    urn,
)

from datahub_lakehouse_adapter import service
from datahub_lakehouse_adapter.datahub import DataHub
from datahub_lakehouse_adapter.sarovar import Sarovar

EVERYTHING: dict[str, Any] = {"offset": 0, "limit": 20, "filters": {}}


def names(report: dict[str, Any]) -> list[str]:
    return [row["dataset"].rpartition(".")[2] for row in report["rows"]]


def grant(permission: str, user: str, name: str = "") -> dict[str, str]:
    return {
        "action": "any",
        "permission": permission,
        "actor": f"urn:li:corpuser:{user}",
        "urn": urn(name) if name else "",
    }


@pytest.mark.parametrize(
    ("permission", "name", "allowed"),
    [
        ("viewMetrics.organization", "", {"admin", "analyst", "reader"}),
        ("viewMaintenance.organization", "", {"admin", "analyst", "reader"}),
        ("viewQueries.organization", "", {"admin", "analyst"}),
        ("viewPolicies.organization", "", {"admin", "analyst"}),
        ("viewUsers.organization", "", {"admin"}),
        ("editPolicies", "", set()),
        ("somethingNew.organization", "", set()),
        ("viewMetrics.dataset", "demo.sales.orders", {"admin", "analyst", "reader"}),
        ("viewQueries.dataset", "demo.sales.orders", {"admin", "analyst"}),
        ("viewUsers.dataset", "demo.sales.orders", {"admin"}),
        ("analyze.health", "demo.sales.orders", {"admin", "analyst", "reader"}),
        ("analyze.queries", "demo.sales.orders", {"admin", "analyst"}),
        ("analyze.users", "demo.sales.orders", {"admin"}),
        ("viewMetrics.dataset", "demo.sales.unknown", set()),
    ],
)
def test_authorize_by_datahub_privileges(
    post: Any, permission: str, name: str, allowed: set[str]
) -> None:
    for user in ("admin", "analyst", "reader"):
        request = grant(permission, user, name)
        response = post("authorize", request, user)
        assert response.status_code == (200 if user in allowed else 403), user
        assert user not in allowed or response.json() == request


def test_authorize_rejects_other_tokens(
    post: Any, client: Any, fake_datahub: FakeDataHub
) -> None:
    request = grant("viewMetrics.organization", "admin")
    assert post("authorize", request, "expired").status_code == 401
    assert client.post("/v1/authorize", json=request).status_code == 401
    # The token belongs to someone else than the session's user.
    assert post("authorize", request, "reader").status_code == 403
    fake_datahub.hidden["reader"] = {"demo.sales.orders"}
    request = grant("viewMetrics.dataset", "reader", "demo.sales.orders")
    assert post("authorize", request, "reader").status_code == 403


def test_reading_checks_permissions_again(post: Any, fake_datahub: FakeDataHub) -> None:
    assert post("queries", EVERYTHING, "reader").status_code == 403
    assert post("users", EVERYTHING, "analyst").status_code == 403
    assert post("policies", EVERYTHING, "reader").status_code == 403
    fake_datahub.hidden["reader"] = {"demo.sales.orders"}
    dataset = {**EVERYTHING, "urn": urn("demo.sales.orders")}
    assert post("health", dataset, "reader").status_code == 403
    analysis = {"urn": urn("demo.sales.orders"), "topic": "health"}
    assert post("analysis", analysis, "reader").status_code == 403


def test_invalid_requests(post: Any, sarovar: Sarovar) -> None:
    sarovar.refresh()
    assert post("tables", {**EVERYTHING, "sort": "secret"}).status_code == 422
    assert post("tables", {**EVERYTHING, "filters": {"x": "y"}}).status_code == 422
    assert post("tables", {**EVERYTHING, "filters": {"to": "x"}}).status_code == 422
    assert post("unknown", EVERYTHING).status_code == 422
    assert post("health", EVERYTHING).status_code == 403
    assert post("overview", {**EVERYTHING, "urn": urn("a.b.c")}).status_code == 403


def test_overview(read: Any) -> None:
    report = read("overview")
    assert "urn" not in report
    assert report["collected"] == "2026-12-23T04:05:06.000Z"
    summary = report["summary"]
    assert summary["monitored"] == 4
    assert summary["critical"] == summary["healthy"] == summary["stable"] == 1
    assert summary["incomplete"] == 1
    assert summary["averageScore"] == 68
    assert summary["files"] == 6002
    assert summary["insights"] == read("insights")["total"]
    charts = report["charts"]
    assert charts["problem"] == [
        {
            "dataset": ORDERS["full_table_name"],
            "urn": urn("demo.sales.orders"),
            "score": 20.4,
        }
    ]
    assert charts["domains"] == [{"label": "Web", "averageScore": 88}]
    assert charts["catalogs"] == [
        {"label": "demo", "count": 3},
        {"label": "stream", "count": 1},
    ]
    assert charts["stale"] == [
        {"label": "Batch tables", "count": 1},
        {"label": "Streaming tables", "count": 1},
    ]


def test_organization_pages_count_only_visible_datasets(
    read: Any, fake_datahub: FakeDataHub
) -> None:
    fake_datahub.hidden["reader"] = {"demo.sales.orders"}
    fake_datahub.names.remove("demo.sales.tiny")
    report = read("overview", "reader")
    assert report["summary"]["monitored"] == 2
    assert report["summary"]["critical"] == 0
    assert "1 Sarovar tables without an Iceberg dataset" in report["coverage"]
    assert "orders" not in str(report)
    assert names(read("tables", "reader")) == ["skipped", "events"]


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"search": "TINY"}, ["tiny"]),
        ({"schema": "demo.sales", "minScore": "90"}, ["tiny"]),
        ({"catalog": "stream"}, ["events"]),
        ({"domain": "web"}, ["events"]),
        ({"owner": "carol demo"}, ["events"]),
        ({"owner": "nobody"}, []),
        ({"workload": "Streaming"}, ["events"]),
        ({"workload": "nightly"}, []),
        ({"status": "INCOMPLETE"}, ["skipped"]),
        ({"maxScore": "abc"}, []),
        ({"environment": "DEV"}, []),
        (
            {"environment": "prod", "search": " "},
            ["orders", "skipped", "tiny", "events"],
        ),
        ({"from": "2026-12-24"}, []),
    ],
)
def test_filters(read: Any, filters: dict[str, str], expected: list[str]) -> None:
    assert names(read("tables", filters=filters)) == expected


def test_sorting_and_paging(read: Any, fake_sarovar: FakeSarovar) -> None:
    ascending = read("tables", sort="score")
    descending = read("tables", sort="score", descending=True)
    assert names(ascending) == ["orders", "events", "tiny", "skipped"]
    assert names(descending) == ["tiny", "events", "orders", "skipped"]
    assert names(read("tables", sort="status")) == [
        "orders",
        "tiny",
        "events",
        "skipped",
    ]
    second = read("tables", offset=20)
    assert (second["rows"], second["total"]) == ([], 4)


def test_insights_link_from_the_findings_chart(read: Any) -> None:
    report = read("insights", filters={"search": "stale table"})
    assert {row["finding"] for row in report["rows"]} == {"Stale Table"}
    assert report["total"] == 2
    assert "does not measure orphan files" in report["coverage"]


def test_dataset_pages(read: Any, fake_sarovar: FakeSarovar) -> None:
    orders = urn("demo.sales.orders")
    health = read("health", urn=orders)
    assert health["urn"] == orders
    assert health["summary"]["insightIds"] == "Small-file explosion, Snapshot backlog"
    assert health["summary"]["message"].startswith("No compaction")
    assert [row["dimension"] for row in health["evidence"]["dimensions"]] == [
        "File layout"
    ]
    assert len(health["evidence"]["rules"]) == 6
    assert [
        (row["observed"], row["verdict"], row["previous"])
        for row in health["evidence"]["transitions"]
    ] == [
        ("2026-12-23T00:00:00", "UNHEALTHY", "WARNING"),
        ("2026-12-22T00:00:00", "WARNING", None),
    ]
    files = read("files", urn=orders)["summary"]
    assert files["bytes"] == round(51.5 * 2**30)
    assert files["averageBytes"] == round(10.5 * 2**20)
    partitions = read("partitions", urn=orders, scope="lastTen")
    assert [row["partition"] for row in partitions["rows"]] == ["day=2", "day=1"]
    filtered = read(
        "partitions", urn=orders, scope="lastTen", filters={"search": "day=1"}
    )
    assert filtered["total"] == 1
    assert read("storage", urn=orders)["summary"]["deletePercent"] == 35
    old = read("storage", urn=orders, filters={"to": "2026-12-01"})
    assert (old["summary"], old["rows"]) == ({}, [])
    assert "latest health run" in old["coverage"]


def test_dataset_that_sarovar_does_not_monitor(
    read: Any, fake_datahub: FakeDataHub
) -> None:
    fake_datahub.names.add("demo.other.table")
    report = read("health", urn=urn("demo.other.table"))
    assert report["summary"] == {}
    assert "does not include this dataset" in report["coverage"]


def test_queries_of_a_dataset_hide_users_and_sql(
    read: Any, fake_sarovar: FakeSarovar
) -> None:
    report = read("queries", "analyst", urn=urn("demo.sales.orders"))
    assert report["summary"]["queries"] == 12
    assert report["coverage"].startswith("Last 7 days · Sarovar finds queries by")
    assert not any(word in str(report) for word in ("alice", "bob", "hidden"))
    failed = read("queries", urn=urn("demo.sales.orders"), filters={"status": "FAILED"})
    assert [row["queryId"] for row in failed["rows"]] == ["q2"]
    # Sarovar has almost no access control, so it must not receive DataHub's tokens.
    assert fake_sarovar.authorizations == {""}


def test_names_of_hidden_tables_stay_hidden(
    read: Any, fake_sarovar: FakeSarovar, fake_datahub: FakeDataHub
) -> None:
    fake_datahub.hidden["analyst"] = {"demo.sales.tiny"}
    partners = [("Demo.sales.tiny", 5), ("other.a.b", 3)]
    fake_sarovar.answers["/api/query-metrics"] = {
        **fake_sarovar.answers["/api/query-metrics"],
        "join_partners": [{"table_name": name, "count": n} for name, n in partners],
    }
    fake_sarovar.answers["/api/settings/audit"] = {
        "entries": [
            {
                "action": "compaction_add",
                "entity_type": "compaction",
                "entity_id": f"demo.sales.{name}",
            }
            for name in ("tiny", "orders")
        ]
    }
    charts = read("queries", "analyst", urn=urn("demo.sales.orders"))["charts"]
    assert charts["coaccess"] == [
        {"label": "Other tables", "queries": 5},
        {"label": "other.a.b", "queries": 3},
    ]
    changes = [row["change"] for row in read("policies", "analyst")["rows"]]
    assert changes == ["compaction_add demo.sales.orders"]


def test_query_period(read: Any, fake_sarovar: FakeSarovar) -> None:
    def days_ago(days: int) -> str:
        return (date.today() - timedelta(days=days)).isoformat()

    orders = urn("demo.sales.orders")
    read("queries", urn=orders, filters={"from": days_ago(2)})
    assert fake_sarovar.arguments["/api/query-metrics"]["days"] == "3"
    report = read("queries", urn=orders, filters={"from": days_ago(90)})
    assert fake_sarovar.arguments["/api/query-metrics"]["days"] == "30"
    assert "at most 30 days" in report["coverage"]
    report = read("queries", urn=orders, filters={"to": days_ago(1)})
    assert (report["summary"], report["total"]) == ({}, 0)
    assert "include today" in report["coverage"]


def test_organization_queries_need_one_table(
    read: Any, post: Any, fake_sarovar: FakeSarovar, fake_datahub: FakeDataHub
) -> None:
    assert "4 tables match" in read("queries")["coverage"]
    assert "/api/query-metrics" not in fake_sarovar.calls
    report = read("queries", filters={"search": "tiny"})
    assert report["summary"]["queries"] == 12
    assert report["coverage"].startswith("demo.sales.tiny · Last 7 days")
    assert fake_sarovar.arguments["/api/query-metrics"]["table"] == "demo.sales.tiny"


def test_exact_table_name_wins_over_partial_matches(
    read: Any, fake_sarovar: FakeSarovar, fake_datahub: FakeDataHub, sarovar: Sarovar
) -> None:
    longer = record("demo.sales.orders_old")
    fake_sarovar.answers["/api/tables/latest"]["tables"].append(longer)
    fake_datahub.names.add("demo.sales.orders_old")
    sarovar.refresh()
    report = read("queries", filters={"search": "Orders"})
    assert report["coverage"].startswith("demo.sales.orders ·")


def test_users(read: Any, fake_sarovar: FakeSarovar) -> None:
    report = read("users", urn=urn("demo.sales.orders"))
    assert [(row["user"], row["failurePercent"]) for row in report["rows"]] == [
        ("alice", 0),
        ("bob", 100),
    ]
    assert report["rows"][0]["cpuMs"] == 50000
    assert "/api/query-metrics" not in fake_sarovar.calls


def test_no_users_and_failed_lookups_differ(
    read: Any, fake_sarovar: FakeSarovar
) -> None:
    fake_sarovar.answers["/api/user-metrics"] = {
        key: [] for key in fake_sarovar.answers["/api/user-metrics"]
    }
    report = read("users", urn=urn("demo.sales.orders"))
    assert report["evidence"]["insights"][0]["severity"] == "ERROR"
    fake_sarovar.answers["/api/query-metrics"] = no_queries(
        "No queries found. History available: 2026-01-01 to 2026-02-01 (9 total)."
    )
    report = read("users", urn=urn("demo.sales.tiny"))
    assert "No query used this table" in report["coverage"]
    assert not report["evidence"]


def test_outage_is_not_an_empty_report(
    post: Any, client: Any, sarovar: Sarovar, fake_sarovar: FakeSarovar
) -> None:
    fake_sarovar.answers["/api/tables/latest"] = {
        "tables": [],
        "run_time": "",
        "error": "error: connection to db.internal:9999 refused",
    }
    sarovar.refresh()
    for view, scope in (
        ("overview", {}),
        ("health", {"urn": urn("demo.sales.orders")}),
    ):
        report = post(view, {**EVERYTHING, **scope}).json()
        assert "could not read its health data" in report["coverage"]
        assert report["evidence"]["insights"][0]["severity"] == "ERROR"
        assert "db.internal" not in str(report)
    assert "could not read" in client.get("/health").json()["sarovar"]
    request = {"urn": urn("demo.sales.orders"), "topic": "health"}
    analysis = post("analysis", request).json()
    assert "could not read its health data" in analysis["facts"]


def test_last_run_stays_visible_when_a_refresh_fails(
    read: Any, sarovar: Sarovar, fake_sarovar: FakeSarovar
) -> None:
    fake_sarovar.answers["/api/tables/latest"] = 500
    assert not sarovar.refresh()
    report = read("tables")
    assert report["total"] == 4
    assert (
        "not refreshed since then: Sarovar answered with HTTP status 500"
        in (report["coverage"])
    )


def test_sarovar_without_a_run(
    read: Any, sarovar: Sarovar, fake_sarovar: FakeSarovar
) -> None:
    fake_sarovar.answers["/api/tables/latest"] = {
        "tables": [],
        "run_time": "",
        "error": "waiting",
    }
    assert sarovar.refresh()
    assert "no health run yet" in read("overview")["coverage"]


def test_slow_answers_are_shared_and_kept(
    read: Any, post: Any, fake_sarovar: FakeSarovar, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "READ_SECONDS", 0.5)
    ready = threading.Event()
    answer = fake_sarovar.answers["/api/query-metrics"]

    def slow() -> Any:
        ready.wait(10)
        return answer

    fake_sarovar.answers["/api/query-metrics"] = slow
    request = {**EVERYTHING, "urn": urn("demo.sales.orders")}
    assert post("queries", request).status_code == 429
    assert post("queries", request).status_code == 429
    ready.set()
    monkeypatch.setattr(service, "READ_SECONDS", 9)
    assert post("queries", request).status_code == 200
    assert fake_sarovar.calls.count("/api/query-metrics") == 1


def test_only_one_ai_question_at_a_time(
    read: Any, post: Any, fake_sarovar: FakeSarovar, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "ANALYSIS_SECONDS", 0.5)
    ready = threading.Event()

    def slow() -> Any:
        ready.wait(10)
        return {"ok": True, "text": "Too many small files."}

    fake_sarovar.answers["/api/glm/detail-analysis"] = slow
    for name in ("demo.sales.orders", "demo.sales.tiny"):
        request = {"urn": urn(name), "topic": "health"}
        assert "still working" in post("analysis", request).json()["causes"]
    ready.set()
    assert fake_sarovar.calls.count("/api/glm/detail-analysis") == 1


def test_unexpected_errors_do_not_stop_the_refresh(
    sarovar: Sarovar, client: Any
) -> None:
    sarovar._session.verify = "missing.pem"  # requests raises a plain OSError for this
    sarovar._url = "https://127.0.0.1:9"
    assert not sarovar.refresh()
    assert "did not answer" in client.get("/health").json()["sarovar"]


def test_changed_thresholds_apply_to_the_findings(
    read: Any, sarovar: Sarovar, fake_sarovar: FakeSarovar
) -> None:
    changed = {
        "name": "MANIFEST_FILES",
        "value": None,
        "warn": 1500.0,
        "crit": None,
        "is_active": True,
    }
    fake_sarovar.answers["/api/settings/thresholds"] = {"thresholds": [changed]}
    sarovar.refresh()
    manifests = read("manifests", urn=urn("demo.sales.orders"))["summary"]
    assert (manifests["warningLimit"], manifests["criticalLimit"]) == (1500, 1000)
    assert "Excessive Manifests" not in str(read("insights"))
    fake_sarovar.answers["/api/settings/thresholds"] = 500
    assert sarovar.refresh()  # and Sarovar's built-in limits apply


def test_datahub_outage(post: Any, fake_datahub: FakeDataHub) -> None:
    fake_datahub.close()
    assert post("tables", EVERYTHING).status_code == 502


def test_policies(read: Any, fake_sarovar: FakeSarovar) -> None:
    report = read("policies")
    assert len(report["policies"]) == 14
    assert "built-in limits" in report["coverage"]
    assert "change history is empty or unavailable" in report["coverage"]


def test_stored_policies_and_their_changes(
    read: Any, fake_sarovar: FakeSarovar
) -> None:
    fake_sarovar.answers["/api/settings/thresholds"] = {
        "thresholds": [
            {
                "name": "SMALL_RATIO",
                "display_name": "Small file ratio",
                "value": None,
                "warn": 30.0,
                "crit": 60.0,
                "unit": "%",
                "category": "File size",
                "description": "",
                "is_active": True,
                "updated_by": None,
                "updated_at": "2026-12-01 10:00:00",
            }
        ]
    }
    fake_sarovar.answers["/api/settings/rules"] = {
        "rules": [
            {
                "rule_id": "U1",
                "rule_name": "Small files",
                "rule_description": None,
                "param1_name": "Percent",
                "param1_value": 75.0,
                "param2_name": None,
                "param2_value": None,
                "is_active": False,
            }
        ]
    }
    change = {
        "username": "dana",
        "action": "threshold_update",
        "entity_type": "threshold",
        "entity_id": "SMALL_RATIO",
        "old_value": '{"warn_value": "25.0", "crit_value": "60.0000"}',
        "new_value": '{"warn_value": 30, "crit_value": 60}',
        "timestamp": "2026-12-01 15:30:00",
    }
    fake_sarovar.answers["/api/settings/audit"] = {
        "entries": [change, {**change, "entity_type": "user"}]
    }
    report = read("policies")
    threshold, rule = report["policies"]
    assert [item["key"] for item in threshold["parameters"]] == ["warn", "crit"]
    assert not threshold["editable"]
    assert (rule["kind"], rule["active"]) == ("rule", False)
    assert rule["parameters"] == [
        {"key": "param1_value", "label": "Percent", "value": 75}
    ]
    assert report["rows"] == [
        {
            "updated": "2026-12-01T13:30:00.000Z",  # 15:30 in Sarovar's time zone
            "updatedBy": "dana",
            "version": None,
            "change": "threshold_update SMALL_RATIO: warn_value 25.0 -> 30",
        }
    ]


def test_analysis(read: Any, post: Any, fake_sarovar: FakeSarovar) -> None:
    def analyze(topic: str, user: str = "admin") -> dict[str, str]:
        request = {"urn": urn("demo.sales.orders"), "topic": topic}
        response = post("analysis", request, user)
        assert response.status_code == 200
        answer = response.json()
        assert answer.pop("urn") == request["urn"]
        assert set(answer) == {"facts", "causes", "recommendations"}
        assert all(value.strip() for value in answer.values())
        return answer

    health = analyze("health")
    assert "IN-01 Small File Problem: measured 90%" in health["facts"]
    assert health["causes"] == "Too many small files."
    assert "Run compaction." in health["recommendations"]
    manifests = analyze("manifests")
    assert "IN-06" in manifests["facts"] and "IN-01" not in manifests["facts"]
    assert "does not cover this topic" in manifests["causes"]
    # Sarovar's answer about queries names people, whom only the user pages may show.
    assert "Alice" in analyze("queries")["causes"]
    assert "can name people" in analyze("queries", "analyst")["causes"]
    assert analyze("users")["causes"] == "Alice is busy."
    assert "Lineage" in analyze("impact")["recommendations"]
    fake_sarovar.answers["/api/glm/detail-analysis"] = {"ok": False, "error": "x"}
    assert "Sarovar's AI" in analyze("maintenance")["causes"]


def test_registers_missing_iceberg_tables(
    datahub: DataHub, fake_datahub: FakeDataHub
) -> None:
    fake_datahub.names = {"demo.sales.orders"}
    fake_datahub.removed = {"demo.sales.skipped"}
    datahub.register(
        [
            ORDERS,
            TINY,
            record("demo.sales.skipped"),
            record("demo.sales.parquet", health="SKIPPED"),
            record("demo.sales.strange,name"),
            record("demo.web.clicks", health="ERROR"),
        ]
    )
    created = fake_datahub.created
    datasets = {key for key in created if key.startswith("urn:li:dataset:")}
    # Existing and deleted datasets, skipped tables and invalid names are left alone.
    assert datasets == {urn("demo.sales.tiny"), urn("demo.web.clicks")}
    assert len(created) == 4  # and one container for each schema
    tiny = created[urn("demo.sales.tiny")]
    container = tiny["container"]["value"]["container"]
    # The URN that DataHub's Iceberg ingestion computes for the same schema.
    assert container == "urn:li:container:6b83b7017b92fc9617c7adb8f6855002"
    assert created[container]["containerProperties"]["value"]["name"] == "sales"


def test_registering_never_changes_what_datahub_has(
    datahub: DataHub, fake_datahub: FakeDataHub
) -> None:
    fake_datahub.names = set()
    container = "urn:li:container:6b83b7017b92fc9617c7adb8f6855002"
    fake_datahub.stored = {container, urn("demo.sales.orders")}
    datahub.register([ORDERS, TINY])
    assert set(fake_datahub.created) == {urn("demo.sales.tiny")}
