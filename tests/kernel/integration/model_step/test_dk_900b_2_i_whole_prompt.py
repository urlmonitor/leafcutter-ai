"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_i_whole_prompt
GOAL: The size a model step measures before the call is the size of what would really be sent:
    protocol frame, installed role instructions and the evidence the specialist gathered.
BUSINESS CONTEXT: DK-900b-2 / DK-900b-2-i. A real triage started with 102,540 tokens and a real
    classification with 134,222 against an allowance of 40,000, because only the run's own
    context was measured.
ARCHITECTURE: Real install, real admission and gathering, scripted provider. What a live call
    would send is captured at kernel.standalone_agent.ba.claude_host.run_claude, which is
    replaced, so no model is ever called.
"""

from __future__ import annotations

import math
from pathlib import Path
import shutil

import pytest

from kernel.graphs import model_step
from kernel.standalone_agent import runner
from kernel.standalone_agent.ba import claude, claude_host
from kernel.standalone_agent.families import build_authors
from kernel.standalone_agent.families.planning import authors as planning_authors
from tests.kernel.model_step_support import RUN_ID, make_store
from unit_tests.standalone_agent.build_pair import _build_pair_support as build
from unit_tests.standalone_agent.conftest import FIXTURE, deployed  # noqa: F401  (fixture)
from unit_tests.standalone_agent.planning_roles import _planning_store as planning

ROLES = ("ac-triage", "python-coder", "business-analyst")


class _Sent(Exception):
    """Ends a captured live call before any process starts."""


def _case(tmp_path: Path, role: str) -> tuple[Path, dict]:
    """A consumer workspace and the role's assignment."""
    if role == "python-coder":
        return build.build_workspace(tmp_path, role), build.assignment(role)
    if role == "business-analyst":
        workspace = shutil.copytree(FIXTURE / "consumer", tmp_path / "consumer")
        return workspace, planning.read_json(workspace / "assignment.json")
    workspace = planning.build_workspace(tmp_path, role)
    return workspace, planning.assignment(workspace, role)


def _run(tmp_path, install_root, role, allowance, store=None):
    """Run the role as one model step through the public entry."""
    workspace, fields = _case(tmp_path, role)
    goal = fields.pop("goal")
    step = model_step.ModelStep(step_id="plan", state_keys=("request",), assignment=fields)
    settings = model_step.StepSettings(
        allowance_tokens=allowance, provider="scripted", model_tier="t", overhead_tokens=0)
    result = model_step.run_model_step(
        step, {"request": goal}, settings=settings, run_store=store or make_store(tmp_path),
        run_id=RUN_ID, workspace=workspace, install_root=install_root,
        output_dir=workspace / "results")
    return workspace, fields, result


def _live_prompt(monkeypatch, workspace, fields, goal, install_root) -> str:
    """Everything a live call of this assignment would hand to the CLI."""
    sent: list[str] = []

    def capture(instructions, evidence, **_budgets):
        sent.append(instructions + evidence)
        raise _Sent

    monkeypatch.setattr(claude_host, "run_claude", capture)
    admitted = runner.admit_assignment(
        {**fields, "goal": goal}, workspace=workspace, install_root=install_root,
        output_dir=workspace / "results")
    inputs = runner._FAMILIES[admitted.profile.family].provider_inputs(admitted)
    with pytest.raises(_Sent):
        if admitted.profile.family == "ba":
            claude.author(inputs[4], inputs[1], inputs[2])
        else:
            authors = build_authors if admitted.profile.family == "build" else planning_authors
            authors.live(admitted.profile, *inputs)
    return sent[0]


@pytest.mark.parametrize("role", ROLES)
def test_measured_size_is_the_size_of_the_whole_prompt(tmp_path, deployed, monkeypatch, role):  # noqa: F811
    # covers: DK-900b-2-i
    # angle: criterion
    workspace, fields, result = _run(tmp_path, deployed, role, 10_000_000)

    whole = _live_prompt(monkeypatch, workspace, fields, result.context.strip(), deployed)

    assert result.precall_tokens == math.ceil(len(whole.encode("utf-8")) / 4)
    assert result.precall_provenance == "estimated"


@pytest.mark.parametrize("role", ROLES)
def test_prompt_over_the_allowance_stops_before_any_author_runs(tmp_path, deployed, monkeypatch, role):  # noqa: F811
    # covers: DK-900b-2-i
    # angle: discrimination
    def never(*_args, **_kwargs):
        pytest.fail("a provider author ran")

    monkeypatch.setattr(planning_authors, "scripted", never)
    monkeypatch.setattr(build_authors, "scripted", never)
    monkeypatch.setattr("kernel.standalone_agent.providers.build_proposals", never)
    store = make_store(tmp_path)

    # The run's own context is a few dozen tokens: only the whole prompt is over 200.
    with pytest.raises(model_step.ModelStepStopped) as stopped:
        _run(tmp_path, deployed, role, 200, store=store)

    failure = store.get_run(RUN_ID).failure
    assert failure is not None
    assert (failure.code, failure.restartable, failure.allowance_tokens) == (
        "context_allowance_exceeded", True, 200)
    assert failure.measured_tokens == stopped.value.measured_tokens > 500
    assert str(failure.measured_tokens) in failure.remedy.replace(",", "")
    assert not [p for p in tmp_path.rglob("results/*") if p.is_file()]


def test_standalone_run_without_an_allowance_records_no_measurement(tmp_path, deployed):  # noqa: F811
    # covers: DK-900b-2
    # angle: criterion
    workspace, fields = _case(tmp_path, "ac-triage")

    _, result = runner.run_assignment(
        fields, workspace=workspace, install_root=deployed, output_dir=workspace / "results")

    assert result.status.value == "completed"
    assert "precall_tokens" not in result.diagnostics
