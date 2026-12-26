"""
MODULE: tests.kernel.integration.run_wait.test_dk_900e_5_result
GOAL: Red-first tests of DK-900e-5: a run's result through the run command, on what a run
    records today.
BUSINESS CONTEXT: Every caller must get the same result at no model cost.
ARCHITECTURE: Recorded runs written with the real store. The per-step usage breakdown, the run
    total and the baseline comparison are DK-900c-2 / -3, which are not built, so no figure is
    asserted here.
"""

from __future__ import annotations

import json

from kernel.contracts.base import new_id
from kernel.contracts.capability import Usage
from kernel.contracts.enums import RunStatus
from kernel.graphs import runtime
from kernel.persistence.base import StepRun
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_wait._support import DONE, Project, failure
from tests.kernel.run_list_support import snapshot

# (node, outcome, usage as new input, output, cache write, cache read) of gr-build-0301
STEPS = (
    ("assemble_context", "passed", None),
    ("write_failing_tests", "completed", (6200, 3900, 14800, 0)),
    ("red_gate", "passed", None),
    ("implement", "completed", (7100, 7400, 18300, 12400)),
    ("green_gate", "passed", None),
    ("review", "completed", (5800, 2600, 16900, 8300)),
    ("changelog_entry", "passed", None),
    ("stage_knowledge", "passed", None),
    ("prepare_wrong_versions", "completed", (4300, 3100, 13600, 6200)),
    ("wrong_version_check", "passed", None),
    ("mark_done", "passed", None),
    ("commit", "passed", None),
    ("catch_up_with_main", "passed", None),
    ("push", "passed", None),
    ("watch_merge", "waiting", None),
    ("watch_merge", "passed", None),
)
REASON = "all_new_tests_green_at_baseline"


def write_build(store: FileRunStore) -> None:
    """Record the sixteen steps and four live usage records of gr-build-0301."""
    for node, outcome, counts in STEPS:
        usage = []
        if counts:
            new, out, write, read = counts
            usage = [Usage(provider="native", model_id="claude-opus-5-5",
                           input_tokens=new + write + read, output_tokens=out,
                           cache_write_tokens=write, cache_read_tokens=read)]
        store.append_step_run(DONE, StepRun(
            id=new_id("inv"), node_id=node, node_kind="model" if counts else "code",
            model_called=bool(counts), context_tokens=0, state_keys_read=[], outcome=outcome,
            usage=usage))


def test_result_figures_are_identical_for_all_three_callers(plant: Project):
    # covers: DK-900e-5
    # angle: criterion
    plant.run(DONE, RunStatus.COMPLETED)
    write_build(plant.store)
    outputs = []
    for name, env in (("session", {"CLAUDECODE": "1"}), ("atlas", {}), ("terminal", {})):
        (plant.base / name).mkdir()
        call = plant.start("result", DONE, env=env, cwd=plant.base / name)
        answer = call.answer()
        assert answer["outcome"] == "completed" and len(answer["steps"]) == len(STEPS)
        outputs.append(call.output())
    assert outputs[0] == outputs[1] == outputs[2]


def test_reading_a_result_calls_no_model_and_leaves_the_usage_total_unchanged(plant: Project):
    # covers: DK-900e-5
    # angle: criterion
    plant.run(DONE, RunStatus.COMPLETED)
    write_build(plant.store)
    (plant.store.run_dir(DONE) / "checkpoints.sqlite").write_bytes(b"not a database")
    total = runtime.run_usage(plant.store, DONE)
    before = snapshot(plant.log_root)
    for _ in range(2):
        call = plant.start("result", DONE)
        assert call.answer()["run_id"] == DONE
        seen = call.report()
        assert [c for c in seen["spawned"] if "sink_resolution.py" not in c] == []
        assert seen["network"] == [] and seen["checkpoints"] == []
        assert seen["langgraph_loaded"] is False
    assert runtime.run_usage(plant.store, DONE) == total
    assert snapshot(plant.log_root) == before  # no usage record, step run or event appended


def test_failure_gate_result_names_the_red_gate_step_and_its_recorded_reason(plant: Project):
    # covers: DK-900e-5
    # angle: criterion
    run_id = "gr-build-0311"
    stop = failure(False, node="red_gate", kind="output_rejected", code=REASON, attempt=2,
                   step_answer=json.dumps({"gate_passed": False, "reason": REASON}))
    plant.run(run_id, RunStatus.WAITING_HUMAN, failure=stop.model_dump(mode="json"))
    for attempt in (1, 2):
        for node, outcome in (("write_failing_tests", "completed"), ("red_gate", "failed")):
            runtime.record_step(plant.store, run_id, node, "code", outcome=outcome,
                                attempt=attempt)
    plant.pause(run_id)
    answer = plant.start("result", run_id).answer()
    assert (answer["run_id"], answer["outcome"]) == (run_id, "waiting_human")
    assert (answer["failure"]["node"], answer["failure"]["code"]) == ("red_gate", REASON)
    assert [(s["node_id"], s["outcome"]) for s in answer["steps"]] == [
        ("write_failing_tests", "completed"), ("red_gate", "failed")] * 2


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first tests of the result. (#DK-900e-5)
# ====================================================================
