"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_detached_specialist
GOAL: A model step run from a checkpointed route graph calls the specialist afresh each time.
BUSINESS CONTEXT: DK-900b-2: each model step starts fresh. The specialist's one-node graph joined
    the caller's checkpoint, so a step run again after a failure replayed the old answer.
ARCHITECTURE: A real outer LangGraph graph with a sqlite checkpointer; the provider double sits
    inside the real one-node graph.
"""

from __future__ import annotations

from typing import TypedDict

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from tests.kernel.model_step_support import ProviderSpy, recorded_count, run_step


class _Route(TypedDict):
    precall: int


class _AfterTheStep(RuntimeError):
    """The route node fails after its model step answered."""


def test_step_run_again_from_a_checkpointed_graph_reaches_the_provider_again(
        tmp_path, monkeypatch):
    # covers: DK-900b-2
    # angle: discrimination
    spy = ProviderSpy().install(monkeypatch)
    answers = []

    def model_node(_state: _Route) -> dict[str, int]:
        folder = tmp_path / f"pass-{len(answers)}"
        folder.mkdir()
        answers.append(run_step(folder))
        if len(answers) == 1:
            raise _AfterTheStep
        return {"precall": answers[-1].precall_tokens}

    builder = StateGraph(_Route)
    builder.add_node("implement", model_node)
    builder.add_edge(START, "implement")
    builder.add_edge("implement", END)
    config = {"configurable": {"thread_id": "gr-build-0301"}}

    with SqliteSaver.from_conn_string(str(tmp_path / "checkpoints.sqlite")) as saver:
        route = builder.compile(checkpointer=saver)
        # A recorded count lives in a context variable of ours; detaching must keep it.
        with recorded_count(37_800):
            with pytest.raises(_AfterTheStep):
                route.invoke({"precall": 0}, config)
            final = route.invoke(None, config)

    assert len(spy.calls) == 2
    assert answers[0].invocation.id != answers[1].invocation.id
    assert final["precall"] == 37_800
