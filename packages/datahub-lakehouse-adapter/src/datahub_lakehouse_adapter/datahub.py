"""DataHub's side: who is calling, what they may see, and datasets for Sarovar's tables."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from collections.abc import Callable, Hashable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, TypeVar

import requests

from datahub_lakehouse_adapter.tables import Dataset
from datahub_lakehouse_adapter.values import Row

logger = logging.getLogger(__name__)

PLATFORM = "urn:li:dataPlatform:iceberg"
PREFIX = f"urn:li:dataset:({PLATFORM},"
PAGE = 500
BATCH = 100

ME = """me {
    corpUser { urn }
    platformPrivileges { viewAnalytics manageIdentities }
  }"""
CALLER = f"query caller {{ {ME} }}"
CALLER_AND_DATASET = f"""query caller($urn: String!) {{
  {ME}
  dataset(urn: $urn) {{
    exists
    env
    status {{ removed }}
    privileges {{ canViewQueries canViewDatasetUsage }}
  }}
}}"""
DATASETS = f"""query datasets($scroll: String, $removed: Boolean!) {{
  scrollAcrossEntities(input: {{
    types: [DATASET], query: "*", count: {PAGE}, scrollId: $scroll
    orFilters: [{{ and: [{{ field: "platform", values: ["{PLATFORM}"] }}] }}]
    searchFlags: {{ skipAggregates: true, skipHighlighting: true, includeSoftDeleted: $removed }}
    sortInput: {{ sortCriteria: [{{ field: "urn", sortOrder: ASCENDING }}] }}
  }}) {{
    nextScrollId
    searchResults {{ entity {{ urn ... on Dataset {{
      env
      domain {{ domain {{ urn properties {{ name }} }} }}
      ownership {{ owners {{ owner {{
        ... on CorpUser {{ urn username properties {{ displayName fullName }} }}
        ... on CorpGroup {{ urn name properties {{ displayName }} }}
      }} }} }}
    }} }} }}
  }}
}}"""


class Unauthenticated(Exception):
    """DataHub rejected the caller's token."""


class Forbidden(Exception):
    """The caller may not do this."""


@dataclass(frozen=True)
class Caller:
    urn: str
    platform: Mapping[str, bool]
    dataset: Mapping[str, bool] | None  # None unless they may see the requested dataset

    def may(self, permission: str) -> bool:
        action, _, scope = permission.partition(".")
        if action == "analyze":  # an analysis needs access to the page it explains
            pages = {"queries": "viewQueries", "users": "viewUsers"}
            action, scope = pages.get(scope, "viewMetrics"), "dataset"
        if scope not in ("dataset", "organization"):
            return False
        usage = queries = self.platform["viewAnalytics"]
        if scope == "dataset":
            if self.dataset is None:
                return False
            usage = self.dataset["canViewDatasetUsage"]
            queries = usage and self.dataset["canViewQueries"]
        return {
            "viewMetrics": True,
            "viewMaintenance": True,
            "viewQueries": queries,
            # This page shows what each person runs, so it is for people who manage users.
            "viewUsers": usage and self.platform["manageIdentities"],
            "viewPolicies": usage and scope == "organization",
        }.get(action, False)


Kept = TypeVar("Kept")


class Cache:
    """Keeps results for a few seconds, because one page asks for the same ones repeatedly."""

    def __init__(self, seconds: float) -> None:
        self._seconds = seconds
        self._lock = threading.Lock()
        self._values: dict[Hashable, tuple[float, Any]] = {}

    def get(self, key: Hashable, load: Callable[[], Kept]) -> Kept:
        now = time.monotonic()
        with self._lock:
            self._values = {
                name: value for name, value in self._values.items() if value[0] > now
            }
            if key in self._values:
                return self._values[key][1]
        value = load()
        with self._lock:
            self._values[key] = (time.monotonic() + self._seconds, value)
        return value


def _hidden(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class DataHub:
    def __init__(
        self, url: str, environment: str, client_id: str, client_secret: str
    ) -> None:
        self._url = url.rstrip("/")
        self._environment = environment
        # The system authenticator expects a clear-text id:secret after Basic.
        self._system = f"Basic {client_id}:{client_secret}"
        self._session = requests.Session()
        self._session.trust_env = False  # an internal service, so never use a proxy
        self._callers = Cache(15)
        self._datasets = Cache(60)

    def _graphql(self, authorization: str, query: str, timeout: float, **values: Any):
        response = self._session.post(
            f"{self._url}/api/graphql",
            json={"query": query, "variables": values},
            headers={"Authorization": authorization},
            timeout=timeout,
        )
        if response.status_code == 401:
            raise Unauthenticated
        response.raise_for_status()
        answer = response.json()
        if answer.get("errors"):
            raise RuntimeError(f"DataHub query failed: {answer['errors'][0]}")
        return answer["data"]

    def caller(self, token: str, urn: str | None) -> Caller:
        def load() -> Caller:
            query, values = (CALLER_AND_DATASET, {"urn": urn}) if urn else (CALLER, {})
            data = self._graphql(f"Bearer {token}", query, 3.5, **values)
            me, dataset = data["me"], data.get("dataset") or {}
            if me is None:
                raise Forbidden
            # DataHub blanks the fields of a dataset that the caller may not see.
            visible = dataset.get("exists") and dataset.get("env")
            return Caller(
                me["corpUser"]["urn"],
                me["platformPrivileges"],
                dataset["privileges"] if visible else None,
            )

        return self._callers.get((_hidden(token), urn), load)

    def table_name(self, urn: str) -> str | None:
        """The catalog.schema.table a dataset stands for, or None in another environment."""
        name, _, environment = (
            urn.removeprefix(PREFIX).removesuffix(")").rpartition(",")
        )
        matches = urn.startswith(PREFIX) and environment == self._environment
        return name if matches else None

    def _scroll(
        self, authorization: str, removed: bool = False
    ) -> dict[str, Dataset | None]:
        found: dict[str, Dataset | None] = {}
        scroll = None
        while True:
            page = self._graphql(
                authorization, DATASETS, 10, scroll=scroll, removed=removed
            )["scrollAcrossEntities"]
            for result in page["searchResults"]:
                entity = result["entity"]
                name = self.table_name(entity["urn"])
                if name:
                    found[name] = _dataset(entity) if entity.get("env") else None
            scroll = page["nextScrollId"]
            if scroll is None:
                return found

    def datasets(self, token: str) -> dict[str, Dataset | None]:
        """Iceberg datasets by table name, with None for those the caller may not see."""
        return self._datasets.get(
            _hidden(token), lambda: self._scroll(f"Bearer {token}")
        )

    def hidden(self, token: str) -> set[str]:
        """The lower-case names of Iceberg tables that the caller may not see."""
        datasets = self.datasets(token)
        return {name.lower() for name, dataset in datasets.items() if dataset is None}

    def register(self, records: Iterable[Mapping[str, Any]]) -> None:
        """Create datasets for Sarovar's tables that DataHub doesn't have, without columns.

        Datasets that someone deleted from DataHub stay deleted.
        """
        known = self._scroll(self._system, removed=True)
        missing = [
            record
            for record in records
            if record["full_table_name"] not in known and _registrable(record)
        ]
        containers: dict[str, Row] = {}
        datasets = []
        for record in missing:
            container = self._container(record["catalog_name"], record["schema_name"])
            containers[container["urn"]] = container
            datasets.append(self._entity(record, container["urn"]))
        self._create("container", list(containers.values()))
        added = self._create("dataset", datasets)
        if added:
            logger.info("Added %s Sarovar tables to DataHub", added)

    def _create(self, kind: str, entities: list[Row]) -> int:
        """Create the entities that DataHub doesn't have, and never change one that it has.

        Its search index can lag behind, so ask for the entities themselves.
        """
        added = 0
        for start in range(0, len(entities), BATCH):
            batch = entities[start : start + BATCH]
            wanted = [
                {"urn": entity["urn"], "status": {}, f"{kind}Properties": {}}
                for entity in batch
            ]
            answer = self._entities(f"{kind}/batchGet", wanted)
            found = {entity["urn"] for entity in answer}
            new = [entity for entity in batch if entity["urn"] not in found]
            if new:
                self._entities(kind, new)
            added += len(new)
        return added

    def _entities(self, path: str, body: list[Row]) -> list[Row]:
        response = self._session.post(
            f"{self._url}/openapi/v3/entity/{path}",
            params={"async": "false"},
            json=body,
            headers={"Authorization": self._system},
            timeout=60,
        )
        response.raise_for_status()
        return response.json()

    def _container(self, catalog: str, schema: str) -> Row:
        # The URN that DataHub's own Iceberg ingestion gives the same schema.
        key = {"instance": catalog, "namespace": schema, "platform": "iceberg"}
        source = json.dumps(key, sort_keys=True, separators=(",", ":"))
        guid = hashlib.md5(source.encode(), usedforsecurity=False).hexdigest()
        return _aspects(
            f"urn:li:container:{guid}",
            catalog,
            [],
            subTypes={"typeNames": ["Namespace"]},
            containerProperties={
                "name": schema,
                "qualifiedName": schema,
                "env": self._environment,
                "customProperties": {},
            },
        )

    def _entity(self, record: Mapping[str, Any], container: str) -> Row:
        name = record["full_table_name"]
        return _aspects(
            f"{PREFIX}{name},{self._environment})",
            record["catalog_name"],
            [{"id": container, "urn": container}],
            subTypes={"typeNames": ["Table"]},
            container={"container": container},
            datasetProperties={
                "name": record["table_name"],
                "qualifiedName": name,
                "customProperties": {"createdBy": "datahub-lakehouse-adapter"},
                "tags": [],
            },
        )


def _dataset(entity: Row) -> Dataset:
    domain = (entity.get("domain") or {}).get("domain") or {}
    names = set()
    for item in (entity.get("ownership") or {}).get("owners") or []:
        owner = item["owner"]
        properties = owner.get("properties") or {}
        names |= {
            owner.get("urn"),
            owner.get("username"),
            owner.get("name"),
            properties.get("displayName"),
            properties.get("fullName"),
        }
    return Dataset(
        urn=entity["urn"],
        domain=(domain.get("properties") or {}).get("name"),
        domain_urn=domain.get("urn"),
        owners=frozenset(name.lower() for name in names if name),
    )


def _registrable(record: Mapping[str, Any]) -> bool:
    """The collector skips what isn't an Iceberg table. Only plain names make a valid URN."""
    parts = [record.get(key) for key in ("catalog_name", "schema_name", "table_name")]
    return record.get("health") != "SKIPPED" and all(
        isinstance(part, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", part)
        for part in parts
    )


def _aspects(urn: str, catalog: str, path: list[Row], **aspects: Row) -> Row:
    instance = f"urn:li:dataPlatformInstance:({PLATFORM},{catalog})"
    aspects["status"] = {"removed": False}
    aspects["dataPlatformInstance"] = {"platform": PLATFORM, "instance": instance}
    aspects["browsePathsV2"] = {"path": [{"id": instance, "urn": instance}, *path]}
    return {"urn": urn, **{name: {"value": value} for name, value in aspects.items()}}
