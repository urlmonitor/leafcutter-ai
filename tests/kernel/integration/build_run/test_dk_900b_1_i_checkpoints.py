"""DK-900b-1-i: what a waiting run's checkpoint holds of its pull request, before and after."""

from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def test_a_run_checkpointed_without_the_pull_request_still_completes(project, monkeypatch):
    # covers: DK-900b-1-i
    # angle: regression
    sup.scenario(project, monkeypatch)
    api = sup.graph()
    from kernel.graphs.build_run import delivery_steps

    with monkeypatch.context() as before:  # as a run of the earlier code was checkpointed
        before.setattr(delivery_steps, "_pull_request_of", lambda answer: {})
        assert sup.start(project).status == "waiting_host"
    state = api.read_build_state(sup.RUN_ID, install_root=project.install)
    assert not {"pr_url", "pr_number"} & set(state)

    assert sup.notify(project, 4).status == "waiting_host"
    assert sup.notify(project, 6, merged=True).status == "completed"


def test_a_replayed_push_restores_the_number_address_and_head(project, monkeypatch):
    # covers: DK-900b-1-i
    # angle: boundary
    sup.scenario(project, monkeypatch)
    api = sup.graph()
    assert sup.start(project).status == "waiting_host"
    from kernel.graphs.build_run import delivery_steps, drive

    env = drive.run_env(project.install, sup.RUN_ID)
    state = api.read_build_state(sup.RUN_ID, install_root=project.install)
    held = {name: state[name] for name in ("pr_number", "pr_url", "pr_head")}
    assert held["pr_head"] == project.head()

    assert delivery_steps.push(env, state) == held
