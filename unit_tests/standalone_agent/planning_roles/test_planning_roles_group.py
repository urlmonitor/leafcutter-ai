"""DK-700a-5-x: the nine planning roles run through the one installed build contract.

Offline: the scripted backend through the installed launcher, and the Claude path with a local
fake at the native process boundary. Upstream results are pinned fixtures (_planning_store).
"""

from __future__ import annotations

import shutil

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_denials as denials
from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st

pytestmark = pytest.mark.shared_layout_mutator


def _ba_extra_proposal(monkeypatch, **changes):
    """Make the BA's provider also propose a record its assignment does not ask for."""
    from kernel.standalone_agent import runner
    from kernel.standalone_agent.ba.records import Proposal

    real = runner.run_provider

    def wrapped(*args, **kwargs):
        result, batch = real(*args, **kwargs)
        data = {**batch[0].data, "id": "UXP-920a-9", **changes}
        extra = Proposal("UXP-920a-9.yaml", data)
        files = [item.filename for item in [*batch, extra]]
        payload = {**result.output_payload, "files": files}
        return result.model_copy(update={"output_payload": payload}), [*batch, extra]

    monkeypatch.setattr(runner, "run_provider", wrapped)


def _assert_denied(deployed, workspace, role, rule, monkeypatch, capsys):
    build, words = denials.DENIALS[role][rule]
    calls = run.fake_claude(monkeypatch, checks.reply_text(workspace, role, build(workspace, role)))
    before = run.sources(workspace)
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys, output="results-no")
    run.assert_refused(code, receipt, 4, *words)
    assert calls, "the refusal must come from checking a produced reply"
    assert run.published(workspace / "results-no") == []
    assert run.sources(workspace) == before


@pytest.mark.parametrize("role", st.ALL_ROLES)
def test_each_of_the_nine_planning_roles_passes_its_scoped_check(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-x
    # angle: reachability
    workspace = st.build_workspace(tmp_path, role)
    before = run.sources(workspace)

    receipt = run.launch(deployed, workspace, role)

    assert receipt["status"] == "completed" and receipt["provider"] == "scripted"
    assert sorted(receipt["files"]) == run.published(workspace / "results")
    checks.check_result(role, workspace / "results", workspace)
    assert run.sources(workspace) == before

    if role == st.BA:
        _ba_extra_proposal(monkeypatch)
        code, refused = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                    provider="scripted", output="results-no")
        run.assert_refused(code, refused, 4)
        assert run.published(workspace / "results-no") == []
        return

    # The installed prompt and the pinned input reach the host, and its valid reply publishes.
    output, contents = checks.good_parts(workspace, role)
    calls = run.fake_claude(monkeypatch, checks.reply_text(workspace, role, (output, contents)))
    code, live = run.cli_run(deployed, workspace, role, monkeypatch, capsys, output="results-live")
    run.assert_completed(code, live)
    assert len(calls) == 1 and run.installed_body(deployed, role) in calls[0]["system"]
    pinned = "PLT-100a-1" if role in st.HANDOFF_FROM else st.REQUEST
    assert pinned in calls[0]["input"], "the pinned upstream input did not reach the role"
    if role in (st.MOCKUP, st.FLOW):
        assert "Golden Pothos" in calls[0]["input"], "the approved dataset did not reach the role"
    checks.check_result(role, workspace / "results-live", workspace)
    if contents:
        assert sorted(live["files"]) == sorted(contents) == run.published(workspace / "results-live")
    else:
        assert live["files"] == [checks.DECISION_FILE]

    rule = next(iter(denials.DENIALS[role]))
    _assert_denied(deployed, workspace, role, rule, monkeypatch, capsys)


@pytest.mark.parametrize("restriction", [st.CLASSIFIER, st.ITPO, st.DESIGNER, st.BA])
def test_per_role_planning_restrictions_are_each_enforced(
    deployed, tmp_path, monkeypatch, capsys, restriction,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    role = restriction
    workspace = st.build_workspace(tmp_path, role)
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                provider="scripted")
    run.assert_completed(code, receipt)  # an always-refusing gate fails here

    if role == st.CLASSIFIER:
        _assert_denied(deployed, workspace, role, "writes-a-dataset", monkeypatch, capsys)
        # Even a catalog that claims a write tool and a surface gives this role no file.
        with run.catalog_fields(deployed, role, tools="Read, Write",
                                mutates=[{"surface": "docs/product-truth/"}]):
            _assert_denied(deployed, workspace, role, "writes-anything", monkeypatch, capsys)
    elif role == st.BA:
        with monkeypatch.context() as patch:
            _ba_extra_proposal(patch)
            code, receipt = run.cli_run(deployed, workspace, role, patch, capsys,
                                        provider="scripted", output="results-no")
        run.assert_refused(code, receipt, 4)
        assert run.published(workspace / "results-no") == []
        with run.catalog_fields(deployed, role, tools="Read"):
            code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                        provider="scripted", output="results-revoked")
        run.assert_refused(code, receipt, 2, "write")
    else:
        stale = st.handoff(workspace, role)
        stale["records"][0]["sha256"] = "sha256:" + "0" * 64
        for index, claim in enumerate((None, {"from_role": st.HANDOFF_FROM[role]}, stale)):
            calls = run.fake_claude(monkeypatch, checks.reply_text(workspace, role))
            code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                        output=f"results-{index}", handoff=claim)
            run.assert_refused(code, receipt, 2, "handoff")
            assert calls == [] and run.published(workspace / f"results-{index}") == []


def test_existing_ba_behaviour_and_workflow_only_restrictions_preserved(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: criterion
    ba = st.build_workspace(tmp_path, st.BA)
    receipt = run.launch(deployed, ba, st.BA)
    assert receipt == {"status": "completed", "provider": "scripted",
                       "files": checks.BA_FILES, "error": None}
    checks.check_result(st.BA, ba / "results", ba)

    # The BA gained no handoff input: its assignment contract is the one it had.
    borrowed = {"from_role": st.BA, "records": [{"id": "UXP-920a", "sha256": "sha256:" + "0" * 64}]}
    code, refused = run.cli_run(deployed, ba, st.BA, monkeypatch, capsys, provider="scripted",
                                output="results-handoff", handoff=borrowed)
    run.assert_refused(code, refused, 2, "handoff")

    # The workflow-only roles are not open to a plain caller.
    for role in (st.ITPO, st.DESIGNER):
        workspace = st.build_workspace(tmp_path, role)
        code, refused = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                    provider="scripted", handoff=None)
        run.assert_refused(code, refused, 2, "handoff")
        assert run.published(workspace / "results") == []


def test_planning_group_selectable_without_the_build_pair_group(deployed, tmp_path):
    # covers: DK-700a-5-x
    # angle: criterion
    install = shutil.copytree(deployed, tmp_path / "install without the build pair")
    removed = [p for folder in ("agents", "gemini/agents") for name in ("test-writer", "python-coder")
               for p in [install / folder / f"{name}.md"] if p.is_file()]
    removed += [p for name in ("build-assignment", "build-input", "testwriter-output",
                               "coder-output")
                for p in [install / "schemas" / f"standalone-{name}.schema.json"] if p.is_file()]
    assert len(removed) >= 6, "setup: the build pair's assets were not found"
    for path in removed:
        path.unlink()
    prompts = {role: install / "agents" / f"{role}.md" for role in st.ALL_ROLES}
    texts = {role: path.read_bytes() for role, path in prompts.items()}

    # The business analyst first: it runs today, so a broken install copy shows as such.
    for role in (st.BA, *st.NEW_ROLES):
        # Only this role's prompt is installed: no neighbouring planning role takes part.
        for other, path in prompts.items():
            if other == role:
                path.write_bytes(texts[other])
            else:
                path.unlink(missing_ok=True)
        gemini = install / "gemini" / "agents"
        for other in st.ALL_ROLES:
            if other != role:
                (gemini / f"{other}.md").unlink(missing_ok=True)
        workspace = st.build_workspace(tmp_path, role)
        assert not (workspace / "results").exists()
        run.launch(install, workspace, role)
        checks.check_result(role, workspace / "results", workspace)
