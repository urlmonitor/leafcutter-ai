"""A second flow that is not the build run: it holds only the test block.

It drives the block in a real workspace with the real gates, ledger, step records and a
checkpoint file, and builds its graph again for every drive, as a continued run does. Only the
model authors are stand-ins. It imports nothing from kernel.graphs.build_run.
"""

# criterion: DK-1300a-1
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
import pytest

from kernel.graphs import run_control, runtime
from kernel.graphs.test_block import graph as test_block
from kernel.graphs.test_block.state import BlockInput
from kernel.graphs.workspace_steps.env import RunEnv
from kernel.graphs.workspace_steps.tree import Ledger
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

GREEN = _answers.test_file("green")
RED = _answers.test_file("red")
CODE = f"# {_answers.AC_ID}\n{_answers.AFTER}"
QUESTION = "gate_red_gate"
#: Values the flow has for itself, under names the steps of the block or the build run use.
OWN = {"decision": "POISON", "interaction_id": "POISON", "red_passed": True,
       "red_gate_answer": {"reason": "POISON"}, "gate_stage": "POISON",
       "review_findings": {"tests": ["POISON"]}, "findings": ["POISON"]}


class FlowState(BlockInput, total=False):
    """The block's input and output, and values that are none of its business."""

    cancelled: bool
    decision: str
    interaction_id: str
    red_passed: bool
    red_gate_answer: dict[str, Any]
    gate_stage: str
    review_findings: dict[str, Any]
    findings: list[str]
    given_back: int


def reds(mark: str, text: str = RED) -> str:
    """Tests that can be told from the others."""
    return f"{text}\n\n# {mark}\n"


def first_input(project: sup.Project, **more: Any) -> dict[str, Any]:
    """The written input of a first entry: the record as a build run keeps it."""
    kept = {name: value for name, value in _answers.RECORD.items() if name in (
        "id", "title", "component", "criteria", "test_spec", "declared_files", "depends_on",
        "assigned_agent")}
    return {"ac_id": _answers.AC_ID, "workspace": str(project.workspace), "requirement": kept,
            "declared": [_answers.SOURCE_PATH], "settings_file": str(project.settings), **more}


@dataclass
class SmallFlow:
    """One run of the second flow. Each of ``returns`` gives the accepted tests back once."""

    project: sup.Project
    returns: list[dict[str, Any]] = field(default_factory=list)
    values: dict[str, Any] = field(default_factory=dict)
    waiting: tuple[str, ...] = ()
    question: str | None = None

    def env(self) -> RunEnv:
        store = run_control.open_store(self.project.install)
        return RunEnv(sup.RUN_ID, self.project.install, store, store.run_dir(sup.RUN_ID))

    def start(self, **more: Any) -> SmallFlow:
        env = self.env()
        runtime.open_run(env.store, env.run_id, run_kind="small", name="a small flow")
        Ledger(env.run_dir, self.project.workspace).begin(_answers.BRANCH)
        return self._drive(first_input(self.project, **more))

    def answer(self, action: str, asked: str | None = None) -> SmallFlow:
        """Answer the question the run waits at, or the named one."""
        return self._drive(Command(
            resume={"action": action, "interaction_id": asked or self.question}))

    def go_on(self) -> SmallFlow:
        """Continue after a stop, as after a process that ended."""
        return self._drive(None)

    def _give_back(self, state: FlowState) -> dict[str, Any]:
        """What stands for the coder and the check after the block."""
        number = state.get("given_back", 0)
        back = dict(self.returns[number])
        env = self.env()
        for path, text in back.pop("write", {}).items():
            Ledger(env.run_dir, self.project.workspace).write("work", path, text.encode("utf-8"))
        return {"given_back": number + 1, "tests_back": True, **back}

    def _graph(self, env: RunEnv) -> StateGraph:
        def _next(state: FlowState) -> str:
            done = state["cancelled"] or state.get("given_back", 0) >= len(self.returns)
            return END if done else "give_back"

        graph = StateGraph(FlowState)
        graph.add_node("tests", test_block.build(env).compile())
        graph.add_node("give_back", self._give_back)
        graph.add_edge(START, "tests")
        graph.add_conditional_edges("tests", _next, ["give_back", END])
        graph.add_edge("give_back", "tests")
        return graph

    def _drive(self, value: Any) -> SmallFlow:
        async def run() -> None:
            env = self.env()
            async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
                graph = self._graph(env).compile(checkpointer=saver)
                try:
                    await graph.ainvoke(value, config)
                finally:
                    found = await graph.aget_state(config, subgraphs=True)
                    self.values, self.waiting = dict(found.values), ()
                    for task in found.tasks:
                        inner: Any = task.state
                        self.waiting = tuple(inner.next) if inner else (task.name,)
                        self.question = inner.values.get("interaction_id") if inner else None

        asyncio.run(run())
        return self

    # What the run left behind.

    def told(self) -> list[str]:
        """What the test writer was told, call by call."""
        return [call["goal"] for call in self.project.calls if call["role"] == "test-writer"]

    def records(self, node: str) -> list[Any]:
        return [step for step in self.project.steps() if step.node_id == node]

    def outcomes(self, node: str) -> list[str]:
        return [step.outcome for step in self.records(node)]

    def questions(self) -> list[Any]:
        folder = self.env().run_dir
        return sorted(path.name for path in folder.rglob("int-*.json"))

    def tests_on_disk(self) -> str | None:
        path = self.project.workspace / _answers.TEST_PATH
        return path.read_text(encoding="utf-8") if path.is_file() else None


def author(patch: pytest.MonkeyPatch, drafts: list[str]) -> None:
    """The n-th draft of the test writer; the last one stays."""
    from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import (
        _drafts,
    )

    _drafts(patch, drafts)


def flow(project: sup.Project, patch: pytest.MonkeyPatch, drafts: list[str],
         returns: list[dict[str, Any]] | None = None) -> SmallFlow:
    """A small flow whose test writer gives these drafts; it is not started."""
    sup.scenario(project, patch)
    author(patch, drafts)
    return SmallFlow(project, returns or [])


def plain(value: Any) -> str:
    """A value as text."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
