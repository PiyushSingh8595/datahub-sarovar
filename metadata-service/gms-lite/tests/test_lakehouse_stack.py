"""The local stack with Lakehouse Operations: its settings, and the services it adds."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = REPO_ROOT / "scripts/lakehouse"
LAUNCHER = REPO_ROOT / "metadata-service/gms-lite/bin/gms-lite-stack.py"


class LakehouseStackTest(unittest.TestCase):
    def environments(self, sarovar_home: str | None, settings: str) -> dict:
        """The environment that the launcher would give each service."""
        with tempfile.TemporaryDirectory() as temporary:
            settings_file = Path(temporary) / "lakehouse.env"
            settings_file.write_text(settings)
            options = {
                "frontend_port": 9102,
                "adapter_port": 9543,
                "sarovar_port": 3100,
                "sarovar_home": sarovar_home,
                "tls": "tls",
                "trust_store": "tls/cacerts",
                "login": "jaas.conf",
                "java": "java",
                "adapter_python": "python",
                "sarovar_python": "python",
            }
            command = [sys.executable, str(LAUNCHER), "--print-env"]
            command += ["--private-opensearch", "--data-dir", temporary]
            command += ["--extension", "lakehouse_services:extension"]
            command += ["--extension-options", json.dumps(options)]
            command += ["--env-file", f"adapter:{settings_file}"]
            result = subprocess.run(
                command,
                env={**os.environ, "PYTHONPATH": str(SCRIPTS)},
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        services = json.loads(result.stdout)["gms-0"]
        return {
            role: {name: entry["value"] for name, entry in variables.items()}
            for role, variables in services.items()
        }

    def test_running_sarovar(self) -> None:
        services = self.environments(None, "SAROVAR_URL=https://sarovar.example.com\n")
        self.assertNotIn("sarovar", services)
        self.assertEqual(
            services["adapter"]["SAROVAR_URL"], "https://sarovar.example.com"
        )
        self.assertEqual(
            services["frontend"]["LAKEHOUSE_ADAPTER_URL"], "https://localhost:9543/"
        )
        self.assertEqual(services["gms"]["DATAHUB_BASE_URL"], "http://localhost:9102")

    def test_sarovar_from_source_accepts_local_connections_only(self) -> None:
        services = self.environments("sarovar", "")
        self.assertEqual(services["sarovar"]["SAROVAR_HOST"], "127.0.0.1")
        self.assertEqual(services["sarovar"]["SAROVAR_PORT"], "3100")
        self.assertEqual(services["adapter"]["SAROVAR_URL"], "http://127.0.0.1:3100")
        self.assertEqual(services["sarovar"]["NO_PROXY"], "*")

    @unittest.skipIf(sys.version_info < (3, 11), "stack.py needs Python 3.11")
    def test_unclear_settings_stop_the_start(self) -> None:
        for settings, message in (
            (
                "SAROVAR_URL=https://sarovar.example.com\nSAROVAR_HOME=sarovar\n",
                "Set only one of SAROVAR_URL and SAROVAR_HOME",
            ),
            ("SAROVAR_URL=\n", "is empty"),
        ):
            with self.subTest(settings), tempfile.TemporaryDirectory() as temporary:
                (Path(temporary) / "lakehouse.env").write_text(settings)
                command = [sys.executable, str(SCRIPTS / "stack.py"), "--data-dir"]
                result = subprocess.run(
                    [*command, temporary], capture_output=True, text=True
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    @unittest.skipIf(sys.version_info < (3, 11), "stack.py needs Python 3.11")
    def test_repository_contains_the_sarovar_to_start(self) -> None:
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        import stack

        self.assertEqual(stack.sarovar_folder(str(stack.SAROVAR)), stack.SAROVAR)


if __name__ == "__main__":
    unittest.main()
