"""
MODULE: unit_tests/workflows/test_inf_700a_5_i_finalize_teardown.py
GOAL: Prove INF-700a-5-i's teardown clause on its one host, finalize-feature's
    Step 7 worktree removal: before the worktree is removed, every routed
    learning written in it that the merged tree does not hold is named --
    destination, learning text, reason, and whether the record is still
    eligible -- and the removal still runs (fail-open).

Two layers, both behavioural:
  - The "what did not land" answer is the REAL completion_routing_cli.py
    ``observe`` subcommand run in a REAL linked git worktree whose branch was
    merged into a real origin's main -- the exact command finalize issues.
  - The wiring is finalize-feature.js itself, run under the Node-backed E2
    engine harness: the observation is dispatched before the removal, the
    removal step's own dispatch carries the announcement, the removal runs on
    every branch of the observation (named / nothing / unobtainable), and the
    run's status and step record are equal across them.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

_UNIT_TESTS_DIR = Path(__file__).resolve().parent.parent
if str(_UNIT_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS_DIR))

import workflows._inf700a5_fixtures as fx  # noqa: E402
from unit_tests.build_orchestration._workspace_maker_fixtures import link_checkout, unlink_checkout  # noqa: E402
from _workflow_engine_harness import (  # noqa: E402
    catch_up_continue_responses,
    finalize_baseline_responses,
    run_workflow_under_e2,
    shell_step_reply,
    workspace_ensure_reply,
)

_CLI = fx._REPO_ROOT / "scripts" / "knowledge" / "completion_routing_cli.py"
_JS = fx._REPO_ROOT / "templates" / "workflows-js" / "finalize-feature.js"
_PUBLISHED = "memory/inf700a5i_teardown_published.md"
_UNPUBLISHED = "memory/inf700a5i_teardown_unpublished.md"
_WT = "/tmp/inf700a5i-finalize-wt"
_OBSERVE_LABEL = "step-7-unpublished-learnings"
# BO-4300g-3-ii: step 7 clears through ONE workspace-maker `remove` command (no free-text agent prompt), and
# reads the PR state with ONE shell command; the announcement is carried in the run's own result.
_REMOVE_LABEL = "step-7-clear-workspace"
_THIRD = "memory/inf700a5i_teardown_third.md"
_MERGED_PROBE_LABEL = "step-7-pr-state"
_NOT_MERGED_HEADING = "branch not merged — every routed learning here is unpublished"


class _ScratchOriginCase(unittest.TestCase):
    """Real origin, real main clone, real linked worktree on branch ``feature``."""

    SEEDS = {_PUBLISHED: "seed a\n", _UNPUBLISHED: "seed b\n", _THIRD: "seed c\n"}

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        seed = fx.init_install_repo(root / "seed", self.SEEDS)
        self.origin = root / "origin.git"
        fx._run_git(["clone", "--bare", str(seed), str(self.origin)], root)
        self.main = root / "main"
        fx._run_git(["clone", str(self.origin), str(self.main)], root)
        self.wt = root / "wt-feature"
        link_checkout(self.main, ["-b", "feature", str(self.wt), "origin/main"])
        self.sink = root / "install-logs" / "knowledge_emissions.jsonl"
        self.state = root / "install-logs" / "harvest_state.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def cli(self, *args: str) -> dict:
        proc = subprocess.run(
            [sys.executable, str(_CLI), *args, "--sink", str(self.sink), "--state", str(self.state)],
            capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.splitlines()[-1])

    def emit(self, text: str, destination: str) -> None:
        fx.emit(self.sink, agent="python-coder", component="infrastructure",
                destination=destination, entry_kind="memory-project", text=text)

    def commit(self, label: str, *paths: str) -> None:
        (self.wt / "own_output.txt").write_text(f"{label}\n", encoding="utf-8")
        fx.commit_paths(self.wt, ["own_output.txt", *paths], label)

    def merge_branch(self) -> None:
        """The PR merge (finalize Step 4): branch into origin's main."""
        fx._run_git(["push", "origin", "feature"], self.wt)
        fx._run_git(["pull", "--no-rebase", "--no-edit", "origin", "feature"], self.main)
        fx._run_git(["push", "origin", "HEAD:main"], self.main)

    @staticmethod
    def named(observed: dict) -> dict:
        return {r["destination"]: r for r in observed["unwritten_records"]}


class TestTheObservationFinalizeIssuesAgainstAMergedBranch(_ScratchOriginCase):
    def test_only_the_learning_absent_from_the_merged_tree_is_named_and_removal_proceeds(
        self,
    ) -> None:
        # covers: INF-700a-5-i
        # angle: seam
        self.emit("teardown learning that was published", _PUBLISHED)
        self.emit("teardown learning that never left the worktree", _UNPUBLISHED)
        staged = self.cli("stage", "--working-dir", str(self.wt))
        self.assertEqual(sorted(staged["manifest"]), sorted([_PUBLISHED, _UNPUBLISHED]), staged)

        # The unit of work's own commit carries only one of the two writes,
        # then its branch is merged into origin's main (the PR merge, Step 4).
        self.commit("feature work", _PUBLISHED)
        self.merge_branch()
        merged = fx._run_git(["show", f"origin/main:{_UNPUBLISHED}"], self.wt).stdout
        self.assertNotIn("never left the worktree", merged)

        # Step 7's announcement: the exact subcommand finalize dispatches.
        observed = self.cli(
            "observe", "--working-dir", str(self.wt), "--commit-status", "ok", "--all-stages"
        )
        named = self.named(observed)
        self.assertEqual(set(named), {_UNPUBLISHED}, observed)
        record = named[_UNPUBLISHED]
        self.assertIn("never left the worktree", record["text"])
        self.assertEqual(record["reason"], "left_out_of_commit")
        self.assertIs(record["eligible"], True, "the shared sink outlives this removal")
        self.assertEqual(observed["written"], 1, observed)

        unlink_checkout(self.main, ["--force", str(self.wt)])
        self.assertFalse(self.wt.exists(), "the announcement must not stop the removal")


class TestTheTeardownObservationCoversEveryStageOnTheBranch(_ScratchOriginCase):
    """An epic drive stages once per ticket commit on ONE branch (INF-700a-1-iv), so the
    run record a teardown reads must hold every stage, not only the last one."""

    L1, L2, L3 = "ticket one learning", "ticket two learning never committed", "ticket three learning"

    def three_stages(self, *, break_third_stage: bool = False) -> None:
        self.emit(self.L1, _PUBLISHED)
        first = self.cli("stage", "--working-dir", str(self.wt))
        self.assertEqual(first["manifest"], [_PUBLISHED], first)
        self.commit("ticket 1", *first["manifest"])

        self.emit(self.L2, _UNPUBLISHED)
        second = self.cli("stage", "--working-dir", str(self.wt))
        self.assertEqual(second["manifest"], [_UNPUBLISHED], second)
        self.commit("ticket 2")  # the commit leaves the routed write behind
        # Per-commit semantics are unchanged: ticket 2's observe reports ticket 2's commit only.
        own = self.cli("observe", "--working-dir", str(self.wt), "--commit-status", "ok")
        self.assertEqual(set(self.named(own)), {_UNPUBLISHED}, own)
        self.assertEqual(own["written"], 0, own)

        self.emit(self.L3, _THIRD)
        saved_state = self.state.read_bytes() if self.state.exists() else None
        if break_third_stage:
            self.state.write_text("{ not json", encoding="utf-8")
        third = self.cli("stage", "--working-dir", str(self.wt))
        if break_third_stage:
            self.assertEqual(third["case"], "could_not_complete", third)
            self.assertEqual(third["manifest"], [], third)
            if saved_state is None:
                self.state.unlink()
            else:
                self.state.write_bytes(saved_state)
            self.commit("ticket 3")
        else:
            self.assertIn(_THIRD, third["manifest"], third)
            self.commit("ticket 3", _THIRD)

    def teardown_observe(self, status: str) -> dict:
        return self.cli(
            "observe", "--working-dir", str(self.wt), "--commit-status", status, "--all-stages"
        )

    def test_three_stages_merged_the_teardown_names_the_learning_never_committed(self) -> None:
        # covers: INF-700a-5-i
        # angle: seam
        self.three_stages()
        self.merge_branch()
        named = self.named(self.teardown_observe("ok"))
        self.assertEqual(set(named), {_UNPUBLISHED}, named)
        self.assertIn(self.L2, named[_UNPUBLISHED]["text"])
        self.assertEqual(named[_UNPUBLISHED]["reason"], "left_out_of_commit")
        self.assertIs(named[_UNPUBLISHED]["eligible"], True)
        unlink_checkout(self.main, ["--force", str(self.wt)])
        self.assertFalse(self.wt.exists())

    def test_a_later_stage_that_could_not_complete_does_not_erase_earlier_stages(self) -> None:
        # covers: INF-700a-5-i
        # angle: failure
        self.three_stages(break_third_stage=True)
        self.merge_branch()
        named = self.named(self.teardown_observe("ok"))
        self.assertEqual(set(named), {_UNPUBLISHED}, named)
        self.assertIn(self.L2, named[_UNPUBLISHED]["text"])

    def test_an_unmerged_branch_names_every_stages_write_including_committed_ones(self) -> None:
        # covers: INF-700a-5-i
        # angle: boundary
        self.three_stages()
        named = self.named(self.teardown_observe("not_run"))
        self.assertEqual(set(named), {_PUBLISHED, _UNPUBLISHED, _THIRD}, named)
        for destination, text in ((_PUBLISHED, self.L1), (_UNPUBLISHED, self.L2), (_THIRD, self.L3)):
            self.assertIn(text, named[destination]["text"])
            self.assertEqual(named[destination]["reason"], "stopped_before_publication")


def _finalize_responses(observe: Any) -> dict[str, Any]:
    """Label responses that drive finalize-feature.js through Step 7."""
    responses: dict[str, Any] = {
        "workspace-ensure": workspace_ensure_reply(_WT, branch="feature/teardown"),
        "gh-config": {"gh_target_account": None, "gh_repo": None},
        **finalize_baseline_responses(),
        "step-1-pr-probe": {"found": True, "number": 7, "url": "https://example.invalid/pull/7"},
        **catch_up_continue_responses(merge_sha="def5678"),
        "step-3-test-run": {"passed": True, "output": "ok", "failing_tests": []},
        "step-3.5-closure-probe": {"already_committed": True},
        "pre-step-4-sync-check": {"status": "up_to_date", "local_sha": "def5678",
                                  "origin_sha": "def5678"},
        "step-4-pr-state": {"state": "MERGED"},
        "step-5-sync-main": {"head_sha": "def5678", "head_message": "Merge PR #7"},
        "step-6-scope-detect": {"scope": "single-ticket", "tickets_in_scope": [],
                                "tickets_done": [], "tickets_not_done": [], "skipped": False},
        "step-7-worktree-probe": {"exists": True},
        _MERGED_PROBE_LABEL: shell_step_reply("MERGED\n"),
        _REMOVE_LABEL: shell_step_reply({"status": "ok", "code": "OK", "removed_path": _WT}),
    }
    if observe is not None:
        # BO-4300a-1-ia: the observation is a shell step -- the CLI prints the JSON, the executor relays it.
        responses[_OBSERVE_LABEL] = shell_step_reply(observe)
    return responses


def _observed(*records: dict[str, Any]) -> dict[str, Any]:
    return {"case": "completed", "read": 2, "written": 1, "unwritten": len(records),
            "manifest": [_PUBLISHED], "unwritten_records": list(records),
            "waiting": {"present": 2, "read": 2, "difference": 0, "records": [], "note": "n"},
            "detail": None}


_ELIGIBLE = {"destination": _UNPUBLISHED, "text": "the unpublished learning text",
             "reason": "left_out_of_commit", "eligible": True}
_SPENT = {"destination": "memory/spent.md", "text": "a spent record's text",
          "reason": "conflicts_with_merged_tree", "eligible": False}


class TestFinalizeAnnouncesBeforeTheRemovalAndStillRemoves(unittest.TestCase):
    def run_finalize(self, observe: Any) -> Any:
        result = run_workflow_under_e2(_JS, timeout=30, label_responses=_finalize_responses(observe))
        self.assertEqual(result.error, "", result.error)
        self.assertIsInstance(result.result, dict, result.stderr[-2000:])
        return result

    @staticmethod
    def calls(result: Any, label: str) -> list:
        return [c for c in result.agent_calls if c.label == label]

    def test_the_removal_step_names_each_unpublished_learning_before_it_runs(self) -> None:
        # covers: INF-700a-5-i
        # angle: seam
        result = self.run_finalize(_observed(_ELIGIBLE, _SPENT))
        observes = self.calls(result, _OBSERVE_LABEL)
        removals = self.calls(result, _REMOVE_LABEL)
        self.assertEqual((len(observes), len(removals)), (1, 1), [c.label for c in result.agent_calls])
        self.assertLess(observes[0].call_index, removals[0].call_index)
        self.assertIn(
            f"completion_routing_cli.py observe --working-dir {_WT} --commit-status ok --all-stages",
            str(observes[0].prompt),
        )
        # BO-4300g-3-ii: the removal is one maker command, so the announcement is carried in the run's result.
        payload = result.result
        announced = str(payload["message"])
        self.assertNotIn(_NOT_MERGED_HEADING, announced)
        for record in (_ELIGIBLE, _SPENT):
            self.assertIn(record["destination"], announced)
            self.assertIn(record["text"], announced)
            self.assertIn(record["reason"], announced)
        self.assertIn("still eligible", announced)
        self.assertIn("NOT eligible", announced)
        self.assertNotIn(_PUBLISHED, announced, "a published learning is not named")
        self.assertEqual(payload["status"], "ok", payload)
        self.assertIs(payload["worktree_removed"], True, payload)
        self.assertEqual(
            [r["destination"] for r in payload["unpublished_learnings"]],
            [_UNPUBLISHED, "memory/spent.md"],
        )

    def test_status_and_step_record_are_equal_with_and_without_an_unpublished_learning(
        self,
    ) -> None:
        # covers: INF-700a-5-i
        # angle: criterion
        clean = self.run_finalize(_observed()).result
        announced = self.run_finalize(_observed(_ELIGIBLE)).result
        for key in ("status", "completed_steps", "skipped_steps", "step_outcomes", "worktree_removed"):
            self.assertEqual(clean[key], announced[key], key)
        self.assertEqual(clean["unpublished_learnings"], [])
        self.assertNotEqual(clean["unpublished_learnings"], announced["unpublished_learnings"])

    def test_an_unobtainable_observation_degrades_to_a_shorter_report_never_a_halt(self) -> None:
        # covers: INF-700a-5-i
        # angle: failure
        for reply in ("no json in this reply at all", {"status": "ok"}, {"case": "did_not_run"}):
            with self.subTest(reply=reply):
                result = self.run_finalize(reply)
                self.assertEqual(len(self.calls(result, _REMOVE_LABEL)), 1)
                self.assertEqual(result.result["status"], "ok", result.result)
                self.assertIs(result.result["worktree_removed"], True)
                self.assertEqual(result.result["unpublished_learnings"], [])

    def test_an_unmerged_pr_announces_every_staged_write_as_unpublished_and_keeps_the_workspace(
        self,
    ) -> None:
        # covers: INF-700a-5-i
        # angle: failure
        # Step 4's `gh pr merge --auto` can leave the PR open; the branch head is then NOT merged.
        # BO-4300g-3-ii: an unmerged (or unreadable) PR keeps the workspace; the announcement is still made.
        stopped = {**_ELIGIBLE, "reason": "stopped_before_publication"}
        carried_on_head = {"destination": _PUBLISHED, "text": "on the branch, not on main",
                           "reason": "stopped_before_publication", "eligible": True}
        for probe in (shell_step_reply("OPEN\n"), "no json here at all"):
            with self.subTest(probe=probe):
                responses = _finalize_responses(_observed(stopped, carried_on_head, _SPENT))
                responses[_MERGED_PROBE_LABEL] = probe
                result = run_workflow_under_e2(_JS, timeout=30, label_responses=responses)
                probes = self.calls(result, _MERGED_PROBE_LABEL)
                observes = self.calls(result, _OBSERVE_LABEL)
                removals = self.calls(result, _REMOVE_LABEL)
                self.assertEqual((len(probes), len(observes), len(removals)), (1, 1, 0))
                self.assertLess(probes[0].call_index, observes[0].call_index)
                self.assertIn("--commit-status not_run --all-stages", str(observes[0].prompt))
                payload = result.result
                announced = str(payload["message"])
                self.assertIn(_NOT_MERGED_HEADING, announced)
                for record in (stopped, carried_on_head, _SPENT):
                    self.assertIn(record["destination"], announced)
                    self.assertIn(record["text"], announced)
                self.assertEqual(payload["status"], "ok", payload)
                self.assertIs(payload["worktree_removed"], False)
                self.assertEqual(payload["workspace_clearing"]["status"], "kept")
                self.assertEqual(
                    [r["reason"] for r in payload["unpublished_learnings"]],
                    ["branch_not_merged", "branch_not_merged", "conflicts_with_merged_tree"],
                )

    def test_no_observation_is_dispatched_when_the_worktree_is_already_gone(self) -> None:
        # covers: INF-700a-5-i
        # angle: boundary
        responses = _finalize_responses(_observed(_ELIGIBLE))
        responses["step-7-worktree-probe"] = {"exists": False}
        result = run_workflow_under_e2(_JS, timeout=30, label_responses=responses)
        self.assertEqual(self.calls(result, _OBSERVE_LABEL), [])
        self.assertEqual(result.result["status"], "ok", result.result)


if __name__ == "__main__":
    unittest.main()
