"""
MODULE: tests.kernel.persistence.test_step_run_attempts
GOAL: The shared runtime records and repeats a route's steps by node id and wanted attempt.
BUSINESS CONTEXT: DK-900b-1. A restarted node must neither call the model again nor record
    twice; a node the route repeats on purpose must do both.
ARCHITECTURE: unittest over MemoryRunStore; only the model call itself is replaced.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kernel.contracts.base import new_id
from kernel.graphs import runtime
from kernel.graphs.model_step import ModelStep, StepSettings
from kernel.persistence import MemoryRunStore, RunRecord

RUN = "run-0123456789abcdef"


def _store() -> MemoryRunStore:
    store = MemoryRunStore()
    store.create_run(RunRecord(run_id=RUN, root_task_id=new_id("task")))
    return store


class StepRunAttempts(unittest.TestCase):
    """Node id plus wanted attempt decides whether a step was done."""

    def test_a_new_attempt_calls_the_model_and_a_restart_does_not(self) -> None:
        store = _store()
        ran = SimpleNamespace(
            invocation=SimpleNamespace(id="inv-1"), context_tokens=5, precall_tokens=5,
            further_output={},
            state_keys_read=("request",),
            result=SimpleNamespace(usage=[], output_payload={"files": []}))
        with mock.patch.object(runtime, "run_model_step", return_value=ran) as called:
            for attempt in (1, 1, 2):
                runtime.run_model_step_once(
                    ModelStep("write", ("request",), {}), {},
                    settings=mock.Mock(spec=StepSettings), run_store=store, run_id=RUN,
                    workspace=Path("."), install_root=Path("."), output_dir=Path("."),
                    attempt=attempt)
        self.assertEqual(called.call_count, 2)
        self.assertEqual([step.attempt for step in store.read_step_runs(RUN)], [1, 2])

    def test_a_repeated_node_is_recorded_once_per_attempt(self) -> None:
        store = _store()
        for attempt in (1, 1, 2):
            runtime.record_step(store, RUN, "red_gate", "code", outcome="failed", attempt=attempt)
        self.assertEqual([step.attempt for step in store.read_step_runs(RUN)], [1, 2])

    def test_a_code_step_keeps_its_answer_and_leaves_an_unset_one_out(self) -> None:
        store = _store()
        answer = {"gate_passed": False, "red": [["a.py", "test_a"]]}
        kept = runtime.record_step(store, RUN, "red_gate", "code", output=answer)
        bare = runtime.record_step(store, RUN, "push", "code")
        self.assertEqual(kept.output, answer)
        self.assertNotIn("output", bare.model_dump(mode="json"))


if __name__ == "__main__":
    unittest.main()
