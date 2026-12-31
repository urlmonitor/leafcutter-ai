"""
MODULE: tests.kernel.integration.run_answer._support
GOAL: One test's project for answering runs: seeded waiting runs, a scripted person at the
    console, the command in process and as a subprocess, and the ledger on disk.
BUSINESS CONTEXT: DK-900f-1 and -i..-iv (ADR-085 sections 2 and 3). No test needs a model, a
    service, a real console, the real user config folder or the real run folder.
ARCHITECTURE: Not a test module. The interface the coder must provide:

kernel/graphs/cli.py
    main(argv, *, install_root, routes=None, worker_command=None,
         console=None, config_dir: Path | None = None, clock: Callable[[], datetime] | None = None)
    answer                                        the interactive command, no argument
    submit <run-id> <interaction-id> <state-revision> [--channel atlas|terminal --proof HEX]
                                                  response JSON object on stdin
    cancel <run-id> [--channel atlas|terminal --proof HEX]
    console: .interactive() -> bool, .read(prompt) -> str | None (None = end of input),
             .write(text). None = the real one (reads stdin, writes stderr).
    Dialogue: list on .write; read a run id (empty/None/"q" leaves); read the answer: a choice
    id, "<choice id> -- <text>", other text (free text) or ":cancel"; after ":cancel" one read,
    only "y"/"yes" confirms.
    answer stdout: {"questions": [{run_id, run_kind, interaction_id, question, choices,
        state_revision, answerable}], "answered": {...}|null, "cancelled": {...}|null}
    submit stdout: {run_id, interaction_id, accepted, replayed, channel, recorded_at}
    cancel stdout: {run_id, status: "cancelled", channel}
    Refusal (exit 2): {"reason": {code, text, ...}}; codes: input_not_interactive, agent_session,
        channel_unverified, not_pending, stale_revision, semantic_invalid,
        cancelled_or_superseded, answer_refused, route_unavailable, run_not_answerable_here,
        run_not_cancellable, run_not_found, key_location_refused, usage
kernel/graphs/routes.py
    Route(name, load, load_answer: Callable[[], tuple[check, resume]] | None = None)
    check(run_id, response: dict, *, install_root) -> None; ValueError refuses, nothing recorded
    resume(run_id, answer: dict, *, install_root); runs in the worker; answer is the recorded
        submission (interaction_id, response, actor); it never writes the ledger
kernel/interaction/channel_proof.py
    default_config_dir() -> Path                    <user config dir>/leafcutter
    load_or_create_key(config_dir, *, forbidden_roots=()) -> bytes   config_dir/answer.key
    KeyLocationRefused
    compute_proof(key, run_id, interaction_id, expected_state_revision, channel, response) -> str
    A cancel proof uses interaction_id "cancel", revision 0 and response {}.
"""

from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from kernel.contracts import Choice, HumanQuestion
from kernel.contracts.base import new_id
from kernel.contracts.enums import RunStatus
from kernel.persistence.base import RunRecord
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_answer import _driver
from tests.kernel.integration.run_start._support import (
    Answered,
    alive,
    clean_env,
    wait_for,
)

ROOT = Path(__file__).resolve().parents[4]
DRIVER = Path(__file__).resolve().parent / "_driver.py"
RUN = "gr-plan-0203"
QID = "int-0000000000000203"
OTHER_RUN = "gr-build-0301"
ANSWER = "offline stub test"
QUESTION = _driver.QUESTION
PLAIN = {"free_text": ANSWER}


class Person:
    """A scripted person at an injected console. A line may be text, None (end of input),
    an exception to raise (Ctrl-C) or a function called at that moment."""

    def __init__(self, *lines: Any, interactive: bool = True) -> None:
        self.lines = list(lines)
        self.is_interactive = interactive
        self.reads = 0
        self.out: list[str] = []

    def interactive(self) -> bool:
        return self.is_interactive

    def read(self, prompt: str) -> str | None:
        self.reads += 1
        self.out.append(prompt)
        line = self.lines.pop(0) if self.lines else None
        if isinstance(line, BaseException):
            raise line
        return line() if callable(line) else line

    def write(self, text: str) -> None:
        self.out.append(text)

    @property
    def shown(self) -> str:
        return "\n".join(self.out)


class Project:
    """One install, run root, workspace and user config folder."""

    def __init__(self, install: Path, log_root: Path, base: Path, monkeypatch: Any,
                 capsys: Any) -> None:
        self.install, self.log_root, self.base = install, log_root, base
        self.monkeypatch, self.capsys = monkeypatch, capsys
        self.workspace = base / "a workspace & more"
        self.pid_dir = base / "pids"
        self.config_dir = base / "user config" / "leafcutter"
        self.workspace.mkdir()
        self.pid_dir.mkdir()

    # -- the records ---------------------------------------------------
    def store(self) -> FileRunStore:
        return FileRunStore(self.log_root)

    def run_dir(self, run_id: str = RUN) -> Path:
        return self.log_root / "runs" / run_id

    def seed(self, run_id: str = RUN, interaction_id: str = QID, *,
             status: RunStatus = RunStatus.WAITING_HUMAN, question: str = QUESTION,
             choices: tuple[str, ...] = (), free_text: bool = True,
             run_kind: str | None = "planning", route: str | None = _driver.ROUTE) -> None:
        """Write a run that waits, in the stored form the run command and a route leave."""
        store = self.store()
        store.create_run(RunRecord(
            run_id=run_id, root_task_id=new_id("task"), status=status, run_kind=run_kind,
            route=route, subject_ids=[]))
        store.save_interaction(run_id, HumanQuestion(
            id=interaction_id, work_item_id=new_id("work"), question=question,
            choices=[Choice(id=c, label=c, consequences="made up") for c in choices],
            free_text_allowed=free_text, state_revision=0))
        job: dict[str, Any] = {"route": route, "subject_ids": [], "fields": {},
                               "workspace": str(self.workspace)}
        (store.run_dir(run_id) / "request.json").write_text(json.dumps(job), encoding="utf-8")

    def ledger(self, run_id: str = RUN, interaction_id: str = QID) -> Path:
        return self.run_dir(run_id) / "submissions" / f"{interaction_id}.json"

    def entry(self, run_id: str = RUN, interaction_id: str = QID) -> dict[str, Any]:
        path = self.ledger(run_id, interaction_id)
        assert path.is_file(), f"no answer is recorded for {interaction_id} of {run_id}"
        return json.loads(path.read_text(encoding="utf-8"))

    def saved(self, run_id: str = RUN) -> dict[str, Any]:
        return json.loads((self.run_dir(run_id) / "run.json").read_text(encoding="utf-8"))

    def resumes(self, run_id: str = RUN) -> list[dict[str, Any]]:
        return [json.loads(p.read_text(encoding="utf-8"))
                for p in self.workspace.glob(f"resume-{run_id}-*.json")]

    def finished(self, run_id: str = RUN) -> dict[str, Any]:
        """Wait until the run completed and return the report of its one continuation."""
        wait_for(lambda: self.saved(run_id)["status"] == "completed", f"{run_id} to complete")
        reports = self.resumes(run_id)
        assert len(reports) == 1, f"{run_id} continued {len(reports)} times"
        return reports[0]

    def assert_still_waiting(self, run_id: str = RUN, interaction_id: str = QID) -> None:
        assert self.saved(run_id)["status"] == "waiting_human"
        assert not self.ledger(run_id, interaction_id).exists(), "an answer was recorded"
        assert self.resumes(run_id) == [] and not list(self.pid_dir.glob("*.pid"))

    # -- the command ---------------------------------------------------
    def call(self, *args: str, console: Person | None = None, stdin: str | bytes = "",
             at: str | None = None) -> Answered:
        """Run cli.main in this process with the test seams."""
        from kernel.graphs import cli

        seam: dict[str, Any] = {
            "routes": _driver.routes(), "config_dir": self.config_dir,
            "worker_command": _driver.worker_command(
                str(ROOT), str(self.install), str(self.pid_dir), str(self.config_dir))}
        if console is not None:
            seam["console"] = console
        if at is not None:
            moment = datetime.fromisoformat(at.replace("Z", "+00:00"))
            seam["clock"] = lambda: moment
        data = stdin if isinstance(stdin, bytes) else stdin.encode("utf-8")
        self.monkeypatch.setattr(
            sys, "stdin", io.TextIOWrapper(io.BytesIO(data), encoding="utf-8"))
        self.capsys.readouterr()
        if args and args[0] in ("list", "status", "run"):
            seam = {k: v for k, v in seam.items() if k in ("routes", "worker_command")}
        code = cli.main(list(args), install_root=self.install, **seam)
        out, err = self.capsys.readouterr()
        return Answered(code, out, err, os.getpid())

    def answer(self, *lines: Any, at: str | None = None, **kwargs: Any
               ) -> tuple[Answered, Person]:
        person = Person(*lines, **kwargs)
        return self.call("answer", console=person, at=at), person

    def proof(self, channel: str, run_id: str = RUN, interaction_id: str = QID,
              response: dict[str, Any] | None = None, revision: int = 0) -> str:
        """Compute a proof with the project's key, as Atlas's fixed helper does."""
        from kernel.interaction import channel_proof

        key = channel_proof.load_or_create_key(self.config_dir)
        return channel_proof.compute_proof(
            key, run_id, interaction_id, revision, channel,
            PLAIN if response is None else response)

    def submit_args(self, channel: str | None = None, *, run_id: str = RUN,
                    interaction_id: str = QID, response: dict[str, Any] | None = None,
                    proof: str | None = None, revision: int = 0) -> list[str]:
        args = ["submit", run_id, interaction_id, str(revision)]
        if channel is not None:
            proof = proof or self.proof(channel, run_id, interaction_id, response, revision)
            args += ["--channel", channel, "--proof", proof]
        return args

    def submit(self, channel: str | None = None, *, response: dict[str, Any] | None = None,
               at: str | None = None, **kwargs: Any) -> Answered:
        args = self.submit_args(channel, response=response, **kwargs)
        body = json.dumps(PLAIN if response is None else response)
        return self.call(*args, stdin=body, at=at)

    def cancel(self, channel: str | None = None, run_id: str = RUN,
               proof: str | None = None) -> Answered:
        args = ["cancel", run_id]
        if channel is not None:
            proof = proof or self.proof(channel, run_id, "cancel", {})
            args += ["--channel", channel, "--proof", proof]
        return self.call(*args)

    def popen(self, args: list[str], *, session: bool = False, **kwargs: Any
              ) -> subprocess.Popen[str]:
        """Start the command as its own process, with the real console."""
        env = clean_env(**({"CLAUDECODE": "1"} if session else {}))
        line = [sys.executable, "-I", "-B", "-X", "utf8", str(DRIVER), "command", str(ROOT),
                str(self.install), str(self.pid_dir), str(self.config_dir), *args]
        kwargs.setdefault("stdin", subprocess.PIPE)
        kwargs.setdefault("stderr", subprocess.PIPE)
        return subprocess.Popen(line, cwd=self.workspace, env=env, encoding="utf-8",
                                errors="replace", stdout=subprocess.PIPE, **kwargs)

    def finish(self, process: subprocess.Popen[str], text: str | None = None) -> Answered:
        try:
            out, err = process.communicate(text, timeout=60)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise AssertionError("the command did not return") from None
        return Answered(process.returncode, out, err or "", process.pid)

    def stop(self) -> None:
        """Release a held continuation and leave no worker of this test behind."""
        (self.workspace / _driver.RELEASE).touch()
        pids = [int(path.stem) for path in self.pid_dir.glob("*.pid")]
        deadline = time.monotonic() + 20
        while any(alive(pid) for pid in pids) and time.monotonic() < deadline:
            time.sleep(0.1)
        for pid in pids:
            if alive(pid):
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))


def later(action: Callable[[], Any], line: str) -> Callable[[], str]:
    """A console line that first lets something else happen (another channel answers)."""
    def read() -> str:
        action()
        return line

    return read


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first support for answering a run. (#DK-900f-1)
# ====================================================================
