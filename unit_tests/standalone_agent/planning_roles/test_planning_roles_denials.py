"""DK-700a-5-x: every denied action of every new planning role, one rule at a time."""

from __future__ import annotations

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_denials as denials
from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st

pytestmark = pytest.mark.shared_layout_mutator


@pytest.mark.parametrize("role,rule", denials.CASES)
def test_denied_proposal_is_refused_by_name_and_writes_nothing(
    deployed, tmp_path, monkeypatch, capsys, role, rule,
):
    # covers: DK-700a-5-x
    # angle: failure
    workspace = st.build_workspace(tmp_path, role)

    # Positive control: the reply the denied one differs from in one respect is accepted.
    run.fake_claude(monkeypatch, checks.reply_text(workspace, role))
    run.assert_completed(*run.cli_run(deployed, workspace, role, monkeypatch, capsys))

    build, words = denials.DENIALS[role][rule]
    calls = run.fake_claude(
        monkeypatch, checks.reply_text(workspace, role, build(workspace, role)))
    before, folders = run.sources(workspace), run.folders(workspace)
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys, output="results-no")

    run.assert_refused(code, receipt, 4, *words)
    assert calls, "the refusal must come from checking a produced reply"
    assert run.sources(workspace) == before
    assert run.folders(workspace) == folders, "a refused run left a folder behind"
