"""
MODULE: tests.kernel.integration.run_start._support
GOAL: One test's project for starting runs: callers, the command as its own process, the run
    records, the gate of the held test route and the clean-up of every worker.
BUSINESS CONTEXT: DK-900e-1 and its two edge cases. No test needs a model, a service or the real
    run folder.
ARCHITECTURE: Not a test module. The interface the coder must provide:

kernel/graphs/routes.py   (importable without LangGraph)
    @dataclass(frozen=True) class Route:
        name: str
        load: Callable[[], tuple[Callable, Callable]]   # (request factory, start entry)
    ROUTES: the installed registry {name: Route}, in order: "plan-feature", "build-feature"
    request factory: factory(*subject_ids, **request_file_fields) -> request
        raising ValueError/TypeError refuses the start before anything is written
    start entry: start(request, *, install_root: Path, workspace: Path, run_id: str)
        runs in the worker; the run record already exists and the entry adopts it
    load() raising ImportError: the route is registered but not part of this install

kernel/graphs/cli.py
    main(argv, *, install_root, routes=None, worker_command: Sequence[str] | None = None) -> int
    run <route> [<subject-id>...] [--request FILE] [--workspace DIR] [--started-via atlas]
kernel/graphs/worker.py
    main(args: list[str], *, install_root: Path, routes=None) -> int
    The command starts  [*worker_command, *args]; args are the coder's own.
kernel/graphs/run_control.py
    COMMANDS["run"], HOST_CLI_MARKERS, ATLAS_START_ARGUMENTS, RUN_ID_PATTERN (full match)

Answer (exit 0): exactly {"run_id", "status": "running", "route", "run_dir"}
Refusal (exit 2): {"reason": {"code", "text"}}; unknown_route adds "requested", "registered"
    codes: unknown_route, usage, request_refused, route_unavailable, worker_start_failed
Run record: route, subject_ids, started_at, started_via ("session" | "atlas" | "terminal")
Worker output: <run_dir>/worker.log. A route that raises: status failed, reason worker_failed.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tests.kernel.integration.run_start import _driver

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DRIVER = HERE / "_driver.py"
SUBJECT = "UXP-920a-1"
ANSWER_KEYS = {"run_id", "status", "route", "run_dir"}
WAIT_SECONDS = 60


def clean_env(**extra: str) -> dict[str, str]:
    """The environment of a plain terminal: no host-CLI variable and no run-root override."""
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("CLAUDE", "CODEX"))
           and key.upper() != "LEAFCUTTER_KERNEL_RUN_ROOT"}
    env["PYTHONUTF8"] = "1"
    env.update(extra)
    return env


def alive(pid: int) -> bool:
    """Return True while the process with this id runs."""
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        running = ctypes.windll.kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))
        return running
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_for(check: Callable[[], Any], what: str) -> Any:
    """Poll until check() returns something true."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        found = check()
        if found:
            return found
        assert time.monotonic() < deadline, f"gave up waiting for {what}"
        time.sleep(0.05)


@dataclass
class Answered:
    """What one call of the run command gave back."""

    code: int
    out: str
    err: str
    pid: int

    def json(self) -> dict[str, Any]:
        lines = self.out.strip().splitlines()
        assert len(lines) == 1, f"exit {self.code}, not one JSON object: {self.out!r} {self.err}"
        return json.loads(lines[0])

    def ok(self) -> dict[str, Any]:
        assert self.code == 0, f"exit {self.code}: {self.out} {self.err}"
        return self.json()

    def refused(self, reason_code: str) -> dict[str, Any]:
        assert self.code == 2, f"exit {self.code}: {self.out} {self.err}"
        reason = self.json()["reason"]
        assert reason["code"] == reason_code and reason["text"], reason
        return reason


@dataclass
class Project:
    """One install, run root and workspace."""

    code_root: Path
    install: Path
    log_root: Path
    base: Path
    workspace: Path = field(init=False)
    pid_dir: Path = field(init=False)

    def __post_init__(self) -> None:
        self.workspace = self.base / "a workspace & more"
        self.pid_dir = self.base / "pids"
        self.workspace.mkdir()
        self.pid_dir.mkdir()

    def command_line(self, args: tuple[str, ...], mode: str = "command") -> list[str]:
        return [sys.executable, "-I", "-B", "-X", "utf8", str(DRIVER), mode, str(self.code_root),
                str(self.install), str(self.pid_dir), *args]

    def command(self, *args: str, caller: str = "terminal", mode: str = "command",
                new_session: bool = False) -> Answered:
        """Call the run command as its own process, as one of the three callers."""
        env = clean_env()
        if caller == "session":
            env["CLAUDECODE"] = "1"
        elif caller == "atlas":
            from kernel.graphs import run_control

            args = (*args, *run_control.ATLAS_START_ARGUMENTS)
        process = subprocess.Popen(
            self.command_line(args, mode), cwd=self.workspace, env=env, encoding="utf-8",
            errors="replace", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, start_new_session=new_session)
        try:
            out, err = process.communicate(timeout=WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            self.release()
            process.communicate()
            raise AssertionError("the start did not return while its step was held") from None
        return Answered(process.returncode, out, err, process.pid)

    def release(self) -> None:
        """Open the gate every held step of this workspace waits on."""
        (self.workspace / _driver.GATE).touch()

    def store(self) -> Any:
        from kernel.persistence.run_store import FileRunStore

        return FileRunStore(self.log_root)

    def record(self, run_id: str) -> Any:
        return self.store().get_run(run_id)

    def saved(self, run_id: str) -> dict[str, Any]:
        path = self.log_root / "runs" / run_id / "run.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def run_ids(self) -> list[str]:
        runs = self.log_root / "runs"
        return sorted(p.name for p in runs.iterdir()) if runs.is_dir() else []

    def step_records(self, run_id: str) -> list[Path]:
        return list((self.log_root / "runs" / run_id).glob("*/attempt-*/result.json"))

    def report(self, run_id: str, workspace: Path | None = None) -> dict[str, Any]:
        """Wait until the held step of a run has begun and return what it saw."""
        path = (workspace or self.workspace) / f"report-{run_id}.json"
        wait_for(path.is_file, f"the step of {run_id} to begin")
        return json.loads(path.read_text(encoding="utf-8"))

    def wait_status(self, run_id: str, status: str) -> None:
        wait_for(lambda: self.record(run_id).status.value == status, f"{run_id} to be {status}")

    def workers(self) -> list[int]:
        """Process ids of every test worker that started."""
        return [int(path.stem) for path in self.pid_dir.glob("*.pid")]

    def stop(self) -> None:
        """Release the gate and leave no worker of this test behind."""
        self.release()
        deadline = time.monotonic() + 20
        while any(alive(pid) for pid in self.workers()) and time.monotonic() < deadline:
            time.sleep(0.1)
        for pid in self.workers():
            if alive(pid):
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first support for the start of a run. (#DK-900e-1)
# ====================================================================
