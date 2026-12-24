"""Run the adapter: python -m datahub_lakehouse_adapter [--check]"""

from __future__ import annotations

import logging
import os
import sys
import threading

import uvicorn

from datahub_lakehouse_adapter import certificate
from datahub_lakehouse_adapter.app import create_app
from datahub_lakehouse_adapter.datahub import DataHub
from datahub_lakehouse_adapter.sarovar import HealthRun, Sarovar
from datahub_lakehouse_adapter.service import Lakehouse
from datahub_lakehouse_adapter.settings import Settings, SettingsError


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        settings = Settings.read(os.environ)
    except SettingsError as error:
        sys.exit(f"{error}")
    if sys.argv[1:] == ["--check"]:  # only the settings
        return
    certificate.ensure(settings.tls_folder)
    sarovar = Sarovar(
        settings.sarovar_url, settings.sarovar_ca_file, settings.sarovar_timezone
    )
    datahub = DataHub(
        settings.datahub_url,
        settings.dataset_environment,
        settings.system_client_id,
        settings.system_client_secret,
    )
    lakehouse = Lakehouse(
        sarovar, datahub, settings.dataset_environment, settings.streaming_catalogs
    )

    def refreshed(run: HealthRun) -> None:
        if settings.register_tables:
            datahub.register(run.records)

    threading.Thread(
        target=sarovar.refresh_forever, args=(refreshed,), daemon=True
    ).start()
    uvicorn.run(
        create_app(lakehouse, datahub, sarovar),
        host=settings.host,
        port=settings.port,
        ssl_certfile=str(settings.tls_folder / certificate.CERTIFICATE),
        ssl_keyfile=str(settings.tls_folder / certificate.KEY),
    )
    logging.shutdown()
    os._exit(0)  # Python would otherwise wait for unfinished requests to Sarovar


if __name__ == "__main__":
    main()
