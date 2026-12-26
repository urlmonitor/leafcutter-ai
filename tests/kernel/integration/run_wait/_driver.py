"""
MODULE: tests.kernel.integration.run_wait._driver
GOAL: Run one command of the run command surface as its own process and record what it did.
BUSINESS CONTEXT: DK-900e-3, -3-i, -5. A wait blocks, and "it started no model, left nothing
    behind and saw the change" can only be told from inside its process.
ARCHITECTURE: Not a test module. argv: <code_root> <install_root> <trace_dir> <setup-json>
    <command...>. reads.jsonl gets one line per read of a run record through the run store (the
    reader `status` uses); exit.json is written when the command returns. The setup may patch
    the command table and the Atlas-can-answer fact, and may pause the run right after the
    command's first read of it.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock


def main(argv: list[str]) -> int:
    """Patch, run the command, write what it did and return its exit code."""
    code_root, install, trace, setup, command = (
        argv[0], Path(argv[1]), Path(argv[2]), json.loads(argv[3]), argv[4:])
    sys.path.insert(0, code_root)

    from kernel.contracts import HumanQuestion
    from kernel.contracts.enums import RunStatus
    from kernel.graphs import run_control
    from kernel.persistence.run_store import FileRunStore
    from kernel.standalone_agent.cli import main as command_surface

    for name, present in setup.get("commands", {}).items():
        if present:
            run_control.COMMANDS.setdefault(
                name, {"help": "Stand-in.", "arguments": ["run_id"]})
        else:
            run_control.COMMANDS.pop(name, None)
    if "atlas" in setup:
        run_control.atlas_can_answer = lambda *_: setup["atlas"]

    seen: dict[str, list[str]] = {"spawned": [], "network": [], "checkpoints": []}
    children: list[subprocess.Popen] = []
    original_init = subprocess.Popen.__init__

    def tracked_init(self: subprocess.Popen, *args: Any, **kwargs: Any) -> None:
        original_init(self, *args, **kwargs)
        children.append(self)

    mock.patch.object(subprocess.Popen, "__init__", tracked_init).start()

    def audit(event: str, args: tuple) -> None:
        if event == "subprocess.Popen":
            seen["spawned"].append(str(args[1]))
        elif event == "socket.connect":
            seen["network"].append(str(args[1]))
        elif event in ("open", "sqlite3.connect") and "checkpoints" in str(args[0]):
            seen["checkpoints"].append(str(args[0]))

    original_get = FileRunStore.get_run
    state = {"pause": setup.get("pause_after_first_read"), "inside": False}

    def get_run(store: FileRunStore, run_id: str) -> object:
        record = original_get(store, run_id)
        if state["inside"]:
            return record
        with (trace / "reads.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({"run_id": run_id, "revision": record.state_revision,
                                  "status": record.status.value}) + "\n")
        pause = state["pause"]
        if pause and pause["run_id"] == run_id:
            state.update(pause=None, inside=True)
            store.save_interaction(run_id, HumanQuestion(
                id=pause["question_id"], work_item_id="work-" + "0" * 16, question="Made up?",
                free_text_allowed=True, state_revision=0, created_at=datetime.now(UTC)))
            store.update_run(record.model_copy(update={
                "status": RunStatus.WAITING_HUMAN,
                "state_revision": record.state_revision + 1}))
            state["inside"] = False
        return record  # what the caller saw before the pause

    mock.patch.object(FileRunStore, "get_run", get_run).start()
    sys.addaudithook(audit)
    code = command_surface(command, install_root=install)
    sys.stdout.flush()
    report = {
        **seen,
        "threads": [t.name for t in threading.enumerate() if t is not threading.main_thread()],
        "children_running": [c.pid for c in children if c.poll() is None],
        "langgraph_loaded": "langgraph" in sys.modules,
        "pause_applied": setup.get("pause_after_first_read") is not None and not state["pause"],
    }
    (trace / "exit.json").write_text(json.dumps(report), encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first driver for wait and result. (#DK-900e-3) (#DK-900e-5)
# ====================================================================
