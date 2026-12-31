"""A planning run waiting at a gate, as `leafcutter run` leaves it, and the person's commands.

The record and request.json are written by the real start operation (kernel.graphs.worker); the
graph is then driven in this process with the scripted provider up to the wanted gate. Answers go
through the real command surface (kernel.graphs.cli) with the installed route registry; the
continuation runs in its own process (``_worker.py``).
"""

from __future__ import annotations

import io
import json
import shutil
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer._worker import scripted_only
from tests.kernel.integration.run_answer._support import Person

WORKER = Path(__file__).resolve().parent / "_worker.py"
ROUTE = "plan-feature"
#: A worker that dies at once: the answer is recorded, the run never goes on.
DEAD_WORKER = [sys.executable, "-c", "pass"]
_WAIT_SECONDS = 240


@dataclass
class Waiting:
    """One project and the run it holds at a gate."""

    project: sup.Project
    config_dir: Path
    monkeypatch: pytest.MonkeyPatch
    outcome: Any

    @property
    def run_id(self) -> str:
        return self.outcome.run_id

    @property
    def interaction_id(self) -> str:
        return self.outcome.gate.interaction_id

    @property
    def calls_file(self) -> Path:
        return self.project.workspace.parent / "worker-calls.jsonl"

    def run_dir(self) -> Path:
        return self.project.log_root / "runs" / self.run_id

    def ledger(self, interaction_id: str | None = None) -> Path:
        return self.run_dir() / "submissions" / f"{interaction_id or self.interaction_id}.json"

    def entry(self) -> dict[str, Any]:
        assert self.ledger().is_file(), "no answer is recorded"
        return json.loads(self.ledger().read_text(encoding="utf-8"))

    def record(self) -> Any:
        return self.project.record(self.run_id)

    def node_ids(self) -> list[str]:
        return [step.node_id for step in self.project.steps(self.run_id)]

    def worker_calls(self) -> list[dict[str, Any]]:
        if not self.calls_file.is_file():
            return []
        return [json.loads(line)
                for line in self.calls_file.read_text(encoding="utf-8").splitlines()]

    def worker_command(self) -> list[str]:
        return [sys.executable, "-I", "-B", "-X", "utf8", str(WORKER), str(sup.ROOT),
                str(self.project.install), str(self.calls_file)]

    def command(self, *args: str, stdin: str = "", console: Person | None = None,
                worker: list[str] | None = None) -> tuple[int, dict[str, Any]]:
        """Run one command of the run command surface; return its exit code and answer."""
        from kernel.graphs import cli

        seam: dict[str, Any] = {"config_dir": self.config_dir,
                                "worker_command": worker or self.worker_command()}
        if console is not None:
            seam["console"] = console
        out = io.StringIO()
        self.monkeypatch.setattr(
            sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin.encode("utf-8")), encoding="utf-8"))
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = cli.main(list(args), install_root=self.project.install, **seam)
        return code, json.loads(out.getvalue().strip().splitlines()[-1])

    def submit(self, response: dict[str, str], *, channel: str = "terminal",
               interaction_id: str | None = None, worker: list[str] | None = None
               ) -> tuple[int, dict[str, Any]]:
        """Submit an answer with the proof a verified person channel carries."""
        from kernel.interaction import channel_proof

        asked = interaction_id or self.interaction_id
        key = channel_proof.load_or_create_key(self.config_dir)
        proof = channel_proof.compute_proof(key, self.run_id, asked, 0, channel, response)
        return self.command("submit", self.run_id, asked, "0", "--channel", channel,
                            "--proof", proof, stdin=json.dumps(response), worker=worker)

    def accepted(self, response: dict[str, str], **kwargs: Any) -> dict[str, Any]:
        code, answer = self.submit(response, **kwargs)
        assert (code, answer.get("accepted")) == (0, True), answer
        return answer

    def type_at_terminal(self, *lines: str) -> Person:
        """Answer with `leafcutter answer` in a terminal."""
        person = Person(self.run_id, *lines)
        code, answer = self.command("answer", console=person)
        assert code == 0 and answer.get("answered"), answer
        return person

    def settled(self) -> str:
        """Wait until the continuation stopped and return the run's status."""
        deadline = time.monotonic() + _WAIT_SECONDS
        while self.record().status.value == "running":
            log = self.run_dir() / "worker.log"
            assert time.monotonic() < deadline, (
                log.read_text(encoding="utf-8", errors="replace")[-3000:])
            time.sleep(0.5)
        return self.record().status.value

    def assert_nothing_recorded(self, steps: list[str],
                                interaction_id: str | None = None) -> None:
        assert not self.ledger(interaction_id).exists(), "an answer was recorded"
        assert self.record().status.value == "waiting_human"
        assert self.node_ids() == steps and self.worker_calls() == []


def prepare_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """A plain terminal: no agent session markers, no run root override, scripted only."""
    import os

    from kernel.graphs.planning import models

    for name in list(os.environ):
        if name.upper().startswith(("CLAUDE", "CODEX")):
            monkeypatch.delenv(name)  # the suite itself may run inside an agent session
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    monkeypatch.setattr(models, "load_step_settings", scripted_only(models.load_step_settings))


def private_install(install: Path, base: Path) -> Path:
    """A copy of the install that no other test re-points at its own run root."""
    target = base / "consumer" / ".leafcutter"
    shutil.copytree(install, target)
    return target


def waiting_at(install: Path, base: Path, monkeypatch: pytest.MonkeyPatch,
               stage: str) -> Waiting:
    """Start a planning run as the run command does and drive it to the gate of ``stage``."""
    from kernel.graphs import worker

    prepare_environment(monkeypatch)
    project = sup.make_project(install, base)
    sup.scenario(project, monkeypatch)
    fields = {"text": _answers.REQUEST, "component": _answers.COMPONENT, "flow": sup.FLOW,
              "nodes": list(sup.NODES)}
    request_file = base / "request.json"
    request_file.write_text(json.dumps(fields), encoding="utf-8")
    started = worker.start_run(
        [ROUTE, "--request", str(request_file), "--workspace", str(project.workspace)],
        project.install, worker_command=DEAD_WORKER)
    graph = sup.graph()
    outcome = graph.start_planning_run(
        graph.PlanningRequest(**fields), install_root=project.install,
        workspace=project.workspace, run_id=started["run_id"], settings_file=project.settings)
    made = Waiting(project, base / "user config" / "leafcutter", monkeypatch, outcome)
    for _ in range(8):
        assert outcome.status == "waiting_human", (outcome.status, made.record().failure)
        made.outcome = outcome
        if outcome.gate.stage == stage:
            return made
        outcome = sup.answer(project, outcome)
    raise AssertionError(f"the run never reached the gate of {stage}")
