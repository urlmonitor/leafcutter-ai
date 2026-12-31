"""
MODULE: tests.kernel.integration.run_list.test_bo_4600g_2_last_change
GOAL: Red-first tests of who or what changed a run last, when and why, as the real kernel service
    records it and the status command reports it.
BUSINESS CONTEXT: A person looking at a finished, cancelled or waiting run must be able to tell
    what happened to it.
ARCHITECTURE: Real KernelService over the scheduler rig and real file stores; only the clock is
    set by the test. The status is asked through the installed command surface. There is no cancel
    command yet, so a cancel enters through KernelService.cancel_run with the optional channel.
"""

from __future__ import annotations

import asyncio
import inspect
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any

from kernel.contracts import CapabilityInvocation, CapabilityResult, RunStatus, schema_ids
from kernel.contracts.enums import ActorKind
from kernel.contracts.task import Actor
from kernel.graphs.runtime import record_workspace
from kernel.interaction import SubmissionRejected
from kernel.service import KernelService
from tests.kernel.adapters.support import rig_environment
from tests.kernel.helpers import narrow
from tests.kernel.integration.run_list._last_change import (
    Clock,
    change,
    clock_at,
    moment,
    run_json_writes,
    stored,
)
from tests.kernel.integration.run_list._reading import quiet
from tests.kernel.integration.run_list._runs import instant, scramble_mtimes
from tests.kernel.integration.test_cancel import HUMAN, OTHER, Gate
from tests.kernel.interaction.support import human_proposal, human_rig, human_submission
from tests.kernel.run_list_support import make_install
from tests.kernel.scheduler.support import (
    Rig,
    completed,
    descriptor,
    retrieval_descriptor,
    waiting,
)

FIRST_QUESTION = "Which store should the cache use?"
SECOND_QUESTION = "Should the provider-unavailable case be covered by an offline stub test?"


def through(channel: str) -> dict[str, Any]:
    """Return the optional channel argument of a cancel."""
    return {"channel": channel}


def proposals_payload(count: int) -> dict[str, Any]:
    """Return an options.v1 payload with `count` proposals."""
    return {"options": [{"id": f"o{n}", "title": f"Proposal {n}",
                         "proposal_status": "proposed", "approval_status": "proposed",
                         "proposed_by": "test"} for n in range(1, count + 1)]}


class RunCase(unittest.IsolatedAsyncioTestCase):
    """A run root, the install that reads it and services over one rig."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base / "kernel"
        self.root.mkdir()
        self.install, _ = make_install(base, log_root=self.root)

    def service(self, rig: Rig) -> KernelService:
        """Return a service over a fresh environment (a new process)."""
        self.env = rig_environment(self.root, rig)
        return KernelService(self.env)

    def status(self, run_id: str) -> dict[str, Any]:
        """Return what the status command answers."""
        return quiet(["status", run_id], self.install)

    def assert_change(self, run_id: str, by: str, channel: str | None, at: datetime
                      ) -> str:
        """Check the status answer and run.json carry the change; return its reason."""
        answer = self.status(run_id)
        self.assertIn("last_status_change", answer)
        got = change(answer["last_status_change"])
        self.assertEqual(got[:3], (by, channel, at))
        self.assertEqual(change(stored(self.root, run_id).get("last_status_change")), got)
        return got[3]

    def assert_written_together(self, writes: list[dict[str, Any]], status: str,
                                by: str, channel: str | None, at: datetime) -> None:
        """Every write that says `status` already says who made it so, and no other does."""
        self.assertIn(status, [w["status"] for w in writes])
        for written in writes:
            value = written.get("last_status_change")
            ours = value is not None and (
                value["by"], value["channel"], instant(value["at"])) == (by, channel, at)
            self.assertEqual(ours, written["status"] == status,
                             f"status {written['status']} was written with {value}")


class TestCompletedRun(RunCase):
    """The runner's own change carries its time and its reason."""

    async def complete(self, clock: Clock, count: int, start: datetime, end: datetime) -> str:
        """Drive a run started at `start` that ends at `end` with `count` proposals."""
        rig = Rig([descriptor("decide.root", produces=schema_ids.OPTIONS)])

        def finish(inv: CapabilityInvocation) -> CapabilityResult:
            clock.now = end
            return completed(inv, schema_ids.OPTIONS, proposals_payload(count))

        rig.bind("decide.root", factory=finish)
        clock.now = start
        done = await self.service(rig).start_run(
            rig.task_input(requested_output_schema=schema_ids.OPTIONS))
        self.assertEqual(done.status, RunStatus.COMPLETED, done.limitations)
        report = Path(narrow(self.env.artifacts.absolute_path(done.run_id, "report.md")))
        self.assertIn(f"Proposal {count}", report.read_text(encoding="utf-8"))
        return done.run_id

    async def test_completed_run_names_runner_time_and_reason(self) -> None:
        # covers: BO-4600g-2
        # angle: criterion
        with clock_at(moment(8, 0)) as clock, run_json_writes() as writes:
            run_id = await self.complete(clock, 5, moment(8, 0), moment(8, 2, 30))
            why = self.assert_change(run_id, "runner", None, moment(8, 2, 30))
            self.assertEqual(why, "run finished: 5 proposals in report.md")
            self.assert_written_together(
                writes, "completed", "runner", None, moment(8, 2, 30))

            other = await self.complete(clock, 3, moment(9, 0), moment(9, 1))
            why = self.assert_change(other, "runner", None, moment(9, 1))
            self.assertEqual(why, "run finished: 3 proposals in report.md")


class TestCancel(RunCase):
    """A cancel by the person never reads as the runner's doing."""

    async def check_cancel_of_a_working_run(self) -> None:
        """The runner that stops afterwards keeps the person's cancel as the last change."""
        rig = Rig([descriptor("decide.root"), retrieval_descriptor()])
        gate = rig.bind("decide.root", Gate())
        rig.bind("retrieve.test",
                 factory=lambda inv: completed(inv, schema_ids.EVIDENCE_BUNDLE))
        run_id = "run-4600000000000002"
        with clock_at(moment(7, 40)) as clock, run_json_writes() as writes:
            running = asyncio.create_task(
                self.service(rig).start_run(rig.task_input(), run_id=run_id))
            await asyncio.wait_for(gate.started.wait(), 60)
            clock.now = moment(7, 54, 42)
            await self.service(rig).cancel_run(run_id, HUMAN, **through("atlas"))
            clock.now = moment(7, 55)
            gate.release.set()
            await asyncio.wait_for(running, 60)
            self.assert_change(run_id, "person", "atlas", moment(7, 54, 42))
            self.assert_written_together(
                writes, "cancelled", "person", "atlas", moment(7, 54, 42))

    async def test_cancel_by_the_person_names_person_channel_and_time(self) -> None:
        # covers: BO-4600g-2
        # angle: criterion
        self.assertIn("channel", inspect.signature(KernelService.cancel_run).parameters,
                      "KernelService.cancel_run takes no channel")
        rig = human_rig()
        with clock_at(moment(7, 40)) as clock:
            paused = await self.service(rig).start_run(rig.task_input())
            self.assertEqual(paused.status, RunStatus.WAITING_HUMAN)
            clock.now = moment(7, 54, 42)
            with run_json_writes() as writes:
                await self.service(rig).cancel_run(paused.run_id, HUMAN, **through("atlas"))
            why = self.assert_change(paused.run_id, "person", "atlas", moment(7, 54, 42))
            self.assertIn("cancel", why.lower())
            self.assert_written_together(
                writes, "cancelled", "person", "atlas", moment(7, 54, 42))

            first = stored(self.root, paused.run_id)
            clock.now = moment(9, 30)
            await self.service(rig).cancel_run(paused.run_id, OTHER, **through("terminal"))
            self.assertEqual(stored(self.root, paused.run_id), first)
        await self.check_cancel_of_a_working_run()

    async def test_cancel_without_a_channel_records_channel_null(self) -> None:
        # covers: BO-4600g-2
        # angle: boundary
        rig = human_rig()
        with clock_at(moment(7, 40)) as clock:
            paused = await self.service(rig).start_run(rig.task_input())
            clock.now = moment(7, 54, 42)
            with run_json_writes() as writes:
                done = await self.service(rig).cancel_run(paused.run_id, HUMAN)
            self.assertEqual(done.status, RunStatus.CANCELLED)
            why = self.assert_change(paused.run_id, "person", None, moment(7, 54, 42))
            self.assertIn("cancel", why.lower())
            self.assert_written_together(
                writes, "cancelled", "person", None, moment(7, 54, 42))

    async def test_cancel_by_the_agent_session_is_not_given_to_the_person(self) -> None:
        # covers: BO-4600g-2
        # angle: failure
        rig = human_rig()
        session = Actor(id="agent-session", kind=ActorKind.HOST)
        with clock_at(moment(7, 40)) as clock:
            paused = await self.service(rig).start_run(rig.task_input())
            clock.now = moment(7, 54, 42)
            await self.service(rig).cancel_run(paused.run_id, session)
            why = self.assert_change(paused.run_id, "runner", None, moment(7, 54, 42))
            self.assertIn("agent session", why)


class TestWaitingRun(RunCase):
    """A waiting run keeps the time and the question it asked, however often it is touched."""

    def two_question_rig(self, clock: Clock) -> Rig:
        """Return a rig that asks at 08:31 and, once answered, asks again at 08:38."""
        rig = Rig([descriptor("decide.root")])

        def step(inv: CapabilityInvocation) -> CapabilityResult:
            if inv.continuation is None:
                clock.now = moment(8, 31)
                return waiting(inv, human_proposal(FIRST_QUESTION), state={"phase": "first"})
            clock.now = moment(8, 38)
            return waiting(inv, human_proposal(SECOND_QUESTION), state={"phase": "second"})

        rig.bind("decide.root", factory=step)
        return rig

    async def test_waiting_run_keeps_its_question_time_after_many_reads(self) -> None:
        # covers: BO-4600g-2
        # angle: boundary
        with clock_at(moment(8, 30)) as clock:
            rig = self.two_question_rig(clock)
            first = await self.service(rig).start_run(rig.task_input())
            run_id = first.run_id
            answer = human_submission(
                narrow(first.pending_interaction).model_dump(mode="json"), run_id,
                {"choice_id": "sqlite"})
            asked = await self.service(rig).resume_run(run_id, answer)
            self.assertEqual(asked.status, RunStatus.WAITING_HUMAN)
            self.assertEqual(narrow(asked.pending_interaction).model_dump()["question"],
                             SECOND_QUESTION)

            why = self.assert_change(run_id, "runner", None, moment(8, 38))
            self.assertIn(SECOND_QUESTION, why)
            self.assertNotIn(FIRST_QUESTION, why)
            recorded = stored(self.root, run_id)["last_status_change"]

            clock.now = moment(8, 50)
            for _ in range(3):
                self.status(run_id)
                quiet(["list"], self.install)
                await self.service(rig).get_run(run_id)

            packet = narrow(asked.pending_interaction).model_dump(mode="json")
            stale = human_submission(packet, run_id, {"choice_id": "sqlite"})
            stale["expected_state_revision"] += 7
            clock.now = moment(9, 0)
            with self.assertRaises(SubmissionRejected):
                await self.service(rig).resume_run(run_id, stale)

            clock.now = moment(9, 10)  # the first answer again: run.json is written, no change
            replayed = await self.service(rig).resume_run(run_id, answer)
            self.assertEqual(replayed.status, RunStatus.WAITING_HUMAN)
            self.assertEqual(instant(stored(self.root, run_id)["updated_at"]), moment(9, 10))
            self.assertEqual(stored(self.root, run_id)["last_status_change"], recorded)

            clock.now = moment(9, 20)  # a write of run.json that is no change of state
            record_workspace(self.env.run_store, run_id, {
                "status": "ok", "kind": "scratch", "slug": "s", "branch": None,
                "workspace_path": str(self.root / "folder")})
            self.assertEqual(instant(stored(self.root, run_id)["updated_at"]), moment(9, 20))
            scramble_mtimes(self.root / "runs" / run_id)

            why_after = self.assert_change(run_id, "runner", None, moment(8, 38))
            self.assertEqual(why_after, why)
            self.assertEqual(stored(self.root, run_id)["last_status_change"], recorded)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first tests from the test design. (#BO-4600g-2)
# ====================================================================
