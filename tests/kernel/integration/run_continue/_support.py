"""
MODULE: tests.kernel.integration.run_continue._support
GOAL: A run started as `leafcutter run` starts it, killed or held in its real process, and the
    commands a caller then gives.
BUSINESS CONTEXT: DK-900f-2 / -2-i. "The process died" is proved by killing it, never by a mock.
ARCHITECTURE: Not a test module. No test sleeps as proof. The interface the coder must provide:

kernel/graphs/run_control.py  COMMANDS["resume"], arguments ["run_id"]; no other option
resume <run-id>   starts the run's next process and answers at once: exit 0, one JSON object with
    run_id. kernel.graphs.cli.main hands its `worker_command` seam to that process, as for `run`.
    Refusal: exit 2, {"reason": {"code", "text"}}; a run whose process lives: run_still_running.
    A changed route: the text names the recorded and the installed route fingerprint.
run.json          route_fingerprint "sha256:<hex>", written when the run starts
status            process_alive, can_continue, resume_command for a run whose process is gone
list entry, wait  process_alive false for such a run; wait ends
"""

from __future__ import annotations

import io
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

from kernel.graphs import runtime
from tests.kernel.integration.run_start._support import alive, clean_env

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORKER = HERE / "_worker.py"
COMMAND = HERE / "_command.py"
WAIT_DRIVER = HERE.parent / "run_wait" / "_driver.py"
WAIT_SECONDS = 420
#: A command that only reads, or only starts a process, must be far quicker than a run.
ANSWER_SECONDS = 90
GREEN_GATE = "before:green_gate"
FIRST_FOUR = ["assemble_context", "write_failing_tests", "red_gate", "implement"]


def until(check: Callable[[], Any], what: str, diagnosis: Callable[[], str] = str) -> Any:
    """Poll until check() returns something true."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        found = check()
        if found:
            return found
        assert time.monotonic() < deadline, f"gave up waiting for {what}: {diagnosis()}"
        time.sleep(0.1)


class Run:
    """One run, its project and every process started for it."""

    def __init__(self, project: Any, kind: str, base: Path, monkeypatch: Any) -> None:
        self.project = project
        self.kind = kind
        self.base = base
        self.monkeypatch = monkeypatch
        self.control = base / "control"
        self.control.mkdir()
        self.commands: list[subprocess.Popen] = []
        self.run_id = ""

    # ---- the run's process -------------------------------------------
    def worker_command(self) -> list[str]:
        return [sys.executable, "-I", "-B", "-X", "utf8", str(WORKER), str(ROOT),
                str(self.project.install), str(self.control), str(self.project.settings),
                self.kind]

    def start(self, argv: list[str], *, hang: str) -> None:
        """Start the run as `leafcutter run` does and wait until its process is at `hang`."""
        from kernel.graphs import worker

        self.hold_at(hang)
        started = worker.start_run(argv, self.project.install,
                                   worker_command=self.worker_command())
        self.run_id = started["run_id"]
        self.held_pid()

    def hold_at(self, hang: str | None) -> None:
        """Say where the next process stops; None lets it run."""
        for name in ("held", "release"):
            (self.control / name).unlink(missing_ok=True)
        if hang is None:
            (self.control / "hang").unlink(missing_ok=True)
        else:
            (self.control / "hang").write_text(hang, encoding="utf-8")

    def held_pid(self) -> int:
        held = self.control / "held"
        text = until(lambda: held.is_file() and held.read_text(encoding="utf-8"),
                     "the run's process to reach its step", self.log)
        return int(text)

    def release(self) -> None:
        (self.control / "release").touch()

    def kill(self) -> int:
        """Kill the held process for good and return its id."""
        pid = self.held_pid()
        assert alive(pid)
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        if sys.platform != "win32":
            try:
                os.waitpid(pid, 0)  # our own child would stay a zombie that "runs"
            except ChildProcessError:
                pass
        until(lambda: not alive(pid), f"process {pid} to end")
        assert self.record().status.value == "running", "nothing may have recorded a failure"
        return pid

    def starts(self) -> list[dict[str, Any]]:
        log = self.control / "starts.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def calls(self) -> list[dict[str, Any]]:
        found = sorted(self.control.glob("call-*.json"), key=lambda p: int(p.stem[5:]))
        return [json.loads(path.read_text(encoding="utf-8")) for path in found]

    def roles(self) -> list[str]:
        return [call["role"] for call in self.calls()]

    def log(self) -> str:
        path = self.run_dir() / "worker.log" if self.run_id else None
        if path is None or not path.is_file():
            return "(no worker.log)"
        return path.read_text(encoding="utf-8", errors="replace")[-3000:]

    # ---- what the run recorded ---------------------------------------
    def run_dir(self) -> Path:
        return self.project.log_root / "runs" / self.run_id

    def record(self) -> Any:
        return self.project.store().get_run(self.run_id)

    def nodes(self) -> list[str]:
        return [step.node_id for step in self.project.store().read_step_runs(self.run_id)]

    def assert_usage_counted_once(self) -> None:
        """The run's total is the sum of the calls that really happened."""
        total = runtime.run_usage(self.project.store(), self.run_id)
        assert total == {name: sum(call["usage"][name] for call in self.calls())
                         for name in total}, (total, self.roles())

    def threads(self) -> list[str]:
        connection = sqlite3.connect(self.run_dir() / "checkpoints.sqlite")
        try:
            found = connection.execute("SELECT DISTINCT thread_id FROM checkpoints").fetchall()
        finally:
            connection.close()
        return [row[0] for row in found]

    def files(self) -> dict[str, bytes]:
        """Every file of the run and of its workspace, without logs, locks and git's own."""
        found = {}
        for root in (self.run_dir(), self.project.workspace):
            for path in root.rglob("*"):
                skip = path.suffix in (".log", ".lock", ".pyc") or ".git" in path.parts \
                    or path.name.endswith(("-wal", "-shm"))
                if path.is_file() and not skip:
                    found[path.as_posix()] = path.read_bytes()
        return found

    def settled(self) -> str:
        """Wait until the run no longer says running and return its status."""
        until(lambda: self.record().status.value != "running", "the run to stop", self.log)
        return self.record().status.value

    # ---- the commands ------------------------------------------------
    def command(self, *args: str) -> tuple[int, dict[str, Any]]:
        """Run one command in this process; a continued run gets the test's worker."""
        from kernel.graphs import cli

        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = cli.main(list(args), install_root=self.project.install,
                            worker_command=self.worker_command())
        return code, json.loads(out.getvalue().strip().splitlines()[-1])

    def status(self) -> dict[str, Any]:
        code, answer = self.command("status", self.run_id)
        assert code == 0, answer
        return answer

    def listed(self) -> dict[str, Any]:
        code, answer = self.command("list")
        assert code == 0, answer
        (entry,) = [run for run in answer["runs"] if run["run_id"] == self.run_id]
        return entry

    def resume(self) -> dict[str, Any]:
        code, answer = self.command("resume", self.run_id)
        assert (code, answer.get("run_id")) == (0, self.run_id), answer
        return answer

    def spawn(self, *args: str, production: bool = False, go: Path | None = None,
              **env: str) -> subprocess.Popen:
        """Start a command as its own process, from its own folder."""
        folder = self.base / f"caller-{len(self.commands)}"
        folder.mkdir()
        worker = None if production else self.worker_command()
        argv = [sys.executable, "-I", "-B", "-X", "utf8", str(COMMAND), str(ROOT),
                str(self.project.install), json.dumps(worker), str(go or "-"), *args]
        return self._popen(argv, folder, env)

    def spawn_wait(self) -> tuple[subprocess.Popen, Path]:
        """Start `wait` in a process that notes each read of the run it makes."""
        trace = self.base / f"wait-{len(self.commands)}"
        trace.mkdir()
        argv = [sys.executable, "-I", "-B", "-X", "utf8", str(WAIT_DRIVER), str(ROOT),
                str(self.project.install), str(trace), "{}", "wait", self.run_id]
        return self._popen(argv, trace, {}), trace / "reads.jsonl"

    def _popen(self, argv: list[str], folder: Path, env: dict[str, str]) -> subprocess.Popen:
        process = subprocess.Popen(
            argv, cwd=folder, env=clean_env(**env), encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.commands.append(process)
        return process

    def close(self) -> None:
        """End every process a test left behind."""
        self.release()
        for process in self.commands:
            if process.poll() is None:
                process.kill()
                process.wait()
        if (self.control / "starts.jsonl").is_file():
            for start in self.starts():
                if alive(start["pid"]):
                    try:
                        os.kill(start["pid"], getattr(signal, "SIGKILL", signal.SIGTERM))
                    except OSError:
                        pass  # it ended between the look and the kill


def answer_of(process: subprocess.Popen, what: str) -> tuple[int, dict[str, Any]]:
    """Wait for a command to end and return its exit code and its one JSON object."""
    try:
        out, err = process.communicate(timeout=ANSWER_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise AssertionError(f"{what} never returned") from None
    lines = out.strip().splitlines()
    assert len(lines) == 1, f"{what}: exit {process.returncode}, {out!r} {err[-1500:]}"
    return process.returncode, json.loads(lines[0])
