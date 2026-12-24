"""
MODULE: tests.kernel.interaction.answer_core.core_support
GOAL: Shared builders for the tests of the scheduler-independent interaction core
    (kernel.interaction.core, DK-900f-5) as a route graph uses it: a real FileRunStore, explicit
    waiting points, raw human answers and child processes.
BUSINESS CONTEXT: A route graph has no scheduler, kernel service or Jev credential; the tests give
    the core only what such a graph has.
ARCHITECTURE: Every submission goes through the core's public `submit_answer` with an explicit
    `WaitingPoint`, and comes back as its `AnswerResult`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kernel.contracts import Choice, schema_ids
from kernel.contracts.base import utc_now
from kernel.interaction.core import AnswerResult, WaitingPoint, submit_answer
from kernel.persistence import RunRecord
from kernel.persistence.run_store import FileRunStore

REPO = Path(__file__).resolve().parents[4]
CHILD = "tests.kernel.interaction.answer_core.core_race_child"
TIMEOUT = 300

RUN = "gr-plan-0203"
QUESTION = "question-td-0203"
GATE = "test-design"
STUB = "offline-stub-test"
LIVE = "labelled-live-run"
TD_CHOICES = ((STUB, "offline stub test"), (LIVE, "labelled live run"))

PLAN_RUN = "wf_799e0215-411"
PLAN_CHOICES = (("approve", "approve"), ("edit", "edit"), ("cancel", "cancel"))

ANSWERED_AT = datetime(2026, 12, 21, 10, 20, tzinfo=UTC)


def new_store(root: Path, run_id: str = RUN) -> FileRunStore:
    """Return a file run store under `root` holding the record of `run_id`."""
    store = FileRunStore(root)
    store.create_run(RunRecord(run_id=run_id, root_task_id="task-0000000000000001"))
    return store


def point(interaction_id: str = QUESTION, gate_id: str = GATE,
          choices: Sequence[tuple[str, str]] = TD_CHOICES) -> dict[str, Any]:
    """Return the JSON form of a waiting point (also what a child process receives)."""
    return {"interaction_id": interaction_id, "gate_id": gate_id,
            "choices": [list(c) for c in choices]}


def waiting_point(spec: dict[str, Any]) -> WaitingPoint:
    """Build the core's WaitingPoint from its JSON form."""
    return WaitingPoint(
        interaction_id=spec["interaction_id"], gate_id=spec["gate_id"],
        choices=tuple(Choice(id=i, label=label) for i, label in spec["choices"]),
        state_revision=0)


def answer(choice: str = STUB, *, run_id: str = RUN, interaction_id: str = QUESTION,
           response: dict[str, Any] | None = None, actor_kind: str = "human",
           **extra: Any) -> dict[str, Any]:
    """Return a raw human answer submission (extra keys go in unchanged, as an attacker would)."""
    return {"run_id": run_id, "interaction_id": interaction_id, "expected_state_revision": 0,
            "actor": {"id": "user", "kind": actor_kind},
            "response_schema_id": schema_ids.HUMAN_ANSWER,
            "response": {"choice_id": choice} if response is None else response, **extra}


def submit(store: FileRunStore, raw: object, spec: dict[str, Any] | None = None,
           channel: str = "terminal", *, run_id: str = RUN, known_ids: Iterable[str] = (),
           resume: Callable[[dict[str, Any]], object] | None = None,
           clock: Callable[[], datetime] = utc_now) -> AnswerResult:
    """Submit through the core's public entry point."""
    return submit_answer(store, run_id, raw, waiting=waiting_point(spec or point()),
                         channel=channel, known_ids=known_ids, resume=resume, clock=clock)


def ledger_files(store: FileRunStore, run_id: str = RUN) -> list[str]:
    """Return the names of the ledger files of the run."""
    return sorted(p.name for p in (store.run_dir(run_id) / "submissions").glob("*.json"))


def run_files(store: FileRunStore, run_id: str = RUN) -> dict[str, bytes]:
    """Return every file of the run directory with its bytes (lock files aside)."""
    base = store.run_dir(run_id)
    return {p.relative_to(base).as_posix(): p.read_bytes()
            for p in sorted(base.rglob("*")) if p.is_file() and p.suffix != ".lock"}


def child_env() -> dict[str, str]:
    """Return a child environment without any Jev credential."""
    env = {k: v for k, v in os.environ.items() if "JEV" not in k.upper()}
    return {**env, "PYTHONPATH": str(REPO), "PYTHONUTF8": "1"}


@dataclass(frozen=True)
class Child:
    """A started child process and the file it writes its results to."""

    proc: subprocess.Popen[str]
    out: Path

    def kill_if_running(self) -> None:
        """Kill the process if it has not ended."""
        if self.proc.poll() is None:
            self.proc.kill()


def spawn_child(tmp: Path, job: dict[str, Any], *, cwd: Path = REPO) -> Child:
    """Start `core_race_child` on a job file written under `tmp`."""
    path = tmp / f"job-{job.get('label', 'one')}-{len(list(tmp.glob('job-*')))}.json"
    job = {**job, "out": str(path.with_suffix(".out"))}
    path.write_text(json.dumps(job), encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", CHILD, str(path)], cwd=cwd, env=child_env(),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace")
    return Child(proc, Path(job["out"]))


def finish_child(child: Child, expect: int = 0) -> list[dict[str, Any]]:
    """Wait for a child, assert its exit code and return its per-round results."""
    proc = child.proc
    try:
        _, stderr = proc.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.communicate()
        raise AssertionError("the core child process did not finish") from exc
    if proc.returncode != expect:
        raise AssertionError(f"child exit {proc.returncode}, expected {expect}:\n{stderr[-2500:]}")
    return json.loads(child.out.read_text(encoding="utf-8")) if child.out.exists() else []


def job(root: Path, raw: dict[str, Any], channel: str, *, spec: dict[str, Any] | None = None,
        run_id: str = RUN, **extra: Any) -> dict[str, Any]:
    """Return a one-round child job."""
    return {"root": str(root), "rounds": [{"run_id": run_id, "raw": raw}],
            "waiting": spec or point(), "channel": channel, **extra}


def submit_in_child(tmp: Path, task: dict[str, Any], *, cwd: Path = REPO) -> dict[str, Any]:
    """Run a one-round job in a fresh process and return its result."""
    return finish_child(spawn_child(tmp, task, cwd=cwd))[0]
