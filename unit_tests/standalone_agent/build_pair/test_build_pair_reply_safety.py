"""DK-700a-5-xi: what a live reply may propose and claim, and what a refusal leaves behind."""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.build_pair import _build_pair_support as s

pytestmark = pytest.mark.shared_layout_mutator

ROLES = [s.WRITER, s.CODER]


def _one_file(role: str, text: str) -> dict[str, str]:
    return {s.NEW_TEST if role == s.WRITER else s.TARGET: text}


def _assert_reply_refused(deployed, workspace, role, contents, monkeypatch, capsys, **overrides):
    calls = s.fake_claude(monkeypatch, s.reply(role, contents))
    code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys, **overrides)
    assert calls, "the refusal must come from checking a produced reply"
    s.assert_refused(code, receipt, (4,))
    assert s.published(workspace / "results") == []


def test_writer_may_not_propose_an_existing_file_outside_its_targets(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = s.build_workspace(tmp_path, s.WRITER)
    existing = "unit_tests/shop/test_existing.py"
    s.put(workspace / existing, "def test_real():\n    assert True\n")
    _assert_reply_refused(deployed, workspace, s.WRITER, {existing: s.sample_test()},
                          monkeypatch, capsys)


@pytest.mark.parametrize("role", ROLES)
def test_reply_too_deeply_nested_to_parse_is_refused_with_a_receipt(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-xi
    # angle: boundary
    workspace = s.build_workspace(tmp_path, role)
    text = (s.sample_test() if role == s.WRITER else s.code_text()) + "x = " + "-" * 200000 + "1\n"
    _assert_reply_refused(deployed, workspace, role, _one_file(role, text), monkeypatch, capsys)


@pytest.mark.parametrize("role", ROLES)
def test_run_claim_in_the_evidence_command_does_not_reach_the_result(
    deployed, tmp_path, monkeypatch, role,
):
    # covers: DK-700a-5-xi
    # angle: failure
    from kernel.standalone_agent.runner import run_assignment

    workspace = s.build_workspace(tmp_path, role)
    claim = "python -m pytest  => ran, 1 failed (RED confirmed)"
    s.fake_claude(monkeypatch, s.reply(role, evidence={**s.UNOBSERVED, "command": claim}))
    _, result = run_assignment(s.assignment(role), workspace=workspace, install_root=deployed,
                               output_dir=workspace / "results", provider="claude")
    named = s.NEW_TEST if role == s.WRITER else s.SUPPLIED
    assert "RED confirmed" not in json.dumps(result.output_payload)
    assert result.output_payload[s.EVIDENCE_KEY[role]] == {
        "available": False, "command": f"python -m pytest {named}",
        "report": None, "summary": None,
    }


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("conflict", ["file-as-folder", "name-too-long"])
def test_refused_publication_leaves_no_new_folders(
    deployed, tmp_path, monkeypatch, capsys, role, conflict,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = s.build_workspace(tmp_path, role)
    long_part = "a" * 300
    if role == s.WRITER:
        first = "unit_tests/shop/deep/test_a.py"
        second = (f"{first}/test_b.py" if conflict == "file-as-folder"
                  else f"unit_tests/shop/deep/test_{long_part}.py")
        contents, overrides = {first: s.sample_test(), second: s.sample_test()}, {}
    else:
        first = "src/shop/deep/a.py"
        second = (f"{first}/b.py" if conflict == "file-as-folder"
                  else f"src/shop/deep/{long_part}.py")
        contents = {first: s.code_text(), second: s.code_text()}
        overrides = {"targets": [first, second]}
    s.fake_claude(monkeypatch, s.reply(role, contents))
    before = s.folders(workspace)

    code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys, **overrides)

    assert code in (2, 4) and receipt["files"] == [], (code, receipt)
    assert s.published(workspace / "results") == []
    assert s.folders(workspace) - before == set()


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("other", [f"{s.AC_ID}7", f"{s.AC_ID}-i", f"X{s.AC_ID}"])
def test_a_longer_criterion_id_does_not_link_the_proposal(
    deployed, tmp_path, monkeypatch, capsys, role, other,
):
    # covers: DK-700a-5-xi
    # angle: boundary
    workspace = s.build_workspace(tmp_path, role)
    text = s.sample_test(other) if role == s.WRITER else s.code_text(other)
    _assert_reply_refused(deployed, workspace, role, _one_file(role, text), monkeypatch, capsys)
