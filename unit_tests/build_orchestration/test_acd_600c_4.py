"""
MODULE: unit_tests/build_orchestration/test_acd_600c_4.py
GOAL: RED tests for ACD-600c-4: finalize names the parents it would close in its merge
    question and closes exactly those with their last child.

Real derive and close subprocesses over a real scratch repository, and the real
finalize-feature.js under the workflow-engine harness with those replies.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_600c_4_helpers as f  # noqa: E402  (also puts the harness on sys.path)
import _bo400e3_finalize_harness as H  # noqa: E402
from _bo400e3_support import A02, SCRIPTS, SIGNED, as_json  # noqa: E402

sys.path.insert(0, str(SCRIPTS / "build_orchestration"))
from _fcs_records import set_digest  # noqa: E402

ROLLUP = SCRIPTS / "ac_store" / "close_finished_parents.py"

WITHOUT_PARENTS = [
    {"kind": "ticket", "id": "alpha-02.md", "path": A02, "status": "todo"},
    {"kind": "ac", "id": f.CRITERION, "path": f.CRITERION_FILE, "status": "todo"},
]


def _lines_of(text: str, first_token: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.split() and ln.split()[0] == first_token]


class _Case(unittest.TestCase):
    def derive(self, store):
        return store.derive(branch=f.BRANCH)

    def would_close_now(self, store) -> list[str]:
        """Control: the parents the real roll-up would close on the records as they are now."""
        proc = subprocess.run(
            [sys.executable, str(ROLLUP), "--ac-root", str(store.repo / "docs" / "acceptance-criteria"),
             "--test-root", str(store.repo), "--from", f.CRITERION, "--report-only"],
            cwd=store.scratch, env=store.env, capture_output=True, text=True, check=False, timeout=240,
        )
        return [e["id"] for e in as_json(self, proc)["would_close"]]

    def confirmed(self):
        store = f.alpha_store(self)
        derived = self.derive(store)
        closed = store.close(derived["set_file"])
        first, second = H.confirmed_run(f.BRANCH, str(store.repo), derive=derived, close=closed)
        return store, derived, closed, first, second


class TestMergeQuestion(_Case):
    def test_merge_question_lists_the_parent_that_closes_with_its_last_child(self):
        # covers: ACD-600c-4
        # angle: reachability
        store = f.alpha_store(self)
        derived = self.derive(store)
        first = H.first_run(f.BRANCH, str(store.repo), derive=derived)

        record, _prompt = H.closure_pause(first)
        question = record["question"]["prompt"]
        for token, path in (("alpha-02.md", A02), (f.CRITERION, f.CRITERION_FILE),
                            (f.PARENT, f.PARENT_FILE)):
            lines = _lines_of(question, token)
            self.assertEqual(len(lines), 1, f"one line for {token} in: {question}")
            self.assertIn(path, lines[0])
            self.assertIn("todo", lines[0].split())
        parent_line = _lines_of(question, f.PARENT)[0]
        self.assertIn("parent", parent_line.lower())
        self.assertRegex(parent_line, rf"(?<![\w-]){re.escape(f.CRITERION)}(?![\w-])")
        self.assertEqual(_lines_of(question, f.GOAL), [])
        self.assertNotIn(f.GOAL_FILE, question)

        by_id = {r["id"]: r for r in derived["records"]}
        self.assertEqual(sorted(by_id), sorted(["alpha-02.md", f.CRITERION, f.PARENT]))
        self.assertEqual(by_id[f.PARENT].get("closes_with"), [f.CRITERION])
        self.assertEqual(by_id[f.PARENT]["path"], f.PARENT_FILE)
        for other in ("alpha-02.md", f.CRITERION):
            self.assertEqual(sorted(by_id[other]), ["id", "kind", "path", "status"])

    def test_only_a_parent_the_report_only_rollup_would_close_enters_the_set_and_its_digest(self):
        # covers: ACD-600c-4
        # angle: discrimination
        store = f.alpha_store(self, done_child="todo")
        before = self.derive(store)
        self.assertEqual(before["records"], WITHOUT_PARENTS)
        self.assertEqual(before["set_digest"], set_digest(WITHOUT_PARENTS))
        first = H.first_run(f.BRANCH, str(store.repo), derive=before)
        pause, _prompt = H.closure_pause(first)

        f.write_record(store, f.DONE_CHILD, "L2", "done")
        store.commit("finish the other child")
        after = self.derive(store)
        self.assertEqual(f.ids(after), ["alpha-02.md", f.CRITERION, f.PARENT])
        self.assertNotIn(f.GOAL, f.ids(after))
        self.assertNotEqual(after["set_digest"], before["set_digest"])
        resumed = H.resume_run(f.BRANCH, str(store.repo), pause, "confirm", derive=after)
        self.assertIn("closure_set_changed", str(resumed.result))
        self.assertIn(after["listing_text"], resumed.result["message"])
        self.assertEqual(H.calls(resumed, H.CLOSE), [])

        copy = store.scratch / "nocommand" / "scripts" / "build_orchestration"
        shutil.copytree(SCRIPTS / "build_orchestration", copy, ignore=shutil.ignore_patterns("__pycache__"))
        proc = subprocess.run(
            [sys.executable, str(copy / "finalize_closable_set.py"), "derive", "--worktree",
             str(store.repo), "--branch", f.BRANCH, "--base-ref", "origin/main"],
            cwd=store.scratch, env=store.env, capture_output=True, text=True, check=False, timeout=180,
        )
        unjudged = as_json(self, proc)
        self.assertEqual(unjudged["records"], WITHOUT_PARENTS)
        listing = unjudged["listing_text"].lower()
        self.assertIn("parent", listing)
        self.assertIn("could not be judged", listing)
        self.assertIn("close_finished_parents", listing)

        parent = store.repo / f.PARENT_FILE
        parent.write_bytes(parent.read_bytes() + b"# half-finished edit\n")
        dirty = self.derive(store)
        self.assertEqual(
            (dirty["outcome"], dirty["reason_code"]), ("undeterminable", "uncommitted_record_changes")
        )

    def test_a_rollup_that_takes_too_long_leaves_the_set_without_parents_and_says_so(self):
        # covers: ACD-600c-4
        # angle: failure
        store = f.alpha_store(self)
        root = f.slow_rollup(store)
        proc = f.run_closer(store, root, 6, "derive", "--worktree", str(store.repo),
                            "--branch", f.BRANCH, "--base-ref", "origin/main")
        derived = as_json(self, proc)
        self.assertEqual((derived["outcome"], derived["records"]), ("closable", WITHOUT_PARENTS))
        self.assertIn("could not be judged", derived["listing_text"])
        self.assertIn("did not finish within", derived["listing_text"])

        first = H.first_run(f.BRANCH, str(store.repo), derive=derived)
        sent = json.loads(H.prompt_of(H.calls(first, "step-3.5-derive-set")[0]))
        budget = int(re.search(
            r"^COMMAND_SECONDS = (\d+)$",
            (SCRIPTS / "build_orchestration" / "_fcs_parents.py").read_text(encoding="utf-8"),
            re.MULTILINE,
        ).group(1))
        self.assertGreater(budget, 300)
        self.assertLess(budget * 1000, sent["bash_timeout_ms"])
        self.assertLessEqual(sent["bash_timeout_ms"], 600000)

    def test_no_parent_is_listed_while_a_childs_record_or_test_is_uncommitted(self):
        # covers: ACD-600c-4
        # angle: discrimination
        store = f.alpha_store(self, done_child="todo")
        f.write_record(store, f.DONE_CHILD, "L2", "done")
        record = self.derive(store)
        self.assertEqual(record["records"], WITHOUT_PARENTS)
        self.assertIn("uncommitted changes", record["listing_text"])
        self.assertIn(f.DONE_CHILD, record["listing_text"])

        store = f.alpha_store(self, proven=False)
        f.write_proof(store, f.DONE_CHILD)
        new_test = self.derive(store)
        self.assertEqual(new_test["records"], WITHOUT_PARENTS)
        self.assertIn("uncommitted changes", new_test["listing_text"])

        # A covering test needs no test_ name: the proof reads the tag in any code file.
        named = store.repo / "tests" / f"test_{f.DONE_CHILD.lower().replace('-', '_')}.py"
        named.rename(named.with_name("flow_checks.py"))
        other_name = self.derive(store)
        self.assertEqual(other_name["records"], WITHOUT_PARENTS)
        self.assertIn("flow_checks.py", other_name["listing_text"])
        named.with_name("flow_checks.py").rename(named)

        store.commit("prove the other child")
        self.assertEqual(f.ids(self.derive(store)), ["alpha-02.md", f.CRITERION, f.PARENT])

    def test_preparing_the_question_changes_no_record(self):
        # covers: ACD-600c-4
        # angle: criterion
        store = f.alpha_store(self)
        before = f.record_bytes(store)
        derived = self.derive(store)
        first = H.first_run(f.BRANCH, str(store.repo), derive=derived)

        self.assertEqual(f.record_bytes(store), before)
        record, _prompt = H.closure_pause(first)
        self.assertEqual(len(_lines_of(record["question"]["prompt"], f.PARENT)), 1)
        self.assertEqual(H.calls(first, H.CLOSE), [])


class TestClosing(_Case):
    def test_parent_criterion_and_ticket_land_in_one_commit_before_the_merge(self):
        # covers: ACD-600c-4
        # angle: reachability
        store, _derived, closed, _first, second = self.confirmed()

        dispatches = H.calls(second, H.COMMIT)
        self.assertEqual(len(dispatches), 1, H.labels(second))
        match = re.search(r"--run finalize-epic-x-20261012 ([^\n]+)", H.prompt_of(dispatches[0]))
        self.assertIsNotNone(match)
        paths = match.group(1).split()
        self.assertEqual(sorted(paths), sorted(f.THREE))
        order = second.agent_calls
        commit_at = order.index(dispatches[0])
        for later in [*H.merge_gate_pauses(second), *H.calls(second, H.MERGE)]:
            self.assertLess(commit_at, order.index(later))
        self.assertTrue(H.paused_at_merge_gate(second), second.result)

        head_before = store.head()
        answer = store.commit_via_step(paths)
        self.assertEqual(answer.get("status"), "committed", answer)
        self.assertEqual(store.git("rev-list", "--count", f"{head_before}..HEAD").strip(), "1")
        self.assertEqual(store.head_files(), sorted(f.THREE))
        self.assertEqual(store.ticket_status(A02), "done")
        self.assertEqual(store.ac_status(f.CRITERION), "done")
        self.assertEqual(store.ac_status(f.PARENT), "done")
        self.assertEqual(sorted(closed["commit_paths"]), sorted(f.THREE))

    def test_close_writes_no_parent_outside_the_approved_set(self):
        # covers: ACD-600c-4
        # angle: discrimination
        self._next_parent_became_closable_after_derive()
        self._parent_became_closable_for_a_set_without_one()

    def _next_parent_became_closable_after_derive(self):
        store = f.alpha_store(self)
        derived = self.derive(store)
        self.assertIn(f.PARENT, f.ids(derived))
        f.write_record(store, f.SIBLING, "L1", "done")
        f.write_proof(store, f.SIBLING)
        before = f.record_bytes(store)
        closed = store.close(derived["set_file"])
        after = f.record_bytes(store)

        self.assertEqual(after[f.GOAL_FILE], before[f.GOAL_FILE])
        self.assertEqual({p for p in after if after[p] != before.get(p)}, f.THREE)
        self.assertIn(f.GOAL, self.would_close_now(store), "control: the goal was closable")
        open_parents = {p["id"]: p for p in closed.get("open_parents", [])}
        self.assertIn(f.GOAL, open_parents)
        self.assertEqual(open_parents[f.GOAL]["reason_code"], "not_requested")

    def _parent_became_closable_for_a_set_without_one(self):
        store = f.alpha_store(self, done_child="todo")
        derived = self.derive(store)
        self.assertEqual(f.ids(derived), ["alpha-02.md", f.CRITERION])
        f.write_record(store, f.DONE_CHILD, "L2", "done")
        before = f.record_bytes(store)
        closed = store.close(derived["set_file"])
        after = f.record_bytes(store)

        self.assertEqual(after[f.PARENT_FILE], before[f.PARENT_FILE])
        self.assertEqual({p for p in after if after[p] != before.get(p)}, {A02, f.CRITERION_FILE})
        self.assertIn(f.PARENT, self.would_close_now(store), "control: the parent was closable")
        open_parents = {p["id"]: p for p in closed.get("open_parents", [])}
        self.assertEqual(open_parents.get(f.PARENT, {}).get("reason_code"), "not_requested")

    def test_a_source_criterion_that_is_a_parent_closes_with_its_child(self):
        # covers: ACD-600c-4
        # angle: criterion
        store = f.alpha_store(self)
        store.write_ticket(A02.replace("alpha-02", "alpha-03"), status="todo", phases=SIGNED,
                           source_ac=f.PARENT)
        store.commit("a ticket for the parent itself")
        derived = self.derive(store)
        self.assertIn(f.PARENT, f.ids(derived))
        self.assertNotIn("closes_with", {r["id"]: r for r in derived["records"]}[f.PARENT])

        closed = store.close(derived["set_file"])

        self.assertEqual(store.ac_status(f.PARENT), "done", closed)
        self.assertNotIn(f.PARENT, [p["id"] for p in closed["open_parents"]])
        self.assertIn(f.PARENT_FILE, closed["commit_paths"])

    def test_report_lists_the_closed_parent_and_the_next_parent_with_its_open_child(self):
        # covers: ACD-600c-4
        # angle: reachability
        _store, _derived, closed, _first, second = self.confirmed()

        open_parents = {p["id"]: p for p in closed.get("open_parents", [])}
        self.assertIn(f.GOAL, open_parents, closed)
        self.assertEqual(
            sorted(open_parents[f.GOAL]), ["children", "id", "path", "reason", "reason_code"]
        )
        payload = second.result
        self.assertRegex(f.report_entry(payload, f.PARENT), rf"^{f.PARENT} closed\b")
        goal = f.report_entry(payload, f.GOAL)
        self.assertIn(f.SIBLING, goal)
        self.assertIn("open", goal)
        self.assertEqual(payload.get("acs_closed"), 1, "the parent is not a source AC")
        self.assertEqual(payload.get("acs_skipped"), 0)


if __name__ == "__main__":
    unittest.main()
