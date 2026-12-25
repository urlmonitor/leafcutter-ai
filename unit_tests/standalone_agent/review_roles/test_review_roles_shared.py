"""DK-700a-5: the protections the other roles share hold for both review roles, and each
answers in the versioned contract the build run reads.
"""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.review_roles import _review_support as rv

pytestmark = pytest.mark.shared_layout_mutator

SCHEMA_ID = {rv.REVIEWER: "review-verdict@1", rv.BREAKER: "wrong-version-reply@1"}


def _ready(deployed, tmp_path, role, monkeypatch, capsys):
    ws = rv.make_workspace(tmp_path)
    rv.ready(deployed, ws, role, monkeypatch, capsys)
    return ws


@pytest.mark.parametrize("role", rv.ROLES)
def test_direct_call_returns_the_contract_the_build_run_expects(deployed, tmp_path, role):
    # covers: DK-700a-5
    # angle: seam
    from kernel.standalone_agent.runner import run_assignment

    ws = rv.make_workspace(tmp_path)

    invocation, result = run_assignment(
        rv.assignment(role), workspace=ws, install_root=deployed,
        output_dir=ws / "results", provider="scripted")

    assert result.invocation_id == invocation.id and result.status.value == "completed"
    assert result.output_schema_id == SCHEMA_ID[role]
    assert result.output_payload == rv.decision(ws)
    assert result.diagnostics["provider"] == "scripted" and result.usage


@pytest.mark.parametrize("role", rv.ROLES)
def test_read_is_the_one_required_right_and_its_loss_blocks(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5
    # angle: discrimination
    ws = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    with run.catalog_fields(deployed, role, tools="Read", mutates=[]):
        code, receipt, _ = rv.answer(deployed, ws, rv.assignment(role), rv.good(role),
                                     monkeypatch, capsys, out="results-read-only")
    run.assert_completed(code, receipt)
    with run.catalog_fields(deployed, role, tools="Bash, Edit, Agent, Skill"):
        code, receipt, calls = rv.answer(deployed, ws, rv.assignment(role), rv.good(role),
                                         monkeypatch, capsys, out="results-no")
    run.assert_refused(code, receipt, 2, "read")
    assert calls == [] and run.published(ws / "results-no") == []


@pytest.mark.parametrize("role", rv.ROLES)
def test_rights_revoked_during_the_call_stop_publication(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5
    # angle: failure
    ws = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    with run.catalog_fields(deployed, role):
        catalog = deployed / "role_catalog.json"

        def revoke() -> None:
            data = json.loads(catalog.read_text(encoding="utf-8"))
            data["roles"][role]["tools"] = "Skill"
            catalog.write_text(json.dumps(data), encoding="utf-8", newline="\n")

        code, receipt, calls = rv.answer(deployed, ws, rv.assignment(role), rv.good(role),
                                         monkeypatch, capsys, during=revoke, out="results-no")
    run.assert_refused(code, receipt, 4, "revoked")
    assert calls and run.published(ws / "results-no") == []


@pytest.mark.parametrize("role", rv.ROLES)
def test_no_file_proposal_no_protected_destination_no_codex(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5
    # angle: failure
    ws = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    before, folders = run.sources(ws), None
    calls = run.fake_claude(monkeypatch, run.reply(rv.good(role), {rv.TARGET: "X = 1\n"}))
    code, receipt = rv.cli_run(deployed, ws, rv.assignment(role), monkeypatch, capsys,
                               output="results-no")
    run.assert_refused(code, receipt, 4, rv.TARGET)
    assert calls and not (ws / "results-no").exists()

    calls = run.fake_claude(monkeypatch, "not json")
    code, receipt = rv.cli_run(deployed, ws, rv.assignment(role), monkeypatch, capsys,
                               output="results-no")
    run.assert_refused(code, receipt, 4)
    calls = run.fake_claude(monkeypatch, run.reply(rv.good(role)))
    code, receipt = rv.cli_run(deployed, ws, rv.assignment(role), monkeypatch, capsys,
                               provider="codex", output="results-no")
    run.assert_refused(code, receipt, 3, "codex")
    folders = run.folders(ws)
    for target in ("docs/acceptance-criteria/plant-shop", ".git", "../outside"):
        code, receipt = rv.cli_run(deployed, ws, rv.assignment(role), monkeypatch, capsys,
                                   output=target)
        run.assert_refused(code, receipt, 4, "output")
    assert calls == [] and run.sources(ws) == before and run.folders(ws) == folders
