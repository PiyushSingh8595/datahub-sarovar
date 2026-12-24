"""Checks on real processes that must hold on both POSIX and Windows."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

BIN_DIR = Path(__file__).resolve().parents[1] / "bin"
sys.path.insert(0, str(BIN_DIR))
from _processes import lock, start_group, stop_group  # noqa: E402

# Prints a line when it is told to stop, and leaves a grandchild that never exits by itself.
SERVICE = """
import subprocess, sys, time, signal
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stderr=subprocess.DEVNULL)
def stop(*args):
    print("stopping", flush=True)
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
print("ready", flush=True)
while True:
    time.sleep(0.1)
"""


class ProcessesTest(unittest.TestCase):
    def test_service_shuts_down_cleanly_when_stopped(self) -> None:
        child = start_group(
            [sys.executable, "-c", SERVICE],
            cwd=Path.cwd(),
            env=dict(os.environ),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        assert child.stdout is not None
        with child.stdout as output:
            self.assertEqual(output.readline().strip(), "ready")
            started = time.monotonic()
            stop_group(child)
            self.assertLess(time.monotonic() - started, 20)
            # Reaching the end of the output also proves that the grandchild, which shares it, is gone.
            self.assertEqual(output.read().split(), ["stopping"])
        self.assertEqual(child.returncode, 0)

    @unittest.skipUnless(hasattr(signal, "SIGHUP"), "Windows has no SIGHUP")
    def test_closed_terminal_stops_the_services(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            service = Path(temporary) / "service"
            script = f"""
import importlib.util, os, pathlib, sys, time
sys.path.insert(0, {str(BIN_DIR)!r})
spec = importlib.util.spec_from_file_location("stack", {str(BIN_DIR / "gms-lite-stack.py")!r})
stack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stack)
def run_stack(args, processes):
    log = pathlib.Path({str(service)!r} + ".log")
    child = processes.start([sys.executable, "-c", "import time; time.sleep(60)"], dict(os.environ), log)
    pathlib.Path({str(service)!r} + ".new").write_text(str(child.pid))
    os.replace({str(service)!r} + ".new", {str(service)!r})
    time.sleep(60)
stack.run_stack = run_stack
sys.argv = ["stack", "--data-dir", {temporary!r}, "--private-opensearch"]
stack.main()
"""
            launcher = subprocess.Popen(
                [sys.executable, "-c", script], stderr=subprocess.PIPE, text=True
            )
            deadline = time.monotonic() + 20
            while not service.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            launcher.send_signal(signal.SIGHUP)
            _, errors = launcher.communicate(timeout=20)
            self.assertEqual(launcher.returncode, 0, errors)
            with self.assertRaises(ProcessLookupError):
                os.kill(int(service.read_text()), 0)

    def test_lock_excludes_other_processes_until_closed(self) -> None:
        script = (
            f"import sys; sys.path.insert(0, {str(BIN_DIR)!r}); from _processes import lock\n"
            "try:\n    lock(open(sys.argv[1], 'w')); print('free')\n"
            "except BlockingIOError:\n    print('taken')\n"
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lock"

            def attempt() -> str:
                command = [sys.executable, "-c", script, str(path)]
                return subprocess.run(
                    command, capture_output=True, text=True, check=True
                ).stdout.strip()

            with path.open("w") as stream:
                lock(stream)
                self.assertEqual(attempt(), "taken")
            self.assertEqual(attempt(), "free")

    def test_port_in_use_is_reported(self) -> None:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            script = (
                "import importlib.util, sys\n"
                f"sys.path.insert(0, {str(BIN_DIR)!r})\n"
                f"spec = importlib.util.spec_from_file_location('stack', {str(BIN_DIR / 'gms-lite-stack.py')!r})\n"
                "stack = importlib.util.module_from_spec(spec); spec.loader.exec_module(stack)\n"
                f"stack.ensure_ports_available([{port}])\n"
            )
            result = subprocess.run(
                [sys.executable, "-c", script], capture_output=True, text=True
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"port {port} is in use", result.stderr)


if __name__ == "__main__":
    unittest.main()
