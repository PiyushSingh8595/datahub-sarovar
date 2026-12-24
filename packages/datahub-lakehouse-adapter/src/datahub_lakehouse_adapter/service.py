"""Answers the pages from Sarovar's data, limited to what the caller may see in DataHub."""

from __future__ import annotations

import time
from collections.abc import Mapping
from concurrent.futures import Future
from datetime import date
from typing import Any

from datahub_lakehouse_adapter import analysis, pages, policies, telemetry
from datahub_lakehouse_adapter.content import Busy, Content, Missing, Outage
from datahub_lakehouse_adapter.datahub import Caller, DataHub, Forbidden
from datahub_lakehouse_adapter.reports import (
    AnalysisRequest,
    ReadRequest,
    View,
    report,
)
from datahub_lakehouse_adapter.sarovar import HealthRun, Sarovar, wait
from datahub_lakehouse_adapter.tables import Dataset, Table
from datahub_lakehouse_adapter.values import Row, notes, text

# DataHub's gateway gives up after 12 and 40 seconds.
READ_SECONDS = 9
ANALYSIS_SECONDS = 35

DEFAULT_DAYS = 7
MAX_DAYS = 30

ORGANIZATION_ONLY = ("overview", "tables", "insights", "policies")
DATASET_ONLY = ("health", "files")
USAGE = ("queries", "users")
PERMISSIONS = {
    "queries": "viewQueries",
    "users": "viewUsers",
    "maintenance": "viewMaintenance",
    "policies": "viewPolicies",
}
SIMILAR_NAMES = (
    "Sarovar finds queries by the table's short name, so queries on tables with similar names "
    "can be included"
)


class Lakehouse:
    def __init__(
        self,
        sarovar: Sarovar,
        datahub: DataHub,
        environment: str,
        streaming_catalogs: frozenset[str],
    ) -> None:
        self._sarovar = sarovar
        self._datahub = datahub
        self._environment = environment
        self._streaming = streaming_catalogs

    def read(self, view: View, request: ReadRequest, token: str) -> Row:
        everything = request.urn is None
        if view in (DATASET_ONLY if everything else ORGANIZATION_ONLY):
            raise Forbidden
        permission = PERMISSIONS.get(view, "viewMetrics")
        scope = "organization" if everything else "dataset"
        if not self._datahub.caller(token, request.urn).may(f"{permission}.{scope}"):
            raise Forbidden
        deadline = time.monotonic() + READ_SECONDS
        try:
            content = self._content(view, request, token, deadline)
        except Outage as outage:
            content = Content(
                coverage=str(outage),
                evidence={
                    "insights": [
                        {
                            "finding": "Sarovar data is unavailable",
                            "severity": "ERROR",
                            "explanation": str(outage),
                        }
                    ]
                },
            )
        except Missing as reason:
            content = Content(coverage=str(reason))
        return report(view, request, content)

    def _content(
        self, view: View, request: ReadRequest, token: str, deadline: float
    ) -> Content:
        if view == "policies":
            return self._policies(token, deadline)
        run = self._sarovar.health_run(deadline)
        if request.urn is None:
            content = self._organization(view, request, run, token, deadline)
        else:
            content = self._dataset(view, request, request.urn, run, token, deadline)
        if view not in USAGE:  # these come from Sarovar's query log instead
            content.collected = run.collected
            if run.problem:
                content.coverage = notes(
                    content.coverage, f"not refreshed since then: {run.problem}"
                )
        return content

    # Tables

    def _table(self, run: HealthRun, record: Row, dataset: Dataset) -> Table:
        catalog = record["full_table_name"].partition(".")[0]
        streaming = catalog in self._streaming
        return Table(record, dataset, run.limits, streaming, self._sarovar.zone)

    def _monitored(self, run: HealthRun, urn: str) -> Table:
        name = self._datahub.table_name(urn)
        for record in run.records:
            if record["full_table_name"] == name:
                return self._table(run, record, Dataset(urn))
        raise Missing("Sarovar's latest health run does not include this dataset")

    def _organization(
        self,
        view: View,
        request: ReadRequest,
        run: HealthRun,
        token: str,
        deadline: float,
    ) -> Content:
        datasets = self._datahub.datasets(token)
        names = [record["full_table_name"] for record in run.records]
        tables = [
            self._table(run, record, dataset)
            for name, record in zip(names, run.records, strict=True)
            if (dataset := datasets.get(name))
        ]
        filters = dict(request.filters)
        if view in USAGE:
            table = self._selected(tables, filters)
            permission = f"{PERMISSIONS[view]}.dataset"
            if not self._datahub.caller(token, table.dataset.urn).may(permission):
                raise Forbidden
            content = self._usage(view, table.name, filters, token, deadline)
            content.coverage = notes(table.name, content.coverage)
            return content
        search = filters.pop("search", "") if view == "insights" else ""
        tables = [
            table for table in tables if table.matches(filters, self._environment)
        ]
        if view == "overview":
            content = pages.overview(tables, run.limits, run.collected)
        else:
            content = pages.listing(view, tables, run.limits, request.scope, search)
        absent = sum(name not in datasets for name in names)
        content.coverage = notes(
            content.coverage,
            f"{absent} Sarovar tables without an Iceberg dataset in DataHub are left out"
            if absent
            else None,
            None if run.records else "Sarovar has no health run yet",
        )
        return content

    def _dataset(
        self,
        view: View,
        request: ReadRequest,
        urn: str,
        run: HealthRun,
        token: str,
        deadline: float,
    ) -> Content:
        table, filters = self._monitored(run, urn), request.filters
        if view in USAGE:
            content = self._usage(view, table.name, filters, token, deadline)
            content.rows = pages.filtered(content.rows, filters)
            return content
        others = {
            key: value
            for key, value in filters.items()
            if key not in ("search", "status")
        }
        if not table.matches(others, self._environment):
            raise Missing(
                "Sarovar provides only its latest health run, which the filters exclude"
            )
        if view == "health":
            return pages.health(table, self._history(table.name, deadline))
        return pages.dataset(view, table, request.scope, filters)

    def _history(self, name: str, deadline: float) -> list[Row] | None:
        try:
            answer = self._sarovar.fetch(
                "GET", "/api/tables/history", deadline, table=name
            )
        except (Busy, Outage):
            return None
        return answer["history"] or None

    # Queries and users

    def _selected(self, tables: list[Table], filters: Mapping[str, str]) -> Table:
        """The only table that passes the filters.

        One query can use several tables, so the numbers of tables cannot be added up.
        """
        filters = {
            key: value for key, value in filters.items() if key not in ("from", "to")
        }
        found = [table for table in tables if table.matches(filters, self._environment)]
        search = filters.get("search", "").lower()
        exact = [
            table
            for table in found
            if search in (table.name.lower(), table.name.lower().rpartition(".")[2])
        ]
        found = exact or found
        if len(found) != 1:
            raise Missing(
                "Sarovar reports queries and users for one table at a time. Open a dataset, "
                f"or filter by a table's name. {len(found)} tables match now"
            )
        return found[0]

    def _usage(
        self,
        view: str,
        name: str,
        filters: Mapping[str, str],
        token: str,
        deadline: float,
    ) -> Content:
        today = date.today().isoformat()
        start, end = filters.get("from", today), filters.get("to", today)
        if start > today or end < today:
            raise Missing("Sarovar reports periods that end now, so include today")
        days = DEFAULT_DAYS
        if "from" in filters:
            days = (date.today() - date.fromisoformat(start)).days + 1
        period = {"table": name, "days": min(days, MAX_DAYS)}
        if view == "queries":
            content = telemetry.queries(
                self._sarovar.fetch("GET", "/api/query-metrics", deadline, **period),
                self._datahub.hidden(token),
            )
        else:
            content = self._users(period, deadline)
        content.coverage = notes(
            f"Last {period['days']} days",
            f"Sarovar reports at most {MAX_DAYS} days" if days > MAX_DAYS else None,
            content.coverage,
            SIMILAR_NAMES,
        )
        return content

    def _users(self, period: Row, deadline: float) -> Content:
        metrics = self._sarovar.fetch("GET", "/api/user-metrics", deadline, **period)
        queries: Row = {}
        if not any(metrics.values()):
            queries = self._sarovar.fetch(
                "GET", "/api/query-metrics", deadline, **period
            )
        return telemetry.users(metrics, queries)

    # Policies

    def _policies(self, token: str, deadline: float) -> Content:
        thresholds, rules, audit = (
            self._sarovar.ask("GET", f"/api/settings/{name}")
            for name in ("thresholds", "rules", "audit")
        )
        stored = wait(thresholds, deadline)["thresholds"]
        limits = {}
        if not stored:
            limits = self._sarovar.fetch("GET", "/api/config", deadline)["thresholds"]
        zone = self._sarovar.zone
        shown, note = policies.policies(
            stored, wait(rules, deadline)["rules"], limits, zone
        )
        entries, history = _change_history(audit, deadline)
        return Content(
            policies=shown,
            rows=policies.changes(entries, self._datahub.hidden(token), zone),
            coverage=notes("Change these settings in Sarovar", note, history),
        )

    # Analysis

    def analyze(self, request: AnalysisRequest, token: str) -> Row:
        caller = self._datahub.caller(token, request.urn)
        if not caller.may(f"analyze.{request.topic}"):
            raise Forbidden
        try:
            deadline = time.monotonic() + ANALYSIS_SECONDS
            answer = self._analysis(request, caller, deadline)
        except Missing as reason:
            answer = {
                "facts": f"{reason}.",
                "causes": "Not available without Sarovar's data.",
                "recommendations": "Not available without Sarovar's data.",
            }
        return {"urn": request.urn, **answer}

    def _analysis(
        self, request: AnalysisRequest, caller: Caller, deadline: float
    ) -> Row:
        topic = request.topic
        if topic == "impact":
            return analysis.IMPACT
        run = self._sarovar.health_run(deadline)
        table = self._monitored(run, request.urn)
        if topic not in USAGE:
            explanation = self._explanation(topic, {"table": table.name}, deadline)
            return analysis.of_health(topic, table, explanation)
        # Sarovar answers nothing else while its AI works, so get the numbers first.
        period = {"table": table.name, "days": DEFAULT_DAYS}
        metrics = self._sarovar.fetch("GET", "/api/query-metrics", deadline, **period)
        content = telemetry.queries(metrics)
        content.coverage = notes(content.coverage, SIMILAR_NAMES)
        explanation = analysis.NAMES_PEOPLE
        if caller.may("analyze.users"):
            explanation = self._explanation(topic, period, deadline)
        return analysis.of_usage(content, explanation)

    def _explanation(self, topic: str, arguments: Row, deadline: float) -> str:
        path = analysis.QUESTIONS.get(topic)
        if path is None:
            return "Sarovar's AI does not cover this topic. Its rules found the facts above."
        try:
            answer = self._sarovar.fetch("POST", path, deadline, **arguments)
        except Busy:
            return "Sarovar's AI is still working. Run this analysis again in a minute."
        except Outage:
            answer = {}
        explanation = text(answer.get("text")) if answer.get("ok") else None
        return explanation or "Sarovar's AI gave no explanation."


def _change_history(
    audit: Future[Any], deadline: float
) -> tuple[list[Row], str | None]:
    """Sarovar can need two minutes to report that its audit log is down."""
    try:
        entries = wait(audit, deadline)["entries"]
    except Busy:
        return [], "The change history is still loading"
    except Outage:
        entries = []
    return entries, None if entries else "The change history is empty or unavailable"
