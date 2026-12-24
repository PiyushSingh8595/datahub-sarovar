"""The services that Lakehouse Operations adds to the Docker-free stack.

stack.py prepares the files they use. Their environment is in env/extensions/lakehouse/.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from extensions.datahub_local_extension import (
    Build,
    Context,
    Description,
    LocalExtension,
    Service,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND = REPO_ROOT / "datahub-frontend/build/stage/main"


class LakehouseServices(LocalExtension):
    id = "lakehouse"
    schema_version = 1

    def describe(self, options: Mapping[str, Any]) -> Description:
        ports = {
            "adapter": options["adapter_port"],
            "frontend": options["frontend_port"],
        }
        if options["sarovar_home"]:
            ports["sarovar"] = options["sarovar_port"]
        return Description(
            port_bases=ports,
            builds=(Build(":datahub-frontend:stage", FRONTEND),),
            # A daemon would keep the memory that the stack needs.
            build_arguments=("--no-daemon",),
            layer_dirs=(REPO_ROOT / "env/extensions/lakehouse/docker-free",),
            protected_keys=("DATAHUB_BASE_URL", "DATAHUB_GMS_URL"),
        )

    def placeholders(self, ctx: Context) -> Mapping[str, str]:
        return {
            "GMS_LITE_PLAY_PORT": str(ctx.options["frontend_port"]),
            "GMS_LITE_ADAPTER_PORT": str(ctx.options["adapter_port"]),
            "GMS_LITE_SAROVAR_PORT": str(ctx.options["sarovar_port"]),
            "GMS_LITE_TLS_DIR": str(ctx.options["tls"]),
        }

    def services(self, ctx: Context) -> tuple[Service, ...]:
        options, ports = ctx.options, ctx.ports
        adapter = Service(
            role="adapter",
            argv=(str(options["adapter_python"]), "-m", "datahub_lakehouse_adapter"),
            cwd=ctx.data_dir,
            ports=("adapter",),
            readiness_url=f"https://127.0.0.1:{ports['adapter']}/health",
        )
        frontend = Service(
            role="frontend",
            argv=(
                str(options["java"]),
                "-Xmx512m",
                f"-Dhttp.port={ports['frontend']}",
                "-Dhttp.address=127.0.0.1",
                "-Dpidfile.path=/dev/null",
                f"-Djava.security.auth.login.config={options['login']}",
                f"-Djavax.net.ssl.trustStore={options['trust_store']}",
                "-Djavax.net.ssl.trustStorePassword=changeit",
                "-cp",
                "lib/*",
                "play.core.server.ProdServerStart",
            ),
            cwd=FRONTEND,
            ports=("frontend",),
            readiness_url=f"http://127.0.0.1:{ports['frontend']}/admin",
        )
        if not options["sarovar_home"]:
            return adapter, frontend
        sarovar = Service(
            role="sarovar",
            argv=(str(options["sarovar_python"]), "run_server.py"),
            cwd=Path(str(options["sarovar_home"])),
            ports=("sarovar",),
            readiness_url=f"http://127.0.0.1:{ports['sarovar']}/api/health",
            required=False,  # DataHub's pages then say that Sarovar does not answer
        )
        return sarovar, adapter, frontend

    def after_ready(self, ctx: Context) -> None:
        print(
            f"\nDataHub is ready: http://localhost:{ctx.ports['frontend']}/lakehouse"
            "\nPress Ctrl+C to stop it.\n",
            flush=True,
        )


extension = LakehouseServices()
