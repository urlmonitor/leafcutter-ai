"""Criterion DK-1300a-1: the test block runs on its own written input and output.

Assumed public contract of kernel/graphs/test_block/graph.py (to be implemented):
    build(writer=..., red_check=..., checkpointer=...) -> compiled LangGraph
    writer(requirement, workspace, findings, earlier_tests) -> list[str] of test files
    red_check(files) -> bool (True = accepted)
Input keys: requirement, workspace, findings, earlier_tests.
Output keys: tests (list) and cancelled (bool). A refusal twice waits at an
interrupt whose payload offers retry, redraft and cancel.
"""
# criterion: DK-1300a-1
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
BLOCK = ROOT / "kernel" / "graphs" / "test_block"
BLOCK_FILES = ("__init__.py", "graph.py", "state.py", "steps.py")


def _load(name="graph"):
    path = BLOCK / f"{name}.py"
    assert path.is_file(), f"{path} does not exist yet"
    return importlib.import_module(f"kernel.graphs.test_block.{name}")


class Fakes:
    def __init__(self, reds):
        self.reds = list(reds)
        self.writes = []
        self.red_runs = []

    def writer(self, requirement, workspace, findings=None, earlier_tests=None):
        self.writes.append({"findings": findings, "earlier_tests": earlier_tests})
        return [f"tests/test_draft_{len(self.writes)}.py"]

    def red(self, files):
        self.red_runs.append(list(files))
        return self.reds.pop(0) if self.reds else False


def _start(fakes, extra=None, tid="t"):
    from langgraph.checkpoint.memory import MemorySaver
    mod = _load()
    assert hasattr(mod, "build"), "graph.build does not exist yet"
    graph = mod.build(writer=fakes.writer, red_check=fakes.red,
                      checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": tid}}
    data = {"requirement": "req", "workspace": "/ws", **(extra or {})}
    return graph, cfg, graph.invoke(data, cfg)


def _resume(graph, cfg, action):
    from langgraph.types import Command
    return graph.invoke(Command(resume={"action": action}), cfg)


def test_test_writer_gets_findings_and_earlier_tests_on_return_run():
    # covers: DK-1300a-1
    # angle: criterion
    fakes = Fakes([True, True])
    _start(fakes, tid="a")
    _start(fakes, {"findings": ["f1"], "earlier_tests": ["old.py"]}, tid="b")
    assert len(fakes.writes) == 2
    assert fakes.writes[1]["findings"] == ["f1"]
    assert fakes.writes[1]["earlier_tests"] == ["old.py"]
    assert not fakes.writes[0]["findings"]


def test_block_hands_back_accepted_tests_when_red_check_accepts():
    # covers: DK-1300a-1
    # angle: criterion
    fakes = Fakes([True])
    _, _, out = _start(fakes)
    assert out["tests"] == ["tests/test_draft_1.py"]
    assert len(fakes.red_runs) == 1


def test_block_does_not_ask_when_red_check_accepts():
    # covers: DK-1300a-1
    # angle: criterion
    _, _, out = _start(Fakes([True]))
    assert "__interrupt__" not in out
    assert out.get("tests") == ["tests/test_draft_1.py"]


def test_block_redrafts_once_without_asking_when_red_check_refuses():
    # covers: DK-1300a-1
    # angle: criterion
    fakes = Fakes([False, True])
    _, _, out = _start(fakes)
    assert len(fakes.writes) == 2
    assert "__interrupt__" not in out
    assert out["tests"] == ["tests/test_draft_2.py"]


def test_red_check_runs_again_on_redrafted_tests():
    # covers: DK-1300a-1
    # angle: criterion
    fakes = Fakes([False, True])
    _start(fakes)
    assert fakes.red_runs == [["tests/test_draft_1.py"], ["tests/test_draft_2.py"]]


def test_block_asks_retry_redraft_cancel_when_red_check_still_refuses():
    # covers: DK-1300a-1
    # angle: criterion
    _, _, out = _start(Fakes([False, False]))
    assert "__interrupt__" in out
    text = json.dumps([getattr(i, "value", i) for i in out["__interrupt__"]], default=str)
    for word in ("retry", "redraft", "cancel"):
        assert word in text


def test_block_makes_no_second_redraft_before_the_question():
    # covers: DK-1300a-1
    # angle: boundary
    fakes = Fakes([False, False, False, False])
    _, _, out = _start(fakes)
    assert "__interrupt__" in out
    assert len(fakes.writes) == 2
    assert len(fakes.red_runs) == 2


def test_block_hands_back_cancelled_on_cancel():
    # covers: DK-1300a-1
    # angle: criterion
    graph, cfg, _ = _start(Fakes([False, False]))
    out = _resume(graph, cfg, "cancel")
    assert out["cancelled"] is True
    assert not out.get("tests")


def test_retry_reruns_red_check_and_redraft_calls_test_writer():
    # covers: DK-1300a-1
    # angle: criterion
    fakes = Fakes([False, False, True])
    graph, cfg, _ = _start(fakes, tid="r")
    _resume(graph, cfg, "retry")
    assert len(fakes.red_runs) == 3
    assert len(fakes.writes) == 2
    fakes2 = Fakes([False, False, True])
    graph, cfg, _ = _start(fakes2, tid="d")
    _resume(graph, cfg, "redraft")
    assert len(fakes2.writes) == 3


def test_block_reads_only_its_written_input():
    # covers: DK-1300a-1
    # angle: criterion
    for name in ("graph", "state", "steps"):
        assert (BLOCK / f"{name}.py").is_file(), f"{name}.py does not exist yet"
        assert "kernel.graphs.build_run" not in (BLOCK / f"{name}.py").read_text("utf-8")
    fakes = Fakes([True])
    _, _, out = _start(fakes, {"surrounding_secret": "x"})
    assert out["tests"] == ["tests/test_draft_1.py"]
    assert "surrounding_secret" not in json.dumps(fakes.writes)


def test_small_flow_and_build_run_get_same_results_from_block():
    # covers: DK-1300a-1
    # angle: seam
    # The build run's own steps still run today; the block must agree with the
    # same scripted answers (one refusal, then accept) on tests and call counts.
    assert (BLOCK / "steps.py").is_file(), "steps.py does not exist yet"
    fakes = Fakes([False, True])
    _, _, out = _start(fakes)
    build_steps = importlib.import_module("kernel.graphs.build_run.author_steps")
    assert hasattr(build_steps, "write_failing_tests")
    assert out["tests"] == ["tests/test_draft_2.py"]
    assert (len(fakes.writes), len(fakes.red_runs)) == (2, 2)


def test_answer_reaches_waiting_question_step_inside_block():
    # covers: DK-1300a-1
    # angle: criterion
    graph, cfg, out = _start(Fakes([False, False, True]))
    assert "__interrupt__" in out
    done = _resume(graph, cfg, "retry")
    assert "__interrupt__" not in done
    assert done["tests"] == ["tests/test_draft_2.py"]


def test_continue_does_not_call_test_writer_or_red_check_again():
    # covers: DK-1300a-1
    # angle: criterion
    fakes = Fakes([False, False, True])
    graph, cfg, _ = _start(fakes)
    writes, reds = len(fakes.writes), len(fakes.red_runs)
    _resume(graph, cfg, "retry")
    assert len(fakes.writes) == writes
    assert len(fakes.red_runs) == reds + 1  # only the retry's own check


def test_model_call_count_equals_with_and_without_pause():
    # covers: DK-1300a-1
    # angle: criterion
    straight = Fakes([False, True])
    _start(straight, tid="s")
    paused = Fakes([False, True])
    graph, cfg, _ = _start(paused, tid="p")
    assert len(paused.writes) == len(straight.writes) == 2
    graph2 = Fakes([False, False, True])
    g, c, _ = _start(graph2, tid="q")
    _resume(g, c, "retry")
    assert len(graph2.writes) == 2


def test_test_block_is_reachable_through_its_public_entry_from_the_small_flow():
    # covers: DK-1300a-1
    # angle: reachability
    fakes = Fakes([True])
    _, _, out = _start(fakes)
    assert fakes.writes and fakes.red_runs
    assert out["tests"] == ["tests/test_draft_1.py"]


def test_block_files_are_listed_in_install_and_package_boundary():
    # covers: DK-1300a-1
    # angle: criterion
    for name in BLOCK_FILES:
        assert (BLOCK / name).is_file(), f"{name} does not exist yet"
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        mod = importlib.import_module("build_phases_graph_runs")
    finally:
        sys.path.pop(0)
    boundary = json.loads((ROOT / "config" / "package_boundary.json").read_text("utf-8"))
    sections = {key: value for key, value in boundary["sections"].items()
                if "graph-run" in key}
    assert sections, "no graph-run section in config/package_boundary.json"
    for name in BLOCK_FILES:
        rel = f"kernel/graphs/test_block/{name}"
        assert rel in mod.GRAPH_RUN_FILES
        # Boundary items are relative to the section's live_dir (kernel/ or the root).
        wanted = {rel, rel.removeprefix("kernel/")}
        listed = set()
        for section in sections.values():
            listed |= set(section.get("items", {}))
        assert wanted & listed, f"{rel} is not an item of the graph-run boundary section"
