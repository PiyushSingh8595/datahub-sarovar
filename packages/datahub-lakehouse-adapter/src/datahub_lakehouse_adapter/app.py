"""The HTTPS endpoints that DataHub's gateway calls. See LakehouseController.java."""

from __future__ import annotations

import logging
from typing import Annotated

import requests
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict

from datahub_lakehouse_adapter.content import Busy
from datahub_lakehouse_adapter.datahub import DataHub, Forbidden, Unauthenticated
from datahub_lakehouse_adapter.reports import (
    AnalysisRequest,
    ReadRequest,
    UnknownColumn,
    View,
)
from datahub_lakehouse_adapter.sarovar import Sarovar
from datahub_lakehouse_adapter.service import Lakehouse

logger = logging.getLogger(__name__)

STATUS_CODES: dict[type[Exception], int] = {
    Unauthenticated: 401,
    Forbidden: 403,
    UnknownColumn: 422,
    Busy: 429,
}


class Grant(BaseModel):
    """What the gateway wants to do. The same document in return means yes."""

    model_config = ConfigDict(extra="forbid")

    action: str
    permission: str
    actor: str
    urn: str


def _bearer(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> str:
    if credentials is None:
        raise HTTPException(401)
    return credentials.credentials


Token = Annotated[str, Depends(_bearer)]


def create_app(lakehouse: Lakehouse, datahub: DataHub, sarovar: Sarovar) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def refuse(request: Request, error: Exception) -> Response:
        return Response(status_code=STATUS_CODES[type(error)])

    for kind in STATUS_CODES:
        app.add_exception_handler(kind, refuse)

    @app.exception_handler(requests.RequestException)
    def datahub_failed(request: Request, error: requests.RequestException) -> Response:
        logger.warning("DataHub did not answer: %s", error)
        return Response(status_code=502)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "sarovar": sarovar.state}

    @app.post("/v1/authorize")
    def authorize(grant: Grant, token: Token) -> Grant:
        caller = datahub.caller(token, grant.urn or None)
        if caller.urn != grant.actor or not caller.may(grant.permission):
            raise Forbidden
        return grant

    @app.post("/v1/analysis")
    def analysis(request: AnalysisRequest, token: Token) -> JSONResponse:
        return JSONResponse(lakehouse.analyze(request, token))

    @app.post("/v1/{view}")
    def read(view: View, request: ReadRequest, token: Token) -> JSONResponse:
        return JSONResponse(lakehouse.read(view, request, token))

    return app
