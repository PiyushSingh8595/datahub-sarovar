"""Explains one table: measured facts, Sarovar's AI answer and its rules' recommendations."""

from __future__ import annotations

from collections.abc import Iterable

from datahub_lakehouse_adapter.content import Content
from datahub_lakehouse_adapter.tables import Table
from datahub_lakehouse_adapter.values import Row, shown

# Sarovar's AI endpoints. Its prompts have no data about the other topics.
QUESTIONS = {
    "health": "/api/glm/detail-analysis",
    "partitions": "/api/glm/detail-analysis",
    "storage": "/api/glm/detail-analysis",
    "queries": "/api/glm/query-metrics-analysis",
    "users": "/api/glm/user-metrics-analysis",
}
# The findings that belong to a topic. Other topics cover all of them.
FINDINGS = {
    "partitions": ("IN-01", "IN-03", "IN-10"),
    "snapshots": ("IN-07", "Stale"),
    "manifests": ("IN-06",),
    "storage": ("IN-08", "IN-16", "Large"),
}
IMPACT = {
    "facts": "Sarovar has no lineage, so it cannot tell what depends on this dataset.",
    "causes": "Not applicable.",
    "recommendations": "Use the Lineage tab of this dataset.",
}
NAMES_PEOPLE = (
    "Sarovar's AI answer about queries can name people, so only those who may open the user "
    "analytics get it."
)


def _bullets(lines: Iterable[str]) -> str:
    return "\n".join(f"- {line}" for line in lines)


def _answer(facts: list[str], explanation: str, fixes: Iterable[str]) -> Row:
    return {
        "facts": _bullets(facts),
        "causes": explanation,
        "recommendations": _bullets(dict.fromkeys(fixes))
        or "Sarovar's rules suggest no action.",
    }


def of_health(topic: str, table: Table, explanation: str) -> Row:
    findings = [
        finding
        for finding in table.findings
        if finding["finding"].startswith(FINDINGS.get(topic, ""))
    ]
    facts = [
        f"Unified status {table.status}, "
        f"file layout verdict {table.verdict or 'not available'}."
    ]
    facts += [
        f"{finding['finding']}: measured {finding['measured']}, {finding['threshold']}."
        for finding in findings
    ]
    if topic in ("health", "partitions", "maintenance"):
        facts += [
            f"Rule {rule['rule']} {rule['result'].lower()}: {rule['description']} "
            f"(measured {rule['measured'] or 'unavailable'})."
            for rule in table.rules()
            if rule["result"] != "Not reported"
        ]
    fixes = [finding["remediation"] for finding in findings if finding["remediation"]]
    return _answer(facts, explanation, fixes)


def of_usage(content: Content, explanation: str) -> Row:
    summary = content.summary
    facts = []
    if summary.get("queries") is not None:
        failed = shown(summary["failed"]) or "an unknown number"
        facts.append(f"{shown(summary['queries'])} queries, of which {failed} failed.")
    if summary.get("p99Ms") is not None:
        facts.append(f"P99 latency {shown(summary['p99Ms'] / 1000, ' s')}.")
    if content.coverage:
        facts.append(f"{content.coverage}.")
    return _answer(facts, explanation, ())
