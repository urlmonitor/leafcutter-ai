"""
MODULE: tests.kernel.integration.run_wait._support
GOAL: One test's project for waiting on runs and reading results: recorded runs, the changes a
    run makes, and the command as its own process.
BUSINESS CONTEXT: DK-900e-3, -3-i, -5. No test needs a model, a service or the real run folder.
ARCHITECTURE: Not a test module. No test sleeps as proof: a wait is known to have seen a change
    when its process has read the record with that state_revision, and to have judged it when it
    has read a later one and still runs. The interface the coder must provide:

kernel/graphs/run_control.py  COMMANDS["wait"], COMMANDS["result"], arguments ["run_id"]
wait <run-id>    blocks; one JSON object, exit 0:
    run_id, status (waiting_human | waiting_host | completed | failed | cancelled),
    pending_interactions [{interaction_id, addressee, ...}],
    where_to_answer (the block of status, for a person's question only, else absent or null),
    failure {code, restartable, resume_command, ...} for a failed stop
result <run-id>  one JSON object, exit 0:
    run_id, outcome (one of the six run states), steps [{node_id, outcome, ...}] in run order,
    failure {node, code, ...} for a run with an open failure
An unknown run id is refused as `status` refuses it: exit 2, reason code run_not_found.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kernel.contracts import HostWorkRequest, schema_ids
from kernel.contracts.base import new_id
from kernel.contracts.enums import RunStatus
from kernel.persistence.base import NodeFailure
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_start._support import WAIT_SECONDS, clean_env, wait_for
from tests.kernel.run_list_support import ROOT, make_install, write_question, write_run

DRIVER = Path(__file__).resolve().parent / "_driver.py"
PLAN = "gr-plan-0203"
DONE = "gr-build-0301"
QID = "question-0000000000000203"  # store id pattern; the AC writes question-td-0203
HOST_ID = "int-0000000000000203"


class Command:
    """One call of the run command in its own process."""

    def __init__(self, project: Project, args: tuple[str, ...], setup: dict[str, Any],
                 env: dict[str, str], cwd: Path) -> None:
        self.trace = project.base / f"call-{len(project.calls)}"
        self.trace.mkdir()
        argv = [sys.executable, "-I", "-B", "-X", "utf8", str(DRIVER), str(ROOT),
                str(project.install), str(self.trace), json.dumps(setup), *args]
        with (self.trace / "out").open("wb") as out, (self.trace / "err").open("wb") as err:
            self.process = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                            stdout=out, stderr=err)

    def output(self) -> str:
        return (self.trace / "out").read_text(encoding="utf-8")

    def _diagnosis(self) -> str:
        err = (self.trace / "err").read_text(encoding="utf-8", errors="replace")
        return f"exit {self.process.poll()}: {self.output()!r} {err[-1500:]}"

    def reads(self) -> list[dict[str, Any]]:
        log = self.trace / "reads.jsonl"
        text = log.read_text(encoding="utf-8") if log.is_file() else ""
        return [json.loads(line) for line in text.split("\n")[:-1]]

    def read_at(self, run_id: str, revision: int) -> None:
        """Wait until the command has read the run at this revision; it must still be open."""
        def seen() -> bool:
            assert self.process.poll() is None, f"the wait ended early, {self._diagnosis()}"
            return any(r["run_id"] == run_id and r["revision"] >= revision for r in self.reads())

        wait_for(seen, f"the wait to read {run_id} at revision {revision}")

    def answer(self) -> dict[str, Any]:
        """Wait for the command to end with exit 0 and return its one JSON object."""
        try:
            self.process.wait(timeout=WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise AssertionError(f"the command never returned: {self._diagnosis()}") from None
        assert self.process.returncode == 0, self._diagnosis()
        lines = self.output().strip().splitlines()
        assert len(lines) == 1, f"not exactly one JSON object: {self._diagnosis()}"
        return json.loads(lines[0])

    def report(self) -> dict[str, Any]:
        """Return what the driver recorded when the command returned."""
        return json.loads((self.trace / "exit.json").read_text(encoding="utf-8"))


class Project:
    """One install and shared run root, and the runs recorded in it."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.install, self.log_root = make_install(base)
        self.store = FileRunStore(self.log_root)
        self.calls: list[Command] = []

    def start(self, *args: str, setup: dict[str, Any] | None = None,
              env: dict[str, str] | None = None, cwd: Path | None = None) -> Command:
        call = Command(self, args, setup or {}, clean_env(**(env or {})), cwd or self.base)
        self.calls.append(call)
        return call

    def run(self, run_id: str, status: RunStatus = RunStatus.RUNNING, **extra: Any) -> None:
        write_run(self.log_root, run_id, status, **extra)

    def change(self, run_id: str, **changes: Any) -> int:
        """Change the run record as the runner does: the revision rises with each change."""
        record = self.store.get_run(run_id)
        revision = record.state_revision + 1
        self.store.update_run(record.model_copy(
            update={**changes, "state_revision": revision}))
        return revision

    def pause(self, run_id: str, question_id: str = QID) -> None:
        write_question(self.store, run_id, question_id)
        self.change(run_id, status=RunStatus.WAITING_HUMAN)

    def ask_host(self, run_id: str) -> None:
        self.store.save_interaction(run_id, HostWorkRequest(
            id=HOST_ID, work_item_id=new_id("work"), operation="bounded_research",
            goal="made-up work", output_schema_id=schema_ids.FINDINGS, state_revision=0,
            created_at=datetime.now(UTC)))
        self.change(run_id, status=RunStatus.WAITING_HOST)

    def close(self) -> None:
        for call in self.calls:
            if call.process.poll() is None:
                call.process.kill()
                call.process.wait()


@contextmanager
def project(base: Path) -> Iterator[Project]:
    """A project whose waiting processes are ended when the test ends."""
    made = Project(base)
    try:
        yield made
    finally:
        made.close()


def failure(restartable: bool, **extra: Any) -> NodeFailure:
    """A recorded node failure, restartable or not."""
    values: dict[str, Any] = {
        "node": "implement", "kind": "provider_unavailable" if restartable else "step_error",
        "code": "provider_unavailable" if restartable else "step_failed", "attempt": 1,
        "input_fingerprint": "sha256:" + "0" * 64, "handling": "M3" if restartable else "M2",
        "restartable": restartable, "remedy": "Made-up remedy.", **extra}
    return NodeFailure(**values)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first support for wait and result. (#DK-900e-3) (#DK-900e-5)
# ====================================================================
