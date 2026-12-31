"""DK-700f-4-vii: the pre-node and post-validator hook time is left out of limits.seconds, while
a provider call that by itself exceeds the limit is still rejected.
The monotonic clock is patched (hooks and provider advance it); nothing sleeps."""

from __future__ import annotations

import time

import pytest

from kernel.standalone_agent import runner
from kernel.standalone_agent.errors import OutputRejectedError
from kernel.standalone_agent.graph import factory

from .._graph_support import (
    ALL_RIGHTS, POST, PRE, RIGHT, build_graph, count_calls, fresh_workspace, install_root,
    read_assignment, run_graph,
)

pytestmark = pytest.mark.shared_layout_reader


class _Clock:
    """A monotonic clock that moves only when the test advances it."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _run_with_durations(
    shared_reference_layout, tmp_path, monkeypatch, name: str, *,
    pre: float = 0.0, post: float = 0.0, provider: float = 0.5,
):
    """Run the graph once; ``pre``, ``post`` and ``provider`` are durations as multiples of
    limits.seconds. Returns (rejection message or None, disposition or None, hook log, counts)."""
    from kernel.standalone_agent.graph.hooks import TrustedHook

    clock = _Clock()
    log: list[str] = []
    with monkeypatch.context() as patch:
        patch.setattr(time, "monotonic", clock)
        patch.setattr(runner, "monotonic", clock)
        if hasattr(factory, "monotonic"):
            patch.setattr(factory, "monotonic", clock)
        workspace = fresh_workspace(tmp_path, name)
        limit = read_assignment(workspace)["limits"]["seconds"]
        counts = count_calls(patch)
        counted_provider = runner.run_provider

        def timed_provider(*args, **kwargs):
            result = counted_provider(*args, **kwargs)
            clock.advance(provider * limit)
            return result

        patch.setattr(runner, "run_provider", timed_provider)

        def timed_hook(hook_id: str, duration: float):
            def func(ctx) -> None:
                log.append(hook_id)
                clock.advance(duration * limit)
            return func

        registry = {
            PRE: TrustedHook(phase="pre-node", func=timed_hook(PRE, pre), right=RIGHT),
            POST: TrustedHook(phase="post-validator", func=timed_hook(POST, post), right=RIGHT),
        }
        graph = build_graph(install_root(shared_reference_layout), registry, hooks=[PRE, POST],
                            caller=ALL_RIGHTS, grant=ALL_RIGHTS)
        try:
            disposition = run_graph(graph, workspace).disposition
        except OutputRejectedError as exc:
            return str(exc), None, log, counts
    return None, disposition, log, counts


def test_dk_700f_4_vii_slow_pre_node_hook_is_not_counted_against_time_limit(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-4-vii
    # angle: criterion
    """A pre-node hook taking twice the limit does not make the run over time."""
    rejection, disposition, log, counts = _run_with_durations(
        shared_reference_layout, tmp_path, monkeypatch, "slow-pre", pre=2.0)

    assert rejection is None, f"the pre-node hook time was counted against the limit: {rejection}"
    assert disposition == "accepted"
    assert log == [PRE, POST]
    assert counts == {"provider": 1, "publish": 1}


def test_dk_700f_4_vii_slow_post_validator_hook_is_not_counted_against_time_limit(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-4-vii
    # angle: criterion
    """A post-validator hook taking twice the limit does not make the run over time."""
    rejection, disposition, log, counts = _run_with_durations(
        shared_reference_layout, tmp_path, monkeypatch, "slow-post", post=2.0)

    assert rejection is None, f"the post-validator hook time was counted against the limit: {rejection}"
    assert disposition == "accepted"
    assert log == [PRE, POST]
    assert counts == {"provider": 1, "publish": 1}


def test_dk_700f_4_vii_provider_call_over_limit_is_still_rejected(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-4-vii
    # angle: discrimination
    """Control row: slow hooks around a provider call within the limit are accepted. Then a
    provider call over the limit by itself is rejected, with fast hooks and with slow hooks (the
    exclusion must cover the hook time only, never the provider call)."""
    rejection, disposition, _, counts = _run_with_durations(
        shared_reference_layout, tmp_path, monkeypatch, "within", pre=2.0, post=2.0, provider=0.5)
    assert rejection is None, f"the hook time was counted against the limit: {rejection}"
    assert disposition == "accepted"
    assert counts == {"provider": 1, "publish": 1}

    for name, hook_duration in (("over-fast-hooks", 0.0), ("over-slow-hooks", 2.0)):
        rejection, disposition, log, counts = _run_with_durations(
            shared_reference_layout, tmp_path, monkeypatch, name,
            pre=hook_duration, post=hook_duration, provider=1.1)
        assert rejection is not None and "Assignment time limit exceeded" in rejection, (
            f"{name}: a provider call over the limit was not rejected ({disposition})")
        assert log == [PRE, POST]
        assert counts == {"provider": 1, "publish": 0}
