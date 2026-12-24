"""
MODULE: tests.kernel.integration.run_list.test_bo_4600g_2_store
GOAL: Red-first test that both run stores write the state and the last change as one record.
BUSINESS CONTEXT: A state and a reason written apart can disagree after a lost write.
ARCHITECTURE: The port is exercised on the file store and the memory double; the record is built
    through RunRecord validation, so the test names no model class of the new field.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from kernel.contracts.enums import RunStatus
from kernel.persistence import MemoryRunStore, RunRecord, RunStorePort
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_list._last_change import change, moment, run_json_writes, stored

RUN = "run-bcb0b6ce3bd04c6b"
WHY = "run finished: 5 proposals in report.md"
CHANGE = {"by": "runner", "channel": None, "at": "2026-12-22T08:02:30Z", "why": WHY}


class TestOneStoreUpdate(unittest.TestCase):
    """Status and last change are one write, or none."""

    def test_last_change_is_written_with_the_state_in_one_store_update(self) -> None:
        # covers: BO-4600g-2
        # angle: real_artifact
        self.assertIn("last_status_change", RunRecord.model_fields,
                      "the run record has no last change")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            stores: tuple[tuple[str, RunStorePort], ...] = (
                ("file", FileRunStore(root)), ("memory", MemoryRunStore()))
            for name, store in stores:
                with self.subTest(store=name):
                    self.check(store)
            path = root / "runs" / RUN / "run.json"
            self.assertEqual(change(stored(root, RUN)["last_status_change"]),
                             ("runner", None, moment(8, 2, 30), WHY))
            again = FileRunStore(root).get_run(RUN).model_dump(mode="json")
            self.assertEqual(again["status"], "completed")
            self.assertEqual(change(again["last_status_change"]),
                             ("runner", None, moment(8, 2, 30), WHY))

            old = stored(root, RUN)
            del old["last_status_change"]  # as a run recorded before the field
            path.write_text(json.dumps(old), encoding="utf-8")
            loaded = FileRunStore(root).get_run(RUN).model_dump(mode="json")
            self.assertEqual((loaded["status"], loaded["last_status_change"]),
                             ("completed", None))

    def check(self, store: RunStorePort) -> None:
        """A lost compare writes neither; the winning one writes both at once."""
        store.create_run(RunRecord(run_id=RUN, root_task_id="task-1"))
        done = RunRecord.model_validate({
            **store.get_run(RUN).model_dump(), "status": RunStatus.COMPLETED,
            "state_revision": 1, "last_status_change": CHANGE})
        with run_json_writes() as writes:
            self.assertFalse(store.compare_and_update(done, 9))
            kept = store.get_run(RUN).model_dump(mode="json")
            self.assertEqual((kept["status"], kept["last_status_change"]), ("running", None))
            self.assertEqual(writes, [])
            self.assertTrue(store.compare_and_update(done, 0))
        if isinstance(store, FileRunStore):
            self.assertEqual([(w["status"], w["last_status_change"]["why"]) for w in writes],
                             [("completed", WHY)])
        got = store.get_run(RUN).model_dump(mode="json")
        self.assertEqual(got["status"], "completed")
        self.assertEqual(change(got["last_status_change"]),
                         ("runner", None, moment(8, 2, 30), WHY))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first test from the test design. (#BO-4600g-2)
# ====================================================================
