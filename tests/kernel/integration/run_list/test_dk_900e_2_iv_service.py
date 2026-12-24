"""
MODULE: tests.kernel.integration.run_list.test_dk_900e_2_iv_service
GOAL: Red-first tests of what the real kernel service records and what the list reads from it.
BUSINESS CONTEXT: The name and the reason of a run exist only if the service writes them.
ARCHITECTURE: Real KernelService runs of the scenario rig (only Jev and the tracer are doubles);
    run.json and the list are read from the run files the service wrote.
"""

from __future__ import annotations

import json
from typing import Any
from unittest import mock

from kernel.contracts import TaskInput
from kernel.contracts.enums import RunStatus
from tests.kernel.integration.run_list._reading import quiet
from tests.kernel.integration.run_list._runs import instant
from tests.kernel.integration.scenario_support import ScenarioCase, answer_human
from tests.kernel.run_list_support import make_install

LINE = "Decide how decision records are filed."


class RunFiles(ScenarioCase):
    """A scenario run plus an install whose run location is the service's run root."""

    def setUp(self) -> None:
        super().setUp()
        self.install, _ = make_install(self.run_root.parent, log_root=self.run_root)

    def run_json(self, run_id: str) -> dict[str, Any]:
        """Return the stored record."""
        path = self.run_root / "runs" / run_id / "run.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def entry(self, run_id: str) -> dict[str, Any]:
        """Return the run's list entry."""
        listed = quiet(["list"], self.install)["runs"]
        (entry,) = [e for e in listed if e["run_id"] == run_id]
        return entry

    def task_with_goal(self, goal: str, **kwargs: Any) -> TaskInput:
        """Return the primary domain's task asked with another request text."""
        data = self.task("primary", **kwargs).model_dump()
        return TaskInput.model_validate({**data, "goal": goal})

    def pause_on_preference(self) -> None:
        """Script Jev so the decision asks the person for a preference."""
        self.params["satisfies"] = {("c1", "A"): 0.95, ("c2", "A"): 0.9}
        self.params["preference"] = 0.95


class TestNameAndKind(RunFiles):
    """The name and the run kind are written when the run is created, and stay."""

    async def test_kernel_service_records_name_and_run_kind_in_run_json_at_start(self) -> None:
        # covers: DK-900e-2-iv
        # angle: real_artifact
        cases = (
            (f"\n\n   {LINE}   \nCompare JSON and YAML.  ", LINE),
            ("a" * 300, "a" * 100 + "..."),
            ("b" * 100, "b" * 100),
        )
        self.pause_on_preference()
        for goal, name in cases:
            paused = await self.service().start_run(self.task_with_goal(goal, known_basis=True))
            self.assertEqual(paused.status, RunStatus.WAITING_HUMAN)
            stored = self.run_json(paused.run_id)
            self.assertEqual((stored.get("name"), stored.get("run_kind")), (name, "decision"))

        self.params["preference"] = 0.05
        final = await self.service().resume_run(
            paused.run_id, answer_human(paused, {"free_text": "Offline first."}))
        stored = self.run_json(final.run_id)
        self.assertEqual((stored.get("name"), stored.get("run_kind")), (name, "decision"))


class TestEndReason(RunFiles):
    """Why a run failed is written by the service; a completed run has none."""

    async def test_kernel_service_records_why_a_run_ended(self) -> None:
        # covers: DK-900e-2-iv
        # angle: real_artifact
        self.route_choice = "__NONE__"
        blocked = await self.service().start_run(self.task("primary", request=False))
        self.assertEqual(blocked.status, RunStatus.BLOCKED)
        reason = self.run_json(blocked.run_id).get("end_reason")
        assert reason is not None, "end_reason was not recorded"
        self.assertEqual(reason["code"], "no_capability")
        self.assertIn("no capability", reason["text"])
        self.assertNotIn("no_capability", reason["text"])
        self.assertNotIn("can_do", reason["text"])
        self.assertEqual(self.entry(blocked.run_id)["reason"], reason)

        self.route_choice = "decision"
        self.params["satisfies"] = {("c1", "A"): 0.95, ("c2", "A"): 0.9}
        done = await self.service().start_run(self.task("primary", known_basis=True))
        self.assertEqual(done.status, RunStatus.COMPLETED)
        stored = self.run_json(done.run_id)
        self.assertIn("end_reason", stored)
        self.assertIsNone(stored["end_reason"])

        limits = self.config.limits.model_copy(update={
            "langgraph_recursion_limit": 3, "max_scheduler_iterations": 100})
        self.config = self.config.model_copy(update={"limits": limits})
        stopped = await self.service().start_run(self.task("primary", known_basis=True))
        self.assertEqual(stopped.status, RunStatus.BLOCKED)
        stored = self.run_json(stopped.run_id)
        reason = stored.get("end_reason")
        assert reason is not None, "end_reason was not recorded"
        self.assertEqual(reason["code"], "recursion_limit")
        self.assertIn("langgraph_recursion_limit", reason["text"])
        self.assertIn("3", reason["text"])
        entry = self.entry(stopped.run_id)
        self.assertEqual((entry["status"], entry["reason"]), ("failed", reason))
        self.assertEqual(instant(entry["last_change_at"]), instant(stored["updated_at"]))
        history = quiet(["status", stopped.run_id], self.install)["history"]
        self.assertEqual([h["kind"] for h in history].count("ended"), 1)
        self.assertEqual(history[-1]["kind"], "ended")


class TestPartialEnding(RunFiles):
    """A run that would ask for the same evidence again ends with a part only."""

    domains = ()  # an empty repository: research finds nothing, the basis never changes

    async def test_partial_ending_reads_failed_with_the_cause_of_the_partial_result(self) -> None:
        # covers: DK-900e-2-iv
        # angle: real_artifact
        self.params["sufficient"] = 0.05
        self.params["missing"] = "missing_implementation_fact"
        self.params["satisfies"] = {("c1", "A"): 0.95, ("c2", "A"): 0.9}
        ended = await self.service().start_run(self.task("primary", known_basis=True))
        self.assertEqual(ended.status, RunStatus.PARTIAL, ended.limitations)
        self.assertTrue(any(x.startswith("no progress:") for x in ended.limitations))
        stored = self.run_json(ended.run_id)
        self.assertEqual(stored["status"], "partial")
        reason = stored.get("end_reason")
        assert reason is not None, "end_reason was not recorded"
        self.assertEqual(reason["code"], "no_progress")
        self.assertIn("request already made", reason["text"])
        self.assertNotIn("no progress:", reason["text"])
        entry = self.entry(ended.run_id)
        self.assertEqual((entry["status"], entry["reason"]), ("failed", reason))

        run_dir = self.run_root / "runs" / ended.run_id
        del stored["end_reason"]  # as a run recorded before the field
        (run_dir / "run.json").write_text(json.dumps(stored), encoding="utf-8")
        self.assertEqual(self.entry(ended.run_id)["reason"], reason)

        report_path = run_dir / "artifacts" / "report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        limitations = report["outcome"]["limitations"]
        report["outcome"]["limitations"] = [
            "unrelated: first", *limitations, "unrelated: last"]
        report_path.write_text(json.dumps(report), encoding="utf-8")
        self.assertEqual(self.entry(ended.run_id)["reason"], reason)


class TestAnswerInProgress(RunFiles):
    """While the kernel works with an answer, run.json still holds the pause."""

    async def test_real_run_reads_waiting_at_its_pause_and_running_while_its_answer_is_worked_on(
        self,
    ) -> None:
        # covers: DK-900e-2-iv
        # angle: real_artifact
        self.pause_on_preference()
        paused = await self.service().start_run(self.task("primary", known_basis=True))
        run_id = paused.run_id
        question = paused.pending_interaction
        assert question is not None
        self.assertEqual(self.entry(run_id)["status"], "waiting_human")
        pause = self.run_json(run_id)["updated_at"]
        seen: list[tuple[dict[str, Any], str, str]] = []
        original = self.jev.assess

        async def looking(*args: Any, **kwargs: Any) -> Any:
            if not seen:
                env = self.env
                assert env is not None
                ledger = env.run_store.get_submission(run_id, question.id)
                seen.append((self.entry(run_id), self.run_json(run_id)["updated_at"],
                             ledger.accepted_at.isoformat() if ledger else ""))
            return await original(*args, **kwargs)

        self.params["preference"] = 0.05
        service = self.service()
        response = answer_human(paused, {"free_text": "Offline first."})
        with mock.patch.object(self.jev, "assess", looking):
            await service.resume_run(run_id, response)
        self.assertTrue(seen, "no provider call during the continuation")
        entry, updated, accepted = seen[0]
        self.assertEqual(updated, pause)
        self.assertTrue(accepted, "the ledger entry is written before the work")
        self.assertGreater(instant(accepted), instant(updated))
        self.assertEqual(entry["status"], "running")
        self.assertIsNone(entry["waiting_for"])


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first tests from the test design. (#DK-900e-2-iv)
# ====================================================================
