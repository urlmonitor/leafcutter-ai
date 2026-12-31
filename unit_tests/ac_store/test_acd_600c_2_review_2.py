"""
MODULE: unit_tests/ac_store/test_acd_600c_2_review_2.py
GOAL: Regression test for a gap the review of the ACD-600c-2-i build found: the
    writer must read a parent's children again before it writes, whatever an
    older ProofRun still holds.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_2_helpers as h  # noqa: E402
from _acd_600c_2_helpers import FIN, MID  # noqa: E402

_STALE_WRITER_DRIVER = """\
import yaml
from _proof_run import ProofRun
from mark_ac_done import mark_ac_done

ac_root, test_root, child = Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
run = ProofRun(ac_root=ac_root, test_root=test_root)
data = yaml.safe_load(child.read_text(encoding="utf-8"))
data["work_status"] = "todo"
child.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
print(json.dumps(mark_ac_done("BO-9500a", ac_root, test_root=test_root, proof_run=run)))
"""


def test_the_writer_sees_a_child_reopened_after_the_run_read_the_store(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: discrimination
    store = h.project(tmp_path)
    # in_progress: the writer then has nothing to change on an unfinished parent.
    store.finished(parent_work_status="in_progress")
    before = store.path(MID).read_bytes()

    h.drive(store, _STALE_WRITER_DRIVER, store.ac_root, store.test_root, store.path(FIN))

    assert store.path(MID).read_bytes() == before, store.read(MID)
