"""DK-900b-1-iii: the new way back in the route, and a run that was started before it."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader

_NEW_KEYS = ("checked_attempt", "tests_back", "tests_redrafted", "kept_files", "test_returns",
             "tests_unchecked")


def test_only_the_green_gate_leads_back_to_the_test_writer():
    # covers: DK-900b-1-iii
    # angle: boundary
    from kernel.graphs.routes import ROUTES

    load = ROUTES["build-feature"].load_graph
    assert load is not None
    leading = {source for source, branches in load().branches.items()
               for branch in branches.values()
               if "write_failing_tests" in (branch.ends or {}).values()}

    assert "green_gate" in leading and "wrong_version_check" not in leading


def test_a_run_started_on_the_earlier_route_can_still_be_cancelled(
        install, tmp_path, monkeypatch):
    # covers: DK-900b-1-iii
    # angle: regression
    """`resume` refuses its route; the answer at its question still takes everything back."""
    from kernel.graphs.build_run import gate_steps, graph
    from kernel.graphs.resuming import command
    from kernel.graphs.routes import ROUTES
    from kernel.graphs.run_control import Refusal

    def green_gate(env, state):  # as the earlier code left the state
        update = gate_steps.green_gate(env, {**state, "test_returns": 3})
        return {name: value for name, value in update.items() if name not in _NEW_KEYS}

    with monkeypatch.context() as before:
        before.setattr(graph, "_LINE", tuple(
            green_gate if step is gate_steps.green_gate else step for step in graph._LINE))
        run = ans.waiting_at(install, tmp_path, monkeypatch, ans.GREEN)
    store, record = run.project.store(), run.record()
    old = record.model_copy(update={"route_fingerprint": f"sha256:{'0' * 64}"})
    assert store.compare_and_update(old, record.state_revision)
    with pytest.raises(Refusal) as refused:
        command._require_same_route(ROUTES, store, run.record())
    assert refused.value.code == "route_changed"
    ledger = run.run_dir() / "ledger.json"
    assert _answers.RECORD_PATH in json.loads(ledger.read_text(encoding="utf-8"))["owned"]

    run.accepted({"choice_id": "cancel"})

    assert run.settled() == "cancelled", run.record().failure
    run.assert_cancelled_and_taken_back()
    assert json.loads(ledger.read_text(encoding="utf-8"))["owned"] == {}
    assert run.worker_calls() == []
