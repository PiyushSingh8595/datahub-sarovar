from collections.abc import Callable, Iterator
from datetime import timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from helpers import FakeDataHub, FakeSarovar

from datahub_lakehouse_adapter.app import create_app
from datahub_lakehouse_adapter.datahub import DataHub
from datahub_lakehouse_adapter.sarovar import Sarovar
from datahub_lakehouse_adapter.service import Lakehouse


@pytest.fixture
def fake_sarovar() -> Iterator[FakeSarovar]:
    server = FakeSarovar()
    yield server
    server.close()


@pytest.fixture
def fake_datahub() -> Iterator[FakeDataHub]:
    server = FakeDataHub()
    yield server
    server.close()


@pytest.fixture
def sarovar(fake_sarovar: FakeSarovar) -> Sarovar:
    return Sarovar(fake_sarovar.url, zone=timezone(timedelta(hours=2)))


@pytest.fixture
def datahub(fake_datahub: FakeDataHub) -> DataHub:
    return DataHub(fake_datahub.url, "PROD", "__datahub_system", "system-secret")


@pytest.fixture
def client(sarovar: Sarovar, datahub: DataHub) -> TestClient:
    lakehouse = Lakehouse(sarovar, datahub, "PROD", frozenset({"stream"}))
    return TestClient(create_app(lakehouse, datahub, sarovar))


Post = Callable[..., Any]


@pytest.fixture
def post(client: TestClient) -> Post:
    """Call an endpoint as a user and return the HTTP response."""

    def call(path: str, body: dict[str, Any], user: str = "admin") -> Any:
        headers = {"Authorization": f"Bearer {user}"}
        return client.post(f"/v1/{path}", json=body, headers=headers)

    return call


@pytest.fixture
def read(post: Post, sarovar: Sarovar) -> Post:
    """Refresh Sarovar's data once, then return a page's report."""
    sarovar.refresh()

    def call(view: str, user: str = "admin", **request: Any) -> Any:
        body = {"offset": 0, "limit": 20, "filters": {}, **request}
        response = post(view, body, user)
        assert response.status_code == 200, response.text
        return response.json()

    return call
