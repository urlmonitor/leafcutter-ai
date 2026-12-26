"""DK-900c-1: the usage record is a file of the run, read back by a new store instance.

Which file holds it is the coder's choice: no test here names a path or a store method, so the
counts need not be written a second time beside the step run that already holds them.
"""

from __future__ import annotations

import contextlib

from kernel.persistence import MemoryRunStore
from kernel.persistence.base import StepRun
from kernel.persistence.run_store import FileRunStore
from tests.kernel import run_usage_support as sup

ESCAPE = "../../escaped-step"


def _recorded(store):
    sup.new_run(store, sup.BUILD)
    sup.add_step(store, sup.BUILD, "nr-0301-4", "implement",
                 sup.usage_of(7100, 7400, 18300, 12400))
    return store


def _files(folder):
    return {p for p in folder.rglob("*") if p.is_file()}


def test_usage_record_file_is_written_beside_step_run_records_and_read_back(tmp_path):
    # covers: DK-900c-1
    # angle: real_artifact
    root = tmp_path / "root"
    store = _recorded(FileRunStore(root))

    found = sup.records(FileRunStore(root), sup.BUILD)

    assert [(r["run_id"], r["step_id"], r["agent"], r["total_tokens"]) for r in found] == [
        (sup.BUILD, "nr-0301-4", "python-coder", 45200)]
    run_dir = store.run_dir(sup.BUILD)
    assert any(b"python-coder" in p.read_bytes() for p in _files(run_dir)), "not on disk"
    in_memory = sup.records(_recorded(MemoryRunStore()), sup.BUILD)
    assert [{k: v for k, v in r.items() if k != "recorded_at"} for r in in_memory] == [
        {k: v for k, v in r.items() if k != "recorded_at"} for r in found]

    outside = _files(tmp_path) - _files(run_dir)
    store.append_step_run(sup.BUILD, StepRun(
        id=ESCAPE, node_id="review", node_kind="model", model_called=True, context_tokens=0,
        state_keys_read=[], outcome="completed", usage=[sup.usage_of(1, 1, 1, 1)]))
    with contextlib.suppress(ValueError, LookupError):
        sup.usage_module().record_usage(
            store, sup.BUILD, ESCAPE, agent="pr-reviewer", provider="claude",
            usage=[sup.usage_of(1, 1, 1, 1)])
    assert _files(tmp_path) - _files(run_dir) == outside, "a hostile step id left the run folder"
    assert not list(tmp_path.parent.glob("escaped-step*"))
