"""Regression tests for the two DK-700f-5 pre-PR review defects."""

from __future__ import annotations

import pytest

from unit_tests.standalone_agent._graph_support import install_root
from unit_tests.standalone_agent.dk_700f_5 import _lint_support as s

pytestmark = pytest.mark.shared_layout_reader


def _setup(shared_reference_layout, tmp_path):
    root = install_root(shared_reference_layout)
    loop = s.require_api(root, tmp_path, "ba_lint_loop")
    workspace, base = s.make_repo(tmp_path)
    return root, loop, workspace, base


def _bad_level(proposals):
    proposals[0].data["level"] = "L9"
    return proposals


def test_renderer_owned_schema_violation_is_not_retried(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-5
    # angle: discrimination
    root, loop, workspace, base = _setup(shared_reference_layout, tmp_path)
    calls = s.script_specialist(monkeypatch, _bad_level)
    run = s.run_loop(loop, root, workspace, base)

    schema = next(c for c in run.rounds[0]["checks"] if c["check_name"] == "check-ac-schema")
    assert schema["verdict"] == "failed"
    assert "rejected-ba-fixable" not in [r["disposition"] for r in run.rounds]
    assert len(calls) == 1
    assert s.published(workspace) == []


@pytest.mark.parametrize(("line", "fixable"), [
    ("  {p}: 'title' is a required property", True),
    ("  {p}: missing required field: 'criteria'", True),
    ("  {p}: {p}: criteria is a likely duplicate of pattern X", True),
    ("  {p}: 'L9' is not one of ['L0']", False),
    ("  {p}: 'readiness' is a required property", False),
    ("  {p}: {p}: criteria assert an effect but declares_side_effect is not set", False),
    ("  file '{p}': new AC file requires origin_agent to identify the criteria author", False),
    ("  file '{p}': criteria was modified but amended_by was not updated", False),
])
def test_hook_line_is_classified_on_its_message(line, fixable):
    # covers: DK-700f-5
    # angle: criterion
    from kernel.standalone_agent.ba_lint import ac_lint

    path = "docs/acceptance-criteria/x/UXP-920a-1.yaml"
    found, got = ac_lint._hook_diagnostics("check-ac-schema", line.format(p=path), ["UXP-920a-1"])
    assert found[0]["record_id"] == "UXP-920a-1"
    assert got is fixable


@pytest.mark.parametrize("stage", ["validate_candidate", "publish_candidate"])
def test_rejection_after_lint_is_never_published_by_a_later_run(
    shared_reference_layout, tmp_path, monkeypatch, stage,
):
    # covers: DK-700f-5-iv
    # angle: discrimination
    from kernel.standalone_agent import runner
    from kernel.standalone_agent.errors import OutputRejectedError

    root, loop, workspace, base = _setup(shared_reference_layout, tmp_path)
    calls = s.script_specialist(monkeypatch)

    def refuse(*_args, **_kwargs):
        raise OutputRejectedError("refused after lint")

    with monkeypatch.context() as patch:
        patch.setattr(runner, stage, refuse)
        with pytest.raises(OutputRejectedError):
            s.run_loop(loop, root, workspace, base)
    assert [r["disposition"] for r in s.evidence(workspace)] == ["rejected-with-evidence"]

    run = s.run_loop(loop, root, workspace, base)
    assert run.disposition == "rejected-with-evidence"
    assert len(calls) == 1
    assert s.published(workspace) == []
