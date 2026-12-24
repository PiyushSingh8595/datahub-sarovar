"""Settings and the certificate for the encrypted connection."""

import socket
import ssl
import threading
from pathlib import Path

import pytest

from datahub_lakehouse_adapter import certificate
from datahub_lakehouse_adapter.settings import Settings, SettingsError

REQUIRED = {
    "SAROVAR_URL": "http://localhost:3000",
    "DATAHUB_SYSTEM_CLIENT_SECRET": "system-secret",
}


def test_settings() -> None:
    settings = Settings.read(
        {**REQUIRED, "SAROVAR_STREAMING_CATALOGS": "stream, kafka,"}
    )
    assert settings.streaming_catalogs == {"stream", "kafka"}
    assert settings.datahub_url == "http://localhost:8080"
    assert settings.sarovar_timezone is None
    settings = Settings.read({**REQUIRED, "SAROVAR_TIMEZONE": "Europe/Paris"})
    assert str(settings.sarovar_timezone) == "Europe/Paris"
    assert "system-secret" not in repr(settings)


@pytest.mark.parametrize(
    "changes",
    [
        {"SAROVAR_URL": "localhost:3000"},
        {"SAROVAR_CA_FILE": "ca.pem"},
        {"SAROVAR_TIMEZONE": "Nowhere/Special"},
        {"DATAHUB_SYSTEM_CLIENT_SECRET": ""},
    ],
)
def test_settings_errors_name_the_setting(changes: dict[str, str]) -> None:
    with pytest.raises(SettingsError, match=next(iter(changes))):
        Settings.read({**REQUIRED, **changes})


def test_certificate_is_valid_for_this_computer(tmp_path: Path) -> None:
    folder = tmp_path / "tls"
    certificate.ensure(folder)
    file, key = folder / certificate.CERTIFICATE, folder / certificate.KEY
    before = file.read_bytes()
    certificate.ensure(folder)
    assert file.read_bytes() == before

    server = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    server.load_cert_chain(file, key)
    trusting = ssl.create_default_context(cafile=str(file))
    for name in ("localhost", "127.0.0.1"):
        ours, theirs = socket.socketpair()

        def serve(connection: socket.socket = theirs) -> None:
            with server.wrap_socket(connection, server_side=True) as secure:
                secure.sendall(b"ok")

        thread = threading.Thread(target=serve)
        thread.start()
        with trusting.wrap_socket(ours, server_hostname=name) as secure:
            assert secure.recv(2) == b"ok"
        thread.join()
