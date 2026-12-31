"""Red-first test of BO-4600f-2: the recorded criteria ids and branch survive both stores."""

from __future__ import annotations

import json

from kernel.persistence.base import RunRecord
from kernel.persistence.memory import MemoryRunStore
from kernel.persistence.run_store import FileRunStore


def test_recorded_criteria_ids_round_trip_in_both_stores(tmp_path):
    # covers: BO-4600f-2
    # angle: real_artifact
    wanted = {"run-a": ["UXP-500a-1", "UXP-500a-2"], "run-b": []}
    for store, reader in ((FileRunStore(tmp_path), lambda: FileRunStore(tmp_path)),
                          (memory := MemoryRunStore(), lambda: memory)):
        for run_id, ac_ids in wanted.items():
            store.create_run(RunRecord(
                run_id=run_id, root_task_id="task-1", ac_ids=ac_ids, branch="ac/resume"))
        for run_id, ac_ids in wanted.items():
            record = reader().get_run(run_id)
            assert (record.ac_ids, record.branch) == (ac_ids, "ac/resume"), type(store).__name__

    assert json.loads((tmp_path / "runs" / "run-b" / "run.json").read_text(
        encoding="utf-8"))["ac_ids"] == []
    FileRunStore(tmp_path).create_run(RunRecord(run_id="run-old", root_task_id="task-1"))
    path = tmp_path / "runs" / "run-old" / "run.json"
    old = json.loads(path.read_text(encoding="utf-8"))
    old.pop("ac_ids", None)
    path.write_text(json.dumps(old), encoding="utf-8")
    assert FileRunStore(tmp_path).get_run("run-old").ac_ids is None
