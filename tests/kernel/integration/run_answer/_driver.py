"""The test-only route that waits for a person, and the test process that runs the command.

    python -I _driver.py <mode> <code root> <install root> <pid folder> <config dir> <args...>

mode: command (test route, this file as worker, own user config folder), worker (the worker).
Routes, worker command and config folder are Python-only parameters of cli.main; no option,
variable or file of an install can pass them. The console is NOT passed here: a subprocess
always uses the real one.
"""

from __future__ import annotations

import dataclasses
import json
import os
import sys
import time
from functools import partial
from pathlib import Path
from typing import Any

ROUTE = "asking-route"
HOLD, RELEASE = "hold-resume", "release"
REFUSE_WORDS = "refuse me"
REFUSAL_TEXT = "the workspace cannot take this answer"
QUESTION = (
    "should the provider-unavailable case (exit 3) be covered by an offline stub test or only "
    "by a labelled live run?")


class Request:
    """The request of the test route."""

    def __init__(self, *subject_ids: str, **fields: Any) -> None:
        self.subject_ids = list(subject_ids)
        self.fields = fields


def _start(request: Request, *, install_root: Path, workspace: Path, run_id: str) -> None:
    """Ask one question and stop waiting for the person, as a route's gate does."""
    from kernel.contracts import HumanQuestion
    from kernel.contracts.base import new_id, utc_now
    from kernel.contracts.enums import RunStatus
    from kernel.graphs import run_control

    store = run_control.open_store(install_root)
    store.save_interaction(run_id, HumanQuestion(
        id="int-00000000000000aa", work_item_id=new_id("work"), question=QUESTION,
        free_text_allowed=True, state_revision=0))
    record = store.get_run(run_id)
    store.update_run(record.model_copy(
        update={"status": RunStatus.WAITING_HUMAN, "updated_at": utc_now()}))


def _check(run_id: str, response: dict[str, Any], *, install_root: Path) -> None:
    """The route's say on an answer before it is recorded."""
    if response.get("free_text") == REFUSE_WORDS:
        raise ValueError(REFUSAL_TEXT)


def _resume(run_id: str, answer: dict[str, Any], *, install_root: Path) -> None:
    """Continue with the recorded answer; writes one report file per continuation."""
    from kernel.contracts.base import utc_now
    from kernel.contracts.enums import RunStatus
    from kernel.graphs import run_control

    store = run_control.open_store(install_root)
    job = json.loads((store.run_dir(run_id) / "request.json").read_text(encoding="utf-8"))
    workspace = Path(job["workspace"])
    record = store.get_run(run_id)
    report = {"pid": os.getpid(), "run_id": run_id, "answer": answer,
              "status_at_resume": record.status.value,
              "recorded": store.get_submission(run_id, answer["interaction_id"]) is not None}
    partial_file = workspace / f"{os.getpid()}.partial"
    partial_file.write_text(json.dumps(report), encoding="utf-8")
    os.replace(partial_file, workspace / f"resume-{run_id}-{os.getpid()}.json")
    deadline = time.monotonic() + 90
    while (workspace / HOLD).exists() and not (workspace / RELEASE).exists():
        if time.monotonic() > deadline:
            raise TimeoutError("the test never released the gate")
        time.sleep(0.05)
    record = store.get_run(run_id)
    store.update_run(record.model_copy(
        update={"status": RunStatus.COMPLETED, "updated_at": utc_now()}))


def _entry(*pair: Any) -> tuple[Any, ...]:
    return pair


def routes() -> dict[str, Any]:
    """The test registry. Without Route.load_answer the route simply declares no resume."""
    from kernel.graphs.routes import Route

    extra: dict[str, Any] = {}
    if "load_answer" in {field.name for field in dataclasses.fields(Route)}:
        extra["load_answer"] = partial(_entry, _check, _resume)
    made = {ROUTE: Route(name=ROUTE, load=partial(_entry, Request, _start), **extra),
            "mute-route": Route(name="mute-route", load=partial(_entry, Request, _start))}
    return made


def worker_command(code_root: str, install_root: str, pid_dir: str, config_dir: str) -> list[str]:
    """What the command starts as a run's process."""
    return [sys.executable, "-I", "-B", "-X", "utf8", __file__, "worker", code_root,
            install_root, pid_dir, config_dir]


def main(argv: list[str]) -> int:
    mode, code_root, install_root, pid_dir, config_dir, *args = argv
    sys.path.insert(0, code_root)
    if mode == "worker":
        (Path(pid_dir) / f"{os.getpid()}.pid").write_text("", encoding="utf-8")
        from kernel.graphs import worker

        return worker.main(args, install_root=Path(install_root), routes=routes())
    from kernel.graphs import cli

    seam: dict[str, Any] = {
        "routes": routes(), "config_dir": Path(config_dir),
        "worker_command": worker_command(code_root, install_root, pid_dir, config_dir)}
    return cli.main(args, install_root=Path(install_root), **seam)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
