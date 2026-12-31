"""DK-700a-5-x: the refusals the build pair already has hold for every new planning role.

Rights, providers, destinations, path spellings and unreadable replies. Each case first runs
the same role successfully, so a role that is merely absent cannot pass.
"""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st

pytestmark = pytest.mark.shared_layout_mutator

FILE_ROLES = [*st.TRUTH_ROLES, *st.RECORD_ROLES]


def _ready(deployed, tmp_path, role, monkeypatch, capsys):
    """A workspace where ``role`` has just completed once; returns it with the call log."""
    workspace = st.build_workspace(tmp_path, role)
    calls = run.fake_claude(monkeypatch, checks.reply_text(workspace, role))
    run.assert_completed(*run.cli_run(deployed, workspace, role, monkeypatch, capsys))
    calls.clear()
    return workspace, calls


@pytest.mark.parametrize("role", st.NEW_ROLES)
def test_revoked_read_right_blocks_before_any_provider(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-x
    # angle: failure
    workspace, calls = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    with run.catalog_fields(deployed, role, tools="Skill"):
        code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                    output="results-no")
    run.assert_refused(code, receipt, 2, "read")
    assert calls == [] and run.published(workspace / "results-no") == []


@pytest.mark.parametrize("role", FILE_ROLES)
def test_revoked_write_right_blocks_a_file_proposing_role(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    workspace, calls = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    for fields in ({"tools": "Read, Bash"}, {"mutates": []}):
        with run.catalog_fields(deployed, role, **fields):
            code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                        output="results-no")
        run.assert_refused(code, receipt, 2, "write")
    assert calls == [] and run.published(workspace / "results-no") == []


@pytest.mark.parametrize("role", st.NEW_ROLES)
def test_rights_revoked_during_the_provider_call_stop_publication(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    workspace, _ = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    with run.catalog_fields(deployed, role):
        catalog = deployed / "role_catalog.json"

        def revoke():
            data = st.read_json(catalog)
            data["roles"][role]["tools"] = "Skill"
            catalog.write_text(json.dumps(data), encoding="utf-8", newline="\n")

        calls = run.fake_claude(monkeypatch, checks.reply_text(workspace, role),
                                during=revoke)
        code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                    output="results-no")
    run.assert_refused(code, receipt, 4, "revoked")
    assert calls and run.published(workspace / "results-no") == []


@pytest.mark.parametrize("role", st.NEW_ROLES)
def test_codex_is_unavailable_and_the_canonical_store_is_no_destination(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-x
    # angle: failure
    workspace, calls = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                provider="codex", output="results-no")
    run.assert_refused(code, receipt, 3, "codex")
    before = run.sources(workspace)
    for target in ("docs/acceptance-criteria/plant-shop", "docs/product-truth", "../outside"):
        code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys, output=target)
        run.assert_refused(code, receipt, 4, "output")
    assert calls == [] and run.sources(workspace) == before


@pytest.mark.parametrize("role", st.NEW_ROLES)
@pytest.mark.parametrize("text", ["not json", "[" * 100000, '{"output": {}}'],
                         ids=["broken", "too-deep", "missing-contents"])
def test_unreadable_reply_is_refused_with_a_receipt(
    deployed, tmp_path, monkeypatch, capsys, role, text,
):
    # covers: DK-700a-5-x
    # angle: boundary
    workspace, _ = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    calls = run.fake_claude(monkeypatch, text)
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                output="results-no")
    run.assert_refused(code, receipt, 4)
    assert calls and run.published(workspace / "results-no") == []


def _bad_names(role: str) -> list[str]:
    """Spellings that must never be published, built around the role's own kind of file."""
    if role in st.RECORD_ROLES:
        return ["../PLT-300.yaml", "sub/PLT-300.yaml", "NUL.yaml", "PLT-300.yaml.",
                "PLT\n300.yaml"]
    folder = {st.MOCK_DATA: "mock-data", st.MOCKUP: "mockups", st.FLOW: "flows"}[role]
    return [f"{folder}/../../escape.json", f"{folder}/nul/x.json", f"{folder}/plant-shop./x.json",
            f"{folder}/plant-shop /x.json", f"{folder}/a\tb/x.json"]


@pytest.mark.parametrize("role", FILE_ROLES)
def test_aliased_or_escaping_proposal_name_is_refused(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-x
    # angle: failure
    workspace, _ = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    _, contents = checks.good_parts(workspace, role)
    first = next(iter(contents))
    for name in _bad_names(role):
        renamed = {name if key == first else key: text for key, text in contents.items()}
        calls = run.fake_claude(
            monkeypatch, checks.reply_text(workspace, role, ({"files": list(renamed)}, renamed)))
        folders = run.folders(workspace)
        code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                    output="results-no")
        run.assert_refused(code, receipt, 4)
        assert calls and run.published(workspace / "results-no") == [], name
        assert run.folders(workspace) == folders, name
    assert not list(tmp_path.rglob("escape.json"))


@pytest.mark.parametrize("role,field", [
    (st.MOCK_DATA, "classification"), (st.DESIGNER, "pre_pass_report"),
])
@pytest.mark.parametrize("path", [
    "../outside.json", "upstream./x.json", ".leafcutter/x.json", "upstream/a\nb.json",
    "other/x.json",
], ids=["escape", "alias", "protected", "control", "outside-read-roots"])
def test_upstream_input_path_outside_the_grant_is_refused(
    deployed, tmp_path, monkeypatch, capsys, role, field, path,
):
    # covers: DK-700a-5-x
    # angle: failure
    workspace, calls = _ready(deployed, tmp_path, role, monkeypatch, capsys)
    source = workspace / (st.CLASSIFICATION if field == "classification" else st.PRE_PASS)
    for spot in (workspace.parent / "outside.json", workspace / ".leafcutter/x.json",
                 workspace / "upstream/x.json", workspace / "other/x.json"):
        st.put(spot, source.read_text(encoding="utf-8"))
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                output="results-no", **{field: path})
    run.assert_refused(code, receipt, 2)
    assert calls == [] and run.published(workspace / "results-no") == []
