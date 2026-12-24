#!/usr/bin/env python3
"""Build DataHub from source and run it together with Sarovar, without Docker.

It starts the Sarovar in the folder sarovar/, unless the settings file names another one.
The first run creates that settings file. Options that are not listed here go to
metadata-service/gms-lite/bin/gms-lite-stack.py, for example --skip-build or --fresh.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import runpy
import secrets
import shutil
import ssl
import subprocess
import sys
import urllib.request
import venv
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = REPO_ROOT / "metadata-service/gms-lite/bin/gms-lite-stack.py"
ADAPTER = REPO_ROOT / "packages/datahub-lakehouse-adapter"
EXAMPLE = REPO_ROOT / "scripts/lakehouse/lakehouse.env.example"
SAROVAR = REPO_ROOT / "sarovar"
# The first login of every new installation. Change it afterwards in user.props.
FIRST_LOGIN = "datahub:Uidai@12345"
WINDOWS = sys.platform == "win32"

# Git for Windows writes a small text file for each of these links to a folder.
LINKED_FOLDERS = (
    "buildSrc/src/main/java/com/linkedin/metadata/aspect/plugins/config",
    "buildSrc/src/main/java/com/linkedin/metadata/models/registry/config",
    "datahub-frontend/public",
)
LOGIN = """WHZ-Authentication {{
  security.PropertyFileLoginModule sufficient file="{users}";
}};
"""


def find_jdk() -> Path:
    home = os.environ.get("JAVA_HOME")
    java = shutil.which("java", path=str(Path(home) / "bin") if home else None)
    output = (
        subprocess.run(
            [java, "-XshowSettings:properties", "-version"],
            capture_output=True,
            text=True,
        ).stderr
        if java
        else ""
    )
    properties = dict(re.findall(r"^\s+(java\.\S+) = (.*)$", output, re.MULTILINE))
    if properties.get("java.specification.version") != "25":
        sys.exit("Install JDK 25 and set JAVA_HOME to its folder")
    return Path(properties["java.home"])


def git(*arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def prepare_windows_build() -> None:
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME") or Path.home() / ".gradle")
    if gradle_home.resolve().drive != REPO_ROOT.drive:
        sys.exit(
            f"Set GRADLE_USER_HOME to a folder on drive {REPO_ROOT.drive}. The build fails "
            "when Gradle's cache and the source code are on different drives"
        )
    # The web build's scripts are written for a Unix shell.
    bash = Path(git("--exec-path")).parents[2] / "bin/bash.exe"
    os.environ["npm_config_script_shell"] = str(bash)
    # Set for Docker by some users, it would give Node paths such as /d/datahub.
    os.environ.pop("MSYS_NO_PATHCONV", None)
    for name in LINKED_FOLDERS:
        link_folder(name)


def link_folder(name: str) -> None:
    if sys.platform != "win32":
        return
    import _winapi

    link = REPO_ROOT / name
    target = (link.parent / git("show", f":{name}")).resolve()
    if link.resolve() == target:
        return
    if link.is_file():
        link.unlink()
    elif os.path.lexists(link):
        os.rmdir(link)  # a junction from before the clone was moved
    _winapi.CreateJunction(str(target), str(link))
    # Keep the junction out of git status and commits.
    git("update-index", "--skip-worktree", name)
    exclude = REPO_ROOT / git("rev-parse", "--git-path", "info/exclude")
    if f"/{name}/" not in exclude.read_text().splitlines():
        with exclude.open("a") as file:
            file.write(f"/{name}/\n")


def python_environment(folder: Path, *packages: str) -> Path:
    """Install the packages in a virtual environment and return its interpreter."""
    python = folder / ("Scripts/python.exe" if WINDOWS else "bin/python")
    pip = [str(python), "-m", "pip"]
    if (
        not python.exists()
        or subprocess.run([*pip, "--version"], capture_output=True).returncode
    ):
        print(f"Installing Python packages in {folder}", flush=True)
        venv.create(folder, with_pip=True, clear=True)
    subprocess.run(
        [*pip, "install", "--quiet", "--disable-pip-version-check", *packages],
        check=True,
    )
    return python


def adapter_requirements() -> list[str]:
    import tomllib

    project = tomllib.loads((ADAPTER / "pyproject.toml").read_text())["project"]
    return project["dependencies"]


def check_settings(python: Path, settings: dict[str, str], file: Path) -> None:
    """Stop before the long build if the adapter would reject the settings after it."""
    given_by_the_stack = {
        "SAROVAR_URL": "http://localhost",
        "DATAHUB_SYSTEM_CLIENT_SECRET": "generated",
    }
    result = subprocess.run(
        [python, "-m", "datahub_lakehouse_adapter", "--check"],
        env={
            **os.environ,
            **given_by_the_stack,
            **{name: value for name, value in settings.items() if value},
            "PYTHONPATH": str(ADAPTER / "src"),
        },
        stderr=subprocess.PIPE,
        text=True,
    )
    if result.returncode:
        sys.exit(f"{file}: {result.stderr.strip()}")


def sarovar_folder(value: str) -> Path:
    folder = Path(value).expanduser().resolve()
    for name in ("run_server.py", "requirements.txt"):
        if not (folder / name).is_file():
            sys.exit(
                f"SAROVAR_HOME must be Sarovar's folder, but {folder} has no {name}"
            )
    return folder


def create_private(file: Path, content: str) -> None:
    """Create a file that only this user can read, unless it exists."""
    if not file.exists():
        with open(os.open(file, os.O_CREAT | os.O_WRONLY, 0o600), "w") as output:
            output.write(content)


def create_trust_store(jdk: Path, certificate: Path, store: Path) -> None:
    """Java's own certificate authorities plus the adapter's certificate."""
    shutil.copyfile(jdk / "lib/security/cacerts", store)
    subprocess.run(
        [jdk / "bin/keytool", "-importcert", "-noprompt"]
        + ["-alias", "lakehouse-adapter", "-file", certificate]
        + ["-keystore", store, "-storepass", "changeit"],
        capture_output=True,
        check=True,
    )


def main() -> None:
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11 or later is needed")
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path.home() / ".datahub/lakehouse",
        help="folder for settings, data and logs (default: %(default)s)",
    )
    parser.add_argument(
        "--port", type=int, default=9002, help="DataHub's port (default: %(default)s)"
    )
    parser.add_argument(
        "--adapter-port", type=int, default=9443, help="default: %(default)s"
    )
    parser.add_argument(
        "--sarovar-port",
        type=int,
        default=3000,
        help="port of the Sarovar that this starts (default: %(default)s)",
    )
    args, launcher_arguments = parser.parse_known_args()

    sys.path.insert(0, str(LAUNCHER.parent))
    from _env_layers import read_env_file

    data = args.data_dir.expanduser().resolve()
    if WINDOWS and not str(data).isascii():
        sys.exit("Use --data-dir with a folder whose path has only English letters")
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    settings_file = data / "lakehouse.env"
    if not settings_file.exists():
        create_private(settings_file, EXAMPLE.read_text(encoding="utf-8"))
    settings = read_env_file(settings_file)
    home, url = settings.get("SAROVAR_HOME"), settings.get("SAROVAR_URL")
    if home and url:
        sys.exit(
            f"Set only one of SAROVAR_URL and SAROVAR_HOME in {settings_file}, then run this again"
        )
    if "SAROVAR_URL" in settings and not url:
        sys.exit(
            f"SAROVAR_URL in {settings_file} is empty. Fill it in, or put a # in front of it"
        )
    sarovar_home = None if url else sarovar_folder(home or str(SAROVAR))
    print(f"Using the Sarovar at {url or sarovar_home}", flush=True)
    config_files = ("config.local.yaml", "config.yaml", "config/config.yaml")
    if sarovar_home == SAROVAR and not (
        settings.get("SAROVAR_CONFIG_FILE")
        or any((SAROVAR / name).exists() for name in config_files)
    ):
        print(
            "Sarovar has no config.local.yaml, so it only knows the servers in "
            f"{settings_file}. See sarovar/config.example.yaml",
            flush=True,
        )

    jdk = find_jdk()
    os.environ["JAVA_HOME"] = str(jdk)
    if WINDOWS and "--skip-build" not in launcher_arguments:
        prepare_windows_build()

    python = python_environment(data / "adapter-python", *adapter_requirements())
    check_settings(python, settings, settings_file)
    options: dict[str, str | int | None] = {
        "frontend_port": args.port,
        "adapter_port": args.adapter_port,
        "sarovar_port": args.sarovar_port,
        "sarovar_home": str(sarovar_home) if sarovar_home else None,
        "java": str(jdk / "bin/java"),
        "adapter_python": str(python),
        "login": str(data / "jaas.conf"),
        "tls": str(data / "tls"),
        "trust_store": str(data / "tls/cacerts"),
    }
    environment_files = [f"adapter:{settings_file}", f"frontend:{data / 'secret.env'}"]
    if sarovar_home:
        if sys.version_info >= (3, 13):
            sys.exit("Run this with Python 3.11 or 3.12, which Sarovar's packages need")
        options["sarovar_python"] = str(
            python_environment(
                data / "sarovar-python", "-r", str(sarovar_home / "requirements.txt")
            )
        )
        environment_files.append(f"sarovar:{settings_file}")

    subprocess.run(
        [python, "-m", "datahub_lakehouse_adapter.certificate", data / "tls"],
        env={**os.environ, "PYTHONPATH": str(ADAPTER / "src")},
        check=True,
    )
    certificate = data / "tls/adapter.crt"
    create_trust_store(jdk, certificate, data / "tls/cacerts")

    users = data / "user.props"
    create_private(users, f"{FIRST_LOGIN}\n")
    (data / "jaas.conf").write_text(
        LOGIN.format(users=users.as_posix()), encoding="utf-8"
    )
    create_private(data / "secret.env", f"DATAHUB_SECRET={secrets.token_hex(32)}\n")

    # The launcher checks its services through urllib: trust the adapter, and use no proxy.
    urllib.request.install_opener(
        urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(
                context=ssl.create_default_context(cafile=str(certificate))
            ),
        )
    )
    os.environ.setdefault("EMBEDDED_OPENSEARCH_HEAP", "1g")
    sys.argv = [
        str(LAUNCHER),
        *("--data-dir", str(data / "stack"), "--private-opensearch"),
        *("--extension", "lakehouse_services:extension"),
        *("--extension-options", json.dumps(options)),
        *(part for file in environment_files for part in ("--env-file", file)),
        *launcher_arguments,
    ]
    runpy.run_path(str(LAUNCHER), run_name="__main__")


if __name__ == "__main__":
    main()
