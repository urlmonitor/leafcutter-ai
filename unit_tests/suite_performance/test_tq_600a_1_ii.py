"""
Tests for TQ-600a-1-ii -- a failed shared deploy is cached as a failure.

Source of truth: docs/acceptance-criteria/testing-quality/TQ-600-suite-feedback-latency/
TQ-600a-1-ii.yaml. These tests run the real producer entry point
(``get_or_produce_shared_layout``) with the one place a package deploy is
executed (``_run_build_subprocess``) replaced by a counting stand-in that
fails, so no 60s deploy is spent. They assert on the number of attempts the
stand-in saw, not on anything the run reports about itself.

Scope: the cached-failure behaviour only (every later caller raises the first
attempt's diagnostic and no second deploy is attempted). The reported-count
descriptor of TQ-600a-1-ii reads the figure TQ-600a-6 owns and is not covered
here.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.suite_performance import _shared_layout_producer as producer
from scripts.suite_performance._shared_layout_coordination import (
    SharedReferenceLayoutError,
)

_DIAGNOSTIC = "deploy subprocess exited 7:\nstdout=ok-so-far\nstderr=boom-from-the-deploy"


class TestTQ600a1iiFailedDeployIsCachedAsAFailure(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.run_base = Path(self._tmp.name)
        self.attempts: list[Path] = []

        def failing_build(target_dir: Path) -> None:
            self.attempts.append(target_dir)
            raise SharedReferenceLayoutError(_DIAGNOSTIC)

        for patcher in (
            mock.patch.object(producer, "run_base_dir", return_value=self.run_base),
            mock.patch.object(producer, "_run_build_subprocess", side_effect=failing_build),
            mock.patch.object(producer, "_cached_root", None),
            mock.patch.object(producer, "_cached_error_message", None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_tq600a_1_ii_waiting_consumers_raise_the_cached_failure_without_a_second_deploy(
        self,
    ):
        # covers: TQ-600a-1-ii
        # angle: failure
        # Five consumers ask in turn; the first pays for the one failed attempt,
        # and every one of them raises the deploy's own diagnostic.
        for _ in range(5):
            with self.assertRaises(SharedReferenceLayoutError) as ctx:
                producer.get_or_produce_shared_layout()
            self.assertIn("boom-from-the-deploy", str(ctx.exception))
            self.assertIn("exited 7", str(ctx.exception))
        self.assertEqual(len(self.attempts), 1, "the failed deploy was retried")

    def test_tq600a_1_ii_a_second_process_raises_the_recorded_failure_instead_of_retrying(
        self,
    ):
        # covers: TQ-600a-1-ii
        # angle: failure
        # Another worker has no in-process cache: it must find the failure the
        # first attempt wrote to the run-scoped directory and raise from it.
        with self.assertRaises(SharedReferenceLayoutError):
            producer.get_or_produce_shared_layout()
        self.assertEqual(len(self.attempts), 1)

        with mock.patch.object(producer, "_cached_error_message", None):
            with self.assertRaises(SharedReferenceLayoutError) as ctx:
                producer.get_or_produce_shared_layout()
        self.assertIn("boom-from-the-deploy", str(ctx.exception))
        self.assertEqual(len(self.attempts), 1, "a second worker retried the deploy")

    def test_tq600a_1_ii_no_layout_is_published_when_the_deploy_fails(self):
        # covers: TQ-600a-1-ii
        # angle: failure
        # A failed deploy must never leave a published root a consumer could be
        # handed in place of the failure.
        with self.assertRaises(SharedReferenceLayoutError):
            producer.get_or_produce_shared_layout()
        self.assertFalse((self.run_base / "published").exists())
        self.assertIsNone(producer._cached_root)


if __name__ == "__main__":
    unittest.main()
