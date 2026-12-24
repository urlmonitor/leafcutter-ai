"""
MODULE: tests.kernel.interaction.test_dk900f5_core
GOAL: The core accepts a route graph's answer and records it before any resume, the kernel's runs go
    through the same core and both reach the same verdicts.
BUSINESS CONTEXT: One submission check and one ledger serve the scheduler and the route graphs (ADR-084 4.2).
ARCHITECTURE: Real core, real FileRunStore on a temporary durable root; see core_support.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC
from pathlib import Path
from types import FrameType
from typing import Any

from kernel.contracts import ActorKind
from kernel.interaction import SubmissionRejected
from tests.kernel.helpers import narrow
from tests.kernel.interaction.answer_core import core_support as s
from tests.kernel.interaction.support import (
    Started,
    human_proposal,
    human_rig,
    raw_submission,
    start,
)
from tests.kernel.scheduler.support import completed, two_phase, waiting


#: DELIVERY CONSTRAINT (DK-900f-5 notes): flipped to True only by the change that also ships the
#: kernel skill pointing people to Atlas or `leafcutter answer` for kernel runs.
KERNEL_CHANNEL_ENFORCED = False
CORE_FILE = "kernel/interaction/core.py"


class CoreCase(unittest.TestCase):
    """A temporary durable root holding one waiting run."""

    run_id = s.RUN

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = s.new_store(self.tmp / "logs", self.run_id)


class TestCoreAcceptsAndRecords(CoreCase):
    """The accepted answer is in the ledger before the graph may continue."""

    def test_core_accepts_terminal_answer_and_writes_the_ledger_entry(self) -> None:
        # covers: DK-900f-5
        # angle: criterion
        result = s.submit(self.store, s.answer(), clock=lambda: s.ANSWERED_AT)
        self.assertTrue(result.accepted, result.message)
        self.assertIsNone(result.code)
        self.assertEqual(s.ledger_files(self.store), [f"{s.QUESTION}.json"])
        entry = narrow(self.store.get_submission(s.RUN, s.QUESTION))
        self.assertEqual(entry.submission.response, {"choice_id": s.STUB})
        self.assertEqual(entry.channel, "terminal")
        self.assertEqual(narrow(entry.answerer).kind, ActorKind.HUMAN)
        self.assertEqual(entry.accepted_at, s.ANSWERED_AT)
        self.assertEqual(entry.accepted_at.utcoffset(), UTC.utcoffset(None))

    def test_ledger_entry_exists_before_the_graph_resumes(self) -> None:
        # covers: DK-900f-5
        # angle: criterion
        seen: list[tuple[Any, Any]] = []

        def resume(value: Any) -> None:
            seen.append((dict(value), self.store.get_submission(s.RUN, s.QUESTION)))

        result = s.submit(self.store, s.answer(), resume=resume)
        self.assertEqual(len(seen), 1, "the run is continued exactly once")
        value, entry = seen[0]
        self.assertIsNotNone(entry, "resumed before the ledger held the answer")
        assert entry is not None
        self.assertEqual(value, entry.submission.model_dump(mode="json"))
        self.assertEqual(result.resume_value, value)


class TestKernelAndRouteGraphShareTheCore(unittest.IsolatedAsyncioTestCase):
    """The kernel's decision runs reach the verdicts a route graph reaches."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.store = s.new_store(Path(tmp.name))

    async def _kernel_run(self) -> Started:
        """Start a decision run with two human questions queued (the first is pending)."""
        rig = human_rig()
        rig.executors["decide.root"]._factory = two_phase(
            lambda inv: waiting(inv, human_proposal("Which store should the cache use?"),
                                human_proposal("Which store should the queue use?")),
            completed)
        return await start(rig)

    async def _kernel(self, run: Started, raw: dict) -> tuple[bool, str | None, str | None]:
        """Return (accepted, code, reason) of the real `submit_interaction`."""
        try:
            await run.submit(raw)
        except SubmissionRejected as exc:
            return (False, str(exc.code), exc.details.get("reason"))
        return (True, None, None)

    def _route(self, raw: dict, channel: str = "terminal") -> tuple[bool, str | None, str | None]:
        """Return (accepted, code, reason) of the core for the route graph's waiting point."""
        result = s.submit(self.store, raw, channel=channel,
                          known_ids={s.QUESTION, "question-other-0203"})
        code = None if result.code is None else str(result.code)
        return (result.accepted, code, result.details.get("reason"))

    async def test_kernel_and_route_graph_give_equal_verdicts_for_same_submissions(self) -> None:
        # covers: DK-900f-5
        # angle: criterion
        run = await self._kernel_run()
        queued = (await run.values())["interaction_queue"]
        self.assertEqual(len(queued), 2, "the rig must queue a second question")

        def kernel_answer(choice: str, packet_id: str = run.packet["id"]) -> dict:
            return raw_submission({**run.packet, "id": packet_id}, run.run_id,
                                  kind=ActorKind.HUMAN, response={"choice_id": choice},
                                  actor_id="user")

        other = (await self._kernel(run, kernel_answer("sqlite", queued[1])),
                 self._route(s.answer(interaction_id="question-other-0203")))
        accepted = (await self._kernel(run, kernel_answer("sqlite")), self._route(s.answer()))
        second = (await self._kernel(run, kernel_answer("files")), self._route(s.answer(s.LIVE)))

        self.assertEqual(other[1], (False, "not_pending", "not_waiting_here"))
        self.assertEqual(other[0], other[1])
        self.assertEqual(accepted[1], (True, None, None))
        self.assertEqual(accepted[0], accepted[1])
        self.assertEqual(second[1], (False, "not_pending", "conflicting_duplicate"))
        self.assertEqual(second[0], second[1])

    @unittest.skipUnless(KERNEL_CHANNEL_ENFORCED, "delivery constraint of DK-900f-5")
    async def test_kernel_run_refuses_session_relayed_answer_like_the_route_graph(self) -> None:
        # covers: DK-900f-5
        # angle: criterion
        run = await self._kernel_run()
        raw = raw_submission(run.packet, run.run_id, kind=ActorKind.HUMAN,
                             response={"choice_id": "sqlite"}, actor_id="user",
                             relayed_by="claude-session")
        route = self._route(s.answer(relayed_by="claude-session"), "session")
        self.assertEqual(route, (False, "channel_unverified", route[2]))
        self.assertEqual(await self._kernel(run, raw), route)


class TestReachedThroughTheRealEntryPoint(unittest.IsolatedAsyncioTestCase):
    """`submit_interaction` uses the core; the core loads without the scheduler."""

    async def test_submit_interaction_goes_through_the_core(self) -> None:
        # covers: DK-900f-5
        # angle: reachability
        run = await start(human_rig())
        writers: list[bool] = []
        real = run.rig.run_store.record_submission

        def spy(record: Any) -> bool:
            frame: FrameType | None = sys._getframe(1)
            inside = False
            while frame is not None:
                inside = inside or frame.f_code.co_filename.replace("\\", "/").endswith(CORE_FILE)
                frame = frame.f_back
            writers.append(inside)
            return real(record)

        run.rig.run_store.record_submission = spy
        checked: list[str] = []

        def profile(frame: Any, event: str, arg: Any) -> None:
            if event == "call" and frame.f_code.co_filename.replace("\\", "/").endswith(CORE_FILE):
                checked.append(frame.f_code.co_name)

        stale = raw_submission(run.packet, run.run_id, kind=ActorKind.HUMAN,
                               response={"choice_id": "sqlite"}, revision=999)
        previous = sys.getprofile()
        sys.setprofile(profile)
        try:
            with self.assertRaises(SubmissionRejected):
                await run.submit(stale)
        finally:
            sys.setprofile(previous)
        self.assertTrue(checked, "the refusal was decided outside the core")
        await run.submit(raw_submission(run.packet, run.run_id, kind=ActorKind.HUMAN,
                                        response={"choice_id": "sqlite"}))
        self.assertEqual(writers, [True], "the ledger write did not run in the core")

        code = ("import sys\nimport kernel.interaction.core\n"
                "bad = [m for m in sys.modules if m.startswith(('kernel.scheduler', "
                "'kernel.capabilities', 'kernel.service', 'kernel.interaction.ledger', "
                "'kernel.interaction.submissions'))]\nprint(','.join(sorted(bad)))")
        done = await asyncio.to_thread(
            subprocess.run, [sys.executable, "-c", code], cwd=s.REPO, env=s.child_env(),
            capture_output=True, text=True, timeout=s.TIMEOUT, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertEqual(done.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
