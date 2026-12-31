"""
MODULE: unit_tests/build_orchestration/test_acd_600c_4_i.py
GOAL: RED tests for ACD-600c-4-i: an approved parent stays open when the child it was
    waiting for is not closed after all.

The real set_ticket_status.py refuses alpha-02 while pull-request is still needed.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_600c_4_helpers as f  # noqa: E402  (also puts the harness on sys.path)
import _bo400e3_finalize_harness as H  # noqa: E402
from _bo400e3_support import A02, as_json  # noqa: E402


def _parent_result(case: unittest.TestCase, closed: dict) -> dict:
    entries = [r for r in closed["results"] if r["id"] == f.PARENT]
    case.assertEqual(len(entries), 1, closed)
    return entries[0]


class TestParentNotClosedAfterAll(unittest.TestCase):
    def approved(self, **kw):
        """A store and the derived set, which holds the parent."""
        store = f.alpha_store(self, **kw)
        derived = store.derive(branch=f.BRANCH)
        self.assertIn(f.PARENT, f.ids(derived))
        return store, derived

    def test_approved_parent_stays_byte_identical_when_its_childs_ticket_is_refused(self):
        # covers: ACD-600c-4-i
        # angle: discrimination
        store, derived = self.approved(refused=True)
        before = store.read(f.PARENT_FILE)
        closed = store.close(derived["set_file"])

        self.assertEqual(store.read(f.PARENT_FILE), before)
        self.assertEqual(_parent_result(self, closed)["result"], "left_open")
        self.assertNotIn(f.PARENT_FILE, closed["commit_paths"])
        ticket = [r for r in closed["results"] if r["id"] == "alpha-02.md"][0]
        self.assertEqual(ticket["result"], "refused")

        control, control_set = self.approved()
        control_closed = control.close(control_set["set_file"])
        self.assertEqual(_parent_result(self, control_closed)["result"], "closed")
        self.assertEqual(control.ac_status(f.PARENT), "done")
        self.assertIn(f.PARENT_FILE, control_closed["commit_paths"])

    def test_finalize_report_names_the_approved_parent_left_open_and_its_open_child(self):
        # covers: ACD-600c-4-i
        # angle: reachability
        store, derived = self.approved(refused=True)
        closed = store.close(derived["set_file"])
        self.assertEqual([r for r in closed["results"] if r["result"] == "closed"], [])
        _first, second = H.confirmed_run(f.BRANCH, str(store.repo), derive=derived, close=closed)

        entry = f.report_entry(second.result, f.PARENT)
        self.assertIn("left open", entry)
        self.assertIn(f.CRITERION, entry)
        for call in H.calls(second, H.COMMIT):
            self.assertNotIn(f.PARENT_FILE, H.prompt_of(call))

    def test_scripts_root_without_the_rollup_command_leaves_listed_parents_open_with_the_cause(self):
        # covers: ACD-600c-4-i
        # angle: failure
        store, derived = self.approved()
        before = store.read(f.PARENT_FILE)
        closed = store.close(derived["set_file"], scripts_root=store.leaky_scripts([]))

        parent = _parent_result(self, closed)
        self.assertEqual(parent["result"], "left_open")
        self.assertIn("close_finished_parents", parent["reason"])
        self.assertEqual(store.read(f.PARENT_FILE), before)
        self.assertEqual(sorted(closed["commit_paths"]), sorted([A02, f.CRITERION_FILE]))
        self.assertEqual(store.ticket_status(A02), "done")
        self.assertEqual(store.ac_status(f.CRITERION), "done")

    def test_a_parent_written_before_the_rollup_was_stopped_is_reported_closed_and_committed(self):
        # covers: ACD-600c-4-i
        # angle: failure
        for written in (False, True):
            with self.subTest(written=written):
                store, derived = self.approved()
                before = store.read(f.PARENT_FILE)
                root = f.slow_rollup(store, f.PARENT_FILE if written else None)
                closed = as_json(self, f.run_closer(
                    store, root, 45, "close", "--worktree", str(store.repo),
                    "--set-file", derived["set_file"], "--scripts-root", str(root)))

                parent = _parent_result(self, closed)
                self.assertIn("did not finish within", closed["rollup_error"])
                self.assertEqual(store.ac_status(f.CRITERION), "done")
                if written:
                    self.assertEqual((parent["result"], parent["after"]), ("closed", "done"))
                    self.assertIn(f.PARENT_FILE, closed["commit_paths"])
                else:
                    self.assertEqual(parent["result"], "left_open")
                    self.assertIn("did not finish within", parent["reason"])
                    self.assertIn(
                        f"close_finished_parents.py --from {f.CRITERION}", parent["reason"])
                    self.assertEqual(store.read(f.PARENT_FILE), before)
                    self.assertNotIn(f.PARENT_FILE, closed["commit_paths"])


if __name__ == "__main__":
    unittest.main()
