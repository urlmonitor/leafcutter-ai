"""DK-900b-1-vi: the wrong-version step gets its own overall limit and the run waits longer."""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Any, cast

import pytest

from kernel.graphs import runtime
from kernel.graphs.build_run import scripts
from kernel.graphs.build_run.state import RunEnv
from kernel.graphs.workspace_steps import scripts as shared_scripts

FOUR_HOURS = 14400
WAIT = 14700
OTHER_SCRIPT_SECONDS = 3900
FLAG = "--limit-seconds"
FINISH = ["finish", "--ids", "DK-900b-1-vi", "--base-ref", "origin/main"]
STDIN = '{"changes": []}'


def _env(folder: Path) -> RunEnv:
    return RunEnv(run_id="gr-build-test", install_root=folder, store=cast(Any, None), run_dir=folder)


@pytest.fixture
def processes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[list[str], dict[str, Any]]]:
    """Record every child process ``scripts.call`` starts itself; none is run."""
    seen: list[tuple[list[str], dict[str, Any]]] = []

    def run(command, **options):
        seen.append((list(command), options))
        return subprocess.CompletedProcess(command, 0, stdout='{"outcome": "ok"}', stderr="")

    monkeypatch.setattr(shared_scripts.subprocess, "run", run)
    return seen


def test_the_wrong_version_step_gets_four_hours_and_the_run_waits_longer(
    tmp_path: Path, processes: list,
) -> None:
    # covers: DK-900b-1-vi
    # angle: criterion
    done = scripts.call(
        _env(tmp_path), "finish", scripts.WV_GATE, FINISH, cwd=tmp_path, stdin=STDIN)

    assert done.answer == {"outcome": "ok"}
    assert len(processes) == 1
    command, options = processes[0]
    start = command.index(str(tmp_path / scripts.WV_GATE)) + 1
    given = command[start:]
    assert options["input"] == STDIN
    assert given[:len(FINISH)] == FINISH
    assert given.count(FLAG) == 1, f"the gate was given no overall limit: {given}"
    assert given[len(FINISH):] == [FLAG, str(FOUR_HOURS)]
    assert options["timeout"] == WAIT
    assert options["timeout"] >= FOUR_HOURS + 60


def test_every_other_script_keeps_its_limit(
    tmp_path: Path, processes: list, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # covers: DK-900b-1-vi
    # angle: discrimination
    code_steps: list[tuple[list[str], float]] = []

    def run_code_step(script, arguments, *, cwd, env=None, timeout):
        code_steps.append((list(arguments), timeout))
        return runtime.CodeStepAnswer(0, {}, "{}", "")

    monkeypatch.setattr(shared_scripts.runtime, "run_code_step", run_code_step)

    scripts.call(_env(tmp_path), "finish", scripts.EMIT, ["emit"], cwd=tmp_path, stdin=STDIN)
    scripts.call(_env(tmp_path), "finish", scripts.WV_RUNNER, ["run"], cwd=tmp_path)

    assert len(processes) == 1
    command, options = processes[0]
    assert command[-2:] == [str(tmp_path / scripts.EMIT), "emit"]
    assert FLAG not in command
    assert options["timeout"] == OTHER_SCRIPT_SECONDS
    assert code_steps == [(["run"], OTHER_SCRIPT_SECONDS)]
