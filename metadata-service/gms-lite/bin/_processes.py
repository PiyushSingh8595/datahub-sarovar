"""File locks and service process groups on POSIX and Windows (stdlib only).

Windows cannot signal a process group. There, each service gets a hidden console of its own: Ctrl+C sent
to that console reaches the service and its children, and a JVM shuts down as it does for SIGTERM.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import IO, TextIO

WINDOWS = sys.platform == "win32"
STOP_TIMEOUT_SECONDS = 30

if sys.platform == "win32":
    import ctypes
    import msvcrt
    import struct
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32")
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    _kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)

    # Windows ends the job's processes when the launcher's handle closes, so closing its window
    # cannot leave hidden services running.
    _job = _kernel32.CreateJobObjectW(None, None)
    _limits = ctypes.create_string_buffer(144)  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    struct.pack_into("<L", _limits, 16, 0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    _kernel32.SetInformationJobObject(_job, 9, _limits, len(_limits))

    # A process can only send Ctrl+C to its own console, so a helper joins the service's.
    _SEND_CTRL_C = """
import ctypes, sys
kernel32 = ctypes.WinDLL("kernel32")
kernel32.FreeConsole()
if not kernel32.AttachConsole(int(sys.argv[1])):
    sys.exit(1)
kernel32.SetConsoleCtrlHandler(None, True)
kernel32.GenerateConsoleCtrlEvent(0, 0)
"""

    def lock(stream: TextIO) -> None:
        """Lock the file until it is closed. Raises BlockingIOError if another process has it."""
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise BlockingIOError(*error.args) from error

    def start_group(
        command: Sequence[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        stdout: IO[str] | int,
        stderr: IO[str] | int,
    ) -> subprocess.Popen[str]:
        # Services inherit whether Ctrl+C is ignored, so stop ignoring it first.
        _kernel32.SetConsoleCtrlHandler(None, False)
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdout=stdout,
            stderr=stderr,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        _kernel32.AssignProcessToJobObject(_job, int(process._handle))
        return process

    def identity(pid: int) -> str:
        return ""

    def stop_group(child: subprocess.Popen[str]) -> None:
        if child.poll() is not None:
            return
        subprocess.run(
            [sys.executable, "-c", _SEND_CTRL_C, str(child.pid)],
            creationflags=subprocess.DETACHED_PROCESS,
            check=False,
        )
        try:
            child.wait(timeout=STOP_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(child.pid)],
                capture_output=True,
                check=False,
            )
            child.wait(timeout=5)

else:
    import fcntl

    def lock(stream: TextIO) -> None:
        """Lock the file until it is closed. Raises BlockingIOError if another process has it."""
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def start_group(
        command: Sequence[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        stdout: IO[str] | int,
        stderr: IO[str] | int,
    ) -> subprocess.Popen[str]:
        return subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdout=stdout,
            stderr=stderr,
            text=True,
            start_new_session=True,
        )

    def identity(pid: int) -> str:
        return subprocess.run(
            ["ps", "-ww", "-p", str(pid), "-o", "lstart=,command="],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()

    def stop_group(child: subprocess.Popen[str]) -> None:
        try:
            os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            child.wait(timeout=STOP_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=5)
        # A wrapper may have exited while a grandchild ignored SIGTERM.
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
