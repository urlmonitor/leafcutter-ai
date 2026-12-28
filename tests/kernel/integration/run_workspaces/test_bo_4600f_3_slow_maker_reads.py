"""BO-4600f-3: a maker that is slow or stuck does not hold up `list` and `status`."""

from __future__ import annotations

import time

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs import run_workspaces
from tests.kernel.integration.run_workspaces._maker import (
    LEAVES_A_CHILD,
    end_children,
    write_maker,
)
from tests.kernel.run_list_support import make_install, ok, write_run

RUN = "gr-plan-00000009"


@pytest.mark.parametrize("script", [
    pytest.param("import time; time.sleep(60)", id="silent"),
    pytest.param(LEAVES_A_CHILD, id="child-holds-the-output"),
])
def test_list_and_status_give_up_on_a_slow_maker_and_say_why(
        tmp_path, monkeypatch, capsys, script):
    # covers: BO-4600f-3
    # angle: failure
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    install, log_root = make_install(tmp_path)
    recorded = {"kind": "ac", "slug": "slow", "branch": "ac/slow", "path": str(tmp_path / "ws")}
    write_run(log_root, RUN, RunStatus.RUNNING, workspaces=[recorded])
    (install / "scripts").mkdir(parents=True, exist_ok=True)
    write_maker(install, script)
    assert run_workspaces._READ_SECONDS < 30, "a reader (Atlas) gives up after 30 s"
    monkeypatch.setattr(run_workspaces, "_READ_SECONDS", 2)

    try:
        for command in (["list"], ["status", RUN]):
            began = time.monotonic()
            answer = ok(command, install, capsys)
            took = time.monotonic() - began
            (shown,) = answer["runs"] if command == ["list"] else [answer]
            (workspace,) = shown["workspaces"]
            assert workspace["state"] is None
            assert "no answer within 2 s" in workspace["state_reason"], workspace
            assert took < 40, f"{command[0]} waited {took:.0f} s for the maker"
    finally:
        end_children(install)
