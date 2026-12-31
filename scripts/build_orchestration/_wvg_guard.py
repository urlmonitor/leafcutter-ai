"""
MODULE: scripts/build_orchestration/_wvg_guard.py
GOAL: The small guard program every test run and inner step of the wrong-version gate is started
    through: it closes itself in first, then starts the real command, so that ending the guard ends
    every process the command started (TQ-500g-1-xxiv).
BUSINESS CONTEXT: Stopping only the direct child misses a process whose parent has already ended,
    and a virtual environment's python.exe on Windows is itself a launcher with a child.
ARCHITECTURE: ``python -I -S _wvg_guard.py <command> [args...]``; the command inherits the three standard
    streams and the guard returns its exit code (on Linux and macOS, a command a signal killed makes
    the guard end by that same signal, after it has stopped everything). Windows: the guard puts itself in a new Job Object
    with kill-on-job-close before it starts the child. Linux and macOS: the child gets a new session;
    stopping sends SIGTERM and, after a short grace, SIGKILL to the group, then stops whatever still
    carries the guard's marker variable. It also stops when its parent ends. Standard library only.
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import time
import uuid

_LOG = logging.getLogger("wrong_version_gate")
CANNOT_START = "leafcutter-guard: cannot start"
CANNOT_START_CODE = 126
GRACE_SECONDS = 5.0
_MARK = "LEAFCUTTER_GATE_MARK_"
_KILL_ON_JOB_CLOSE = 0x2000
_EXTENDED_LIMITS = 9
_PR_SET_PDEATHSIG = 1
_PR_SET_DUMPABLE = 4
_JOBS: list[int] = []  # the handles stay open for the life of the process


def enclose() -> None:
    """Windows: put this process in a new job whose members all end when this process ends."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("per_process_time", ctypes.c_int64), ("per_job_time", ctypes.c_int64),
                    ("flags", wintypes.DWORD), ("min_set", ctypes.c_size_t), ("max_set", ctypes.c_size_t),
                    ("active", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
                    ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t),
                    ("peak_job", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    job = kernel.CreateJobObjectW(None, None)
    limits = Extended()
    limits.basic.flags = _KILL_ON_JOB_CLOSE
    closed_in = (job and kernel.SetInformationJobObject(job, _EXTENDED_LIMITS, ctypes.byref(limits),
                                                        ctypes.sizeof(limits))
                 and kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()))
    if not closed_in:
        _LOG.warning("no job object (error %s): processes left behind are not stopped", ctypes.get_last_error())
        return
    _JOBS.append(job)


def _die_with_parent() -> None:
    """Linux: ask for SIGTERM when the parent ends."""
    if not sys.platform.startswith("linux"):
        return
    import ctypes

    if ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_PDEATHSIG, signal.SIGTERM) != 0:
        _LOG.warning("no parent-death signal (errno %s)", ctypes.get_errno())


def _marked(mark: str) -> list[int]:
    """The processes whose environment carries *mark* (Linux ``/proc``, macOS ``ps``)."""
    found: list[int] = []
    if os.path.isdir("/proc"):
        wanted = f"{mark}=1".encode()
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                with open(f"/proc/{name}/environ", "rb") as fh:
                    environ = fh.read().split(b"\0")
            except OSError:  # gone meanwhile, or another user's process
                continue
            if wanted in environ:
                found.append(int(name))
    else:
        # macOS shows the environment with -E (-e there only selects every process).
        flags = "-axEww" if sys.platform == "darwin" else "-axeww"
        try:
            listed = subprocess.run(["ps", flags, "-o", "pid=,command="], capture_output=True, text=True,
                                    timeout=30, check=False).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            _LOG.warning("the processes could not be listed: %s", exc)
            return found
        found = [int(line.split()[0]) for line in listed.splitlines() if f"{mark}=1" in line]
    return [pid for pid in found if pid != os.getpid()]


def _signal_group(group: int, number: int) -> bool:
    """Send *number* to the process group; False when nothing is left in it."""
    if sys.platform == "win32":  # POSIX only; this test also tells mypy so
        return False
    try:
        os.killpg(group, number)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def _stop_all(child: subprocess.Popen, mark: str) -> None:
    """POSIX: end the child's group, then whatever left the group but still carries the marker."""
    if sys.platform == "win32":  # POSIX only; this test also tells mypy so
        return
    _signal_group(child.pid, signal.SIGTERM)
    end = time.monotonic() + GRACE_SECONDS
    while time.monotonic() < end:
        child.poll()  # reap, so that an ended child does not keep the group alive
        if not _signal_group(child.pid, 0):
            break
        time.sleep(0.05)
    _signal_group(child.pid, signal.SIGKILL)
    for pid in _marked(mark):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            continue
        except OSError as exc:
            _LOG.warning("process %s could not be stopped: %s", pid, exc)


def _start(cmd: list[str], *, start_new_session: bool = False,
           env: dict[str, str] | None = None) -> subprocess.Popen | None:
    """Start *cmd* on this process's standard streams; ``None`` (and a line saying why) when it cannot."""
    try:
        return subprocess.Popen(cmd, stdin=0, stdout=1, stderr=2,  # noqa: S603
                                start_new_session=start_new_session, env=env)
    except OSError as exc:
        sys.stderr.write(f"{CANNOT_START}: {exc}\n")
        return None


def _no_core_file() -> None:
    """Keep this process from leaving a core file when a signal ends it."""
    if sys.platform == "win32":  # POSIX only; this test also tells mypy so
        return
    if sys.platform.startswith("linux"):  # also holds when cores are piped to a program, which a size limit does not
        import ctypes

        if ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_DUMPABLE, 0) != 0:
            _LOG.warning("a core file is not ruled out (errno %s)", ctypes.get_errno())
    try:
        import resource  # not on Windows

        resource.setrlimit(resource.RLIMIT_CORE, (0, resource.getrlimit(resource.RLIMIT_CORE)[1]))
    except (ImportError, OSError, ValueError) as exc:
        _LOG.warning("the core file size could not be set: %s", exc)


def _end_by(number: int) -> None:
    """POSIX: end this process by signal *number*, so the caller sees what the command's end looked like.

    Returns only when the signal did not end it.
    """
    if sys.platform == "win32":  # POSIX only; this test also tells mypy so
        return
    _no_core_file()
    if number != signal.SIGKILL:  # its handling cannot be changed
        try:
            signal.signal(number, signal.SIG_DFL)
        except (OSError, ValueError) as exc:
            _LOG.warning("signal %s keeps its handling: %s", number, exc)
    try:
        os.kill(os.getpid(), number)
    except OSError as exc:
        _LOG.warning("signal %s could not be sent: %s", number, exc)


def _run_posix(cmd: list[str]) -> int:
    """Run *cmd* in its own session until it ends, this guard is told to stop, or the parent ends."""
    if sys.platform == "win32":  # POSIX only; this test also tells mypy so
        return CANNOT_START_CODE
    asked: list[int] = []
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, lambda got, _frame: asked.append(got))
    parent = os.getppid()
    _die_with_parent()
    mark = _MARK + uuid.uuid4().hex
    child = _start(cmd, start_new_session=True, env={**os.environ, mark: "1"})
    if child is None:
        return CANNOT_START_CODE
    while child.poll() is None and not asked and os.getppid() == parent:
        time.sleep(0.05)
    _stop_all(child, mark)
    code = child.wait()
    if code >= 0:
        return code
    _end_by(-code)
    return 128 - code  # only when the signal did not end this process


def _run_windows(cmd: list[str]) -> int:
    """Run *cmd* inside this guard's job; an interrupt is left to the command itself."""
    for name in ("SIGINT", "SIGBREAK"):
        signal.signal(getattr(signal, name), lambda _number, _frame: None)
    enclose()
    child = _start(cmd)
    return CANNOT_START_CODE if child is None else child.wait()


def main(argv: list[str]) -> int:
    """Run the command *argv* closed in; return its exit code."""
    return _run_windows(argv) if sys.platform == "win32" else _run_posix(argv)


if __name__ == "__main__":
    code = main(sys.argv[1:])
    # A Windows exit status is 32 bits and sys.exit takes it signed: same bits, so the same code arrives.
    sys.exit(code - 2**32 if code >= 2**31 else code)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 23:44 [python-coder]: New guard program, so no test process outlives its run. (#fast-lane/TQ-500g-1-xxiv)
# ====================================================================
