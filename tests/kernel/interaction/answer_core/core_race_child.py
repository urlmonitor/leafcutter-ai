"""
MODULE: tests.kernel.interaction.answer_core.core_race_child
GOAL: Child process that answers waiting points through the core's public submit function: once
    (fresh-process reachability) or in step with a rival process (first-write-wins race).
BUSINESS CONTEXT: The Atlas server and the terminal command are separate processes; only real
    processes show that exactly one of two answers is written (DK-900f-5-i).
ARCHITECTURE: `python -m tests.kernel.interaction.answer_core.core_race_child <job.json>`. With `barrier` set
    the two children meet before every round. With `widen` the check-to-write window of the real
    FileRunStore is slowed, so an unguarded check-then-write lets both answers through. With
    `crash_on_resume` the process exits, like a kill, when the core hands over the resume value.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from kernel.contracts.base import utc_now
from kernel.persistence import run_store as run_store_module
from kernel.persistence.base import SubmissionRecord
from kernel.persistence.run_store import FileRunStore
from tests.kernel.interaction.answer_core import core_support as support

CRASH_CODE = 18
_WINDOW_S = 0.05


class _SlowReadStore(FileRunStore):
    """A file run store that pauses after finding no ledger entry."""

    def get_submission(self, run_id: str, interaction_id: str) -> SubmissionRecord | None:
        """Read like the real store, slowly when there is nothing to read."""
        found = super().get_submission(run_id, interaction_id)
        if found is None:
            time.sleep(_WINDOW_S)
        return found


def _widen() -> None:
    """Slow every ledger write."""
    for name in ("create_exclusive", "atomic_write_bytes"):
        real = getattr(run_store_module, name)

        def slow(path: Path, data: bytes, _real: Any = real) -> Any:
            time.sleep(_WINDOW_S)
            return _real(path, data)

        setattr(run_store_module, name, slow)


def _meet(barrier: Path, index: int, label: str) -> None:
    """Announce this round and wait until both processes have announced it."""
    (barrier / f"{index}-{label}").write_text("ready", encoding="utf-8")
    deadline = time.monotonic() + 120
    while len(list(barrier.glob(f"{index}-*"))) < 2:
        if time.monotonic() > deadline:
            raise TimeoutError(f"round {index}: the rival process never arrived")
        time.sleep(0.002)


def main(argv: list[str]) -> int:
    """Run the job's rounds and write one result per round to its `out` file."""
    task = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    store_type = FileRunStore
    if task.get("widen"):
        _widen()
        store_type = _SlowReadStore
    store = store_type(Path(task["root"]))
    results = []
    for index, turn in enumerate(task["rounds"]):
        resumed: list[Any] = []

        def resume(value: Any, _seen: list[Any] = resumed) -> None:
            if task.get("crash_on_resume"):
                os._exit(CRASH_CODE)
            _seen.append(dict(value))

        clock = utc_now
        if task.get("clock"):
            def clock() -> datetime:
                return datetime.fromisoformat(task["clock"])
        if task.get("barrier"):
            _meet(Path(task["barrier"]), index, task["label"])
        result = support.submit(store, turn["raw"], task["waiting"], task["channel"],
                                run_id=turn["run_id"], known_ids=task.get("known_ids", []),
                                resume=resume, clock=clock)
        results.append({
            "accepted": result.accepted, "replayed": result.replayed,
            "code": None if result.code is None else str(result.code),
            "message": result.message, "details": result.details, "resumed": resumed})
    Path(task["out"]).write_text(json.dumps(results, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
