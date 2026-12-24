"""Sarovar's thresholds, rules and change history. DataHub shows them read-only."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Set
from datetime import tzinfo
from typing import Any

from datahub_lakehouse_adapter.tables import Limits
from datahub_lakehouse_adapter.values import Row, notes, number, text, timestamp

# Sarovar's threshold names, with the /api/config names of their value, warning and critical limit.
BUILT_IN = {
    "TARGET_MB": ("target_mb", None, None, "MB"),
    "SMALL_FILE_PCT": ("small_file_pct", None, None, "fraction"),
    "HEALTHY_AVG_PCT": ("healthy_avg_pct", None, None, "fraction"),
    "AVG_FILE_SIZE": (None, "avg_file_warn_mb", "avg_file_crit_mb", "MB"),
    "SMALL_RATIO": (None, "small_ratio_warn", "small_ratio_crit", "%"),
    "FILES_PER_PARTITION": (
        None,
        "files_per_part_warn",
        "files_per_part_crit",
        "count",
    ),
    "PARTITION_SKEW": (None, "partition_skew_warn", "partition_skew_crit", "x"),
    "SNAPSHOT_COUNT_BATCH": (
        None,
        "snapshot_warn_batch",
        "snapshot_crit_batch",
        "count",
    ),
    "SNAPSHOT_COUNT_STREAM": (
        None,
        "snapshot_warn_stream",
        "snapshot_crit_stream",
        "count",
    ),
    "MANIFEST_FILES": (None, "manifest_warn", "manifest_crit", "count"),
    "DELETE_RATIO": (None, "delete_ratio_warn", "delete_ratio_crit", "%"),
    "METADATA_SIZE_MB": (None, "metadata_warn_mb", "metadata_crit_mb", "MB"),
    "ORPHAN_FILES_PCT": (None, "orphan_pct_warn", "orphan_pct_crit", "%"),
    "FRESHNESS_RATIO": (None, "freshness_warn_ratio", "freshness_crit_ratio", "x"),
}


def effective(limits: Limits, thresholds: Iterable[Mapping[str, Any]]) -> Limits:
    """The limits that the collector uses: the built-in ones, unless changed in the settings."""
    result = dict(limits)
    for item in thresholds:
        names = BUILT_IN.get(item["name"], ())[:3]
        for name, key in zip(names, ("value", "warn", "crit"), strict=False):
            saved = number(item[key])
            if name and saved is not None and item["is_active"]:
                result[name] = saved
    return result


def _version(item: Mapping[str, Any]) -> str:
    source = json.dumps(item, sort_keys=True, default=str)
    return hashlib.sha256(source.encode()).hexdigest()[:12]


def _parameters(values: Iterable[tuple[str, str, Any]], unit: str | None) -> list[Row]:
    return [
        {
            "key": key,
            "label": label,
            "value": number(value),
            **({"unit": unit} if unit else {}),
        }
        for key, label, value in values
        if number(value) is not None
    ]


def _threshold(item: Mapping[str, Any], version: str, zone: tzinfo | None) -> Row:
    words = (item.get("display_name"), item.get("category"), item.get("description"))
    limits = (
        ("value", "Value", item["value"]),
        ("warn", "Warning", item["warn"]),
        ("crit", "Critical", item["crit"]),
    )
    return {
        "id": item["name"],
        "kind": "threshold",
        "version": version,
        "active": bool(item["is_active"]),
        "editable": False,
        "description": notes(*map(text, words)),
        "updated": timestamp(item.get("updated_at"), zone),
        "updatedBy": text(item.get("updated_by")),
        "parameters": _parameters(limits, text(item.get("unit"))),
    }


def policies(
    thresholds: list[Row],
    rules: list[Row],
    limits: Limits,
    zone: tzinfo | None = None,
) -> tuple[list[Row], str | None]:
    """The policies, and a note if Sarovar's settings database gave none."""
    note = None
    if thresholds:
        shown = [_threshold(item, _version(item), zone) for item in thresholds]
    else:
        note = "Sarovar's settings database returned nothing, so these are its built-in limits"
        shown = [
            _threshold(
                {
                    "name": name,
                    "unit": unit,
                    "is_active": True,
                    "value": limits.get(value or ""),
                    "warn": limits.get(warning or ""),
                    "crit": limits.get(critical or ""),
                },
                "built-in",
                zone,
            )
            for name, (value, warning, critical, unit) in BUILT_IN.items()
        ]
    for rule in rules:
        values = (
            (
                f"param{i}_value",
                text(rule.get(f"param{i}_name")) or f"Parameter {i}",
                rule.get(f"param{i}_value"),
            )
            for i in (1, 2)
        )
        shown.append(
            {
                "id": rule["rule_id"],
                "kind": "rule",
                "version": _version(rule),
                "active": bool(rule["is_active"]),
                "editable": False,
                "description": notes(
                    text(rule.get("rule_name")), text(rule.get("rule_description"))
                ),
                "updated": timestamp(rule.get("updated_at"), zone),
                "updatedBy": text(rule.get("updated_by")),
                "parameters": _parameters(values, None),
            }
        )
    return shown, note


def _logged(raw: Any) -> Row:
    try:
        value = json.loads(raw) if text(raw) else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _same(old: Any, new: Any) -> bool:
    """MySQL decimals are logged as strings, so compare numbers by value."""
    return old == new or (number(old) is not None and number(old) == number(new))


def changes(
    entries: Iterable[Mapping[str, Any]], hidden: Set[str], zone: tzinfo | None = None
) -> list[Row]:
    """The change history, without the tables whose lower-case names are in `hidden`."""
    rows = []
    for entry in entries:
        kind = entry.get("entity_type")
        if kind == "user":  # Sarovar's accounts, not a policy
            continue
        if kind == "compaction" and str(entry["entity_id"]).lower() in hidden:
            continue
        old, new = _logged(entry.get("old_value")), _logged(entry.get("new_value"))
        changed = ", ".join(
            f"{key} {old[key]} -> {value}"
            for key, value in new.items()
            if key in old and not _same(old[key], value)
        )
        what = f"{entry['action']} {entry['entity_id']}"
        rows.append(
            {
                "updated": timestamp(entry.get("timestamp"), zone),
                "updatedBy": text(entry.get("username")),
                "version": None,
                "change": f"{what}: {changed}" if changed else what,
            }
        )
    return rows
