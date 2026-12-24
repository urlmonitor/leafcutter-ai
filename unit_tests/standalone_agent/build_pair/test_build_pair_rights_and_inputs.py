"""DK-700a-5-vii / -xi: rights come from well-formed declarations and hold for the whole run;
the result is bound to the sources it was given, and bad inputs are refused at admission.
"""

from __future__ import annotations

import json
import re

import pytest

from unit_tests.standalone_agent.build_pair import _build_pair_support as s

pytestmark = pytest.mark.shared_layout_mutator

ROLES = [s.WRITER, s.CODER]


def _run(deployed, workspace, role, out="results", provider="scripted", **overrides):
    from kernel.standalone_agent.runner import run_assignment

    return run_assignment(s.assignment(role, **overrides), workspace=workspace,
                          install_root=deployed, output_dir=workspace / out, provider=provider)


def _assert_blocked_before_provider(deployed, workspace, role, monkeypatch, capsys, **overrides):
    calls = s.fake_claude(monkeypatch, s.reply(role))
    code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys, **overrides)
    s.assert_refused(code, receipt, (2,))
    assert calls == [] and s.published(workspace / "results") == []


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("tools", [{"Read": False, "Write": False}, 7, True],
                         ids=["mapping-of-false", "number", "true"])
def test_malformed_tools_declaration_is_refused_and_grants_nothing(
    deployed, tmp_path, monkeypatch, capsys, role, tools,
):
    # covers: DK-700a-5-vii
    # angle: failure
    workspace = s.build_workspace(tmp_path, role)
    with s.catalog_fields(deployed, role, tools=tools):
        _assert_blocked_before_provider(deployed, workspace, role, monkeypatch, capsys)


@pytest.mark.parametrize("role", ROLES)
def test_an_unknown_provider_has_no_rights(deployed, role):
    # covers: DK-700a-5-vii
    # angle: failure
    from kernel.standalone_agent.effective_rights import role_rights
    from kernel.standalone_agent.errors import AdmissionError

    entry = s.read_json(deployed / "role_catalog.json")["roles"][role]
    policy = s.assignment(role)["role_policy"]
    assert role_rights(entry, policy, "scripted") == {"read", "write"}
    with pytest.raises(AdmissionError):
        role_rights(entry, policy, "not-a-provider")


@pytest.mark.parametrize("role", ROLES)
def test_codex_keeps_the_provider_unavailable_exit_code(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-vii
    # angle: criterion
    workspace = s.build_workspace(tmp_path, role)
    calls = s.fake_claude(monkeypatch, s.reply(role))
    code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys, provider="codex")
    s.assert_refused(code, receipt, (3,))
    assert calls == [] and s.published(workspace / "results") == []


@pytest.mark.parametrize("role", ROLES)
def test_a_role_declaring_no_mutates_may_not_write(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-vii
    # angle: discrimination
    workspace = s.build_workspace(tmp_path, role)
    with s.catalog_fields(deployed, role, mutates=[]):
        _assert_blocked_before_provider(deployed, workspace, role, monkeypatch, capsys)


@pytest.mark.parametrize("role", ROLES)
def test_publication_is_checked_against_the_real_provider(deployed, tmp_path, monkeypatch, role):
    # covers: DK-700a-5-vii
    # angle: discrimination
    from kernel.standalone_agent import effective_rights
    from kernel.standalone_agent.errors import OutputRejectedError

    workspace = s.build_workspace(tmp_path, role)

    def claude_loses_write():
        monkeypatch.setitem(effective_rights._PROVIDER_RIGHTS, "claude", frozenset({"read"}))

    calls = s.fake_claude(monkeypatch, s.reply(role), during=claude_loses_write)
    with pytest.raises(OutputRejectedError) as refused:
        _run(deployed, workspace, role, provider="claude")
    assert "no provider started" not in str(refused.value).lower()
    assert calls and s.published(workspace / "results") == []


@pytest.mark.parametrize("role", ROLES)
def test_rights_revoked_during_the_provider_call_stop_publication(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-vii
    # angle: discrimination
    workspace = s.build_workspace(tmp_path, role)
    with s.catalog_fields(deployed, role):
        catalog = deployed / "role_catalog.json"

        def revoke():
            data = s.read_json(catalog)
            data["roles"][role]["tools"] = "Read"
            catalog.write_text(json.dumps(data), encoding="utf-8", newline="\n")

        calls = s.fake_claude(monkeypatch, s.reply(role), during=revoke)
        code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys)
    assert calls
    s.assert_refused(code, receipt, (4,))
    assert "no provider started" not in receipt["error"].lower()
    assert s.published(workspace / "results") == []


def _hashes(result) -> dict[str, str]:
    return {key: value for key, value in result.diagnostics.items()
            if isinstance(value, str) and re.fullmatch(r"(sha256:)?[0-9a-f]{64}", value)}


@pytest.mark.parametrize("role", ROLES)
def test_result_names_a_hash_that_follows_the_target_text(deployed, tmp_path, role):
    # covers: DK-700a-5-xi
    # angle: real_artifact
    workspace = s.build_workspace(tmp_path, role)
    _, first = _run(deployed, workspace, role, out="results-1")
    _, again = _run(deployed, workspace, role, out="results-2")
    s.put(workspace / s.TARGET, 'def availability(stock):\n    return "changed"\n')
    _, changed = _run(deployed, workspace, role, out="results-3")

    follows = [key for key, value in _hashes(first).items()
               if _hashes(again).get(key) == value and _hashes(changed).get(key) not in (None, value)]
    assert follows, (
        f"no hash in the result is stable for one source and differs for another: "
        f"{_hashes(first)} / {_hashes(changed)}")


@pytest.mark.parametrize("text", ["", "x = 1\n", "def helper():\n    return 1\n"],
                         ids=["empty", "statement", "helper-only"])
def test_supplied_test_file_without_a_test_is_refused(
    deployed, tmp_path, monkeypatch, capsys, text,
):
    # covers: DK-700a-5-xi
    # angle: boundary
    workspace = s.build_workspace(tmp_path, s.CODER)
    s.put(workspace / s.SUPPLIED, text)
    _assert_blocked_before_provider(deployed, workspace, s.CODER, monkeypatch, capsys)


@pytest.mark.parametrize("role", ROLES)
def test_target_starting_with_a_byte_order_mark_is_valid(deployed, tmp_path, role):
    # covers: DK-700a-5-xi
    # angle: boundary
    workspace = s.build_workspace(tmp_path, role)
    (workspace / s.TARGET).write_bytes(
        b"\xef\xbb\xbfdef availability(stock):\n    return 'in-stock'\n")
    _, result = _run(deployed, workspace, role)
    assert result.status.value == "completed"
    assert s.published(workspace / "results")


@pytest.mark.parametrize("role", ROLES)
def test_criteria_that_differ_from_the_stored_record_are_refused(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = s.build_workspace(tmp_path, role)
    _assert_blocked_before_provider(
        deployed, workspace, role, monkeypatch, capsys,
        criteria="Given any plant, When availability is read, Then the answer is 'free'.")
