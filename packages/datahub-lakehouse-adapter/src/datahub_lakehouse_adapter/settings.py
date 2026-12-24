"""Settings from environment variables. README.md describes them."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class SettingsError(ValueError):
    pass


def _url(environ: Mapping[str, str], name: str, default: str = "") -> str:
    value = environ.get(name, "").strip() or default
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SettingsError(f"{name} must be an address such as http://localhost:3000")
    return value


def _file(environ: Mapping[str, str], name: str) -> Path | None:
    value = environ.get(name, "").strip()
    path = Path(value).expanduser()
    if value and not (path.is_absolute() and path.is_file()):
        raise SettingsError(f"{name} must be the full path of an existing file")
    return path if value else None


def _zone(environ: Mapping[str, str], name: str) -> ZoneInfo | None:
    value = environ.get(name, "").strip()
    try:
        return ZoneInfo(value) if value else None
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise SettingsError(f"{name} must be a name such as Europe/Paris") from None


@dataclass(frozen=True)
class Settings:
    sarovar_url: str
    sarovar_ca_file: Path | None
    sarovar_timezone: ZoneInfo | None  # None for this computer's
    streaming_catalogs: frozenset[str]
    datahub_url: str
    system_client_id: str
    system_client_secret: str = field(repr=False)
    dataset_environment: str
    register_tables: bool
    host: str
    port: int
    tls_folder: Path

    @classmethod
    def read(cls, environ: Mapping[str, str]) -> Settings:
        def value(name: str, default: str = "") -> str:
            return environ.get(name, "").strip() or default

        catalogs = value("SAROVAR_STREAMING_CATALOGS").split(",")
        settings = cls(
            sarovar_url=_url(environ, "SAROVAR_URL"),
            sarovar_ca_file=_file(environ, "SAROVAR_CA_FILE"),
            sarovar_timezone=_zone(environ, "SAROVAR_TIMEZONE"),
            streaming_catalogs=frozenset(name.strip() for name in catalogs) - {""},
            datahub_url=_url(environ, "DATAHUB_GMS_URL", "http://localhost:8080"),
            system_client_id=value("DATAHUB_SYSTEM_CLIENT_ID", "__datahub_system"),
            system_client_secret=value("DATAHUB_SYSTEM_CLIENT_SECRET"),
            dataset_environment=value("LAKEHOUSE_DATASET_ENV", "PROD"),
            register_tables=value("LAKEHOUSE_REGISTER_TABLES", "true").lower()
            == "true",
            host=value("LAKEHOUSE_ADAPTER_HOST", "127.0.0.1"),
            port=int(value("LAKEHOUSE_ADAPTER_PORT", "9443")),
            tls_folder=Path(value("LAKEHOUSE_ADAPTER_TLS_DIR", "tls")),
        )
        if settings.register_tables and not settings.system_client_secret:
            raise SettingsError(
                "Set DATAHUB_SYSTEM_CLIENT_SECRET so that Sarovar's tables can be added to "
                "DataHub, or set LAKEHOUSE_REGISTER_TABLES=false"
            )
        return settings
