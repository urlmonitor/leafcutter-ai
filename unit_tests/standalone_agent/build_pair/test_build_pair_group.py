"""DK-700a-5-xi: test-writer and python-coder as standalone specialists.

Offline, scripted provider only, against a deployed install. Each role gets a consumer
holding only its own supplied case (see _build_pair_support).
"""

from __future__ import annotations

import ast
import os
import socket
import subprocess

import jsonschema
import pytest

from unit_tests.standalone_agent.build_pair import _build_pair_support as s

pytestmark = pytest.mark.shared_layout_mutator


def _errors():
    from kernel.standalone_agent.errors import AdmissionError, OutputRejectedError

    return AdmissionError, OutputRejectedError


def _proposed(result, role):
    return result.output_payload[s.PAYLOAD_KEY[role]]


def _assert_contract(result, role):
    assert result.status.value == "completed"
    jsonschema.validate(result.output_payload,
                        s.read_json(s.SCHEMAS / f"{s.OUTPUT_SCHEMA[role]}.schema.json"))
    evidence = result.output_payload[s.EVIDENCE_KEY[role]]
    assert evidence["available"] is False and not evidence.get("report")
    assert all(u.calls == 0 for u in result.usage)


def _assert_refused_output(deployed, workspace, role, monkeypatch, change, out):
    _, output_error = _errors()
    with s.provider_wrapper(monkeypatch, change) as calls:
        with pytest.raises(output_error):
            s.direct(deployed, workspace, role, out=out)
    assert calls, "the refusal must come from checking a produced proposal"
    assert s.published(workspace / out) == []


def _assert_refused_admission(deployed, workspace, role, monkeypatch, out, **overrides):
    admission_error, _ = _errors()
    with s.provider_wrapper(monkeypatch) as calls:
        with pytest.raises(admission_error) as refused:
            s.direct(deployed, workspace, role, out=out, **overrides)
    assert not calls, "no provider may start when a prerequisite is missing"
    assert s.published(workspace / out) == []
    return str(refused.value)


def test_test_writer_produces_linked_patch_and_refuses_the_three_conditions(
    deployed, tmp_path, monkeypatch,
):
    # covers: DK-700a-5-xi
    # angle: discrimination
    workspace = s.build_workspace(tmp_path, s.WRITER)
    before = s.sources(workspace)

    with s.provider_wrapper(monkeypatch, lambda result, batch: (result, batch)):
        _, result = s.direct(deployed, workspace, s.WRITER)
    _assert_contract(result, s.WRITER)
    tests = _proposed(result, s.WRITER)
    assert s.published(workspace / "results") == sorted(tests)
    for name in tests:
        assert name.startswith(("unit_tests/", "tests/"))
        assert name.rsplit("/", 1)[-1].startswith("test_")
        text = (workspace / "results" / name).read_text(encoding="utf-8")
        ast.parse(text)
        assert s.AC_ID in text and "def test_" in text

    # Production code is refused even though the caller listed it as a target.
    _assert_refused_output(deployed, workspace, s.WRITER, monkeypatch,
                           s.move_proposal(s.WRITER, s.TARGET), "results-production")
    claimed = {"available": True, "command": "python -m pytest", "report": "1 failed",
               "summary": "red"}
    _assert_refused_output(deployed, workspace, s.WRITER, monkeypatch,
                           s.alter_payload(red_evidence=claimed), "results-claim")

    s.write_record(workspace, designed=False)
    message = _assert_refused_admission(deployed, workspace, s.WRITER, monkeypatch,
                                        "results-no-design")
    assert "design" in message.lower()
    s.write_record(workspace)
    assert s.sources(workspace) == before


def test_python_coder_produces_linked_patch_and_refuses_the_three_conditions(
    deployed, tmp_path, monkeypatch,
):
    # covers: DK-700a-5-xi
    # angle: discrimination
    workspace = s.build_workspace(tmp_path, s.CODER)
    before = s.sources(workspace)

    _, result = s.direct(deployed, workspace, s.CODER)
    _assert_contract(result, s.CODER)
    assert _proposed(result, s.CODER) == [s.TARGET]
    assert result.output_payload.get("consumed_tests") == [s.SUPPLIED]
    assert s.published(workspace / "results") == [s.TARGET]
    text = (workspace / "results" / s.TARGET).read_text(encoding="utf-8")
    ast.parse(text)
    assert s.AC_ID in text and "def availability" in text

    # Missing prerequisites: no supplied test, and a supplied test that is not there.
    _assert_refused_admission(deployed, workspace, s.CODER, monkeypatch, "results-none",
                              supplied_tests=[])
    _assert_refused_admission(deployed, workspace, s.CODER, monkeypatch, "results-absent",
                              supplied_tests=["unit_tests/shop/test_not_there.py"])

    # The test is also listed in targets, so only the no-test-edit rule can refuse this.
    _, output_error = _errors()
    with s.provider_wrapper(monkeypatch, s.move_proposal(s.CODER, s.SUPPLIED,
                                                        keep_original=True)):
        with pytest.raises((output_error, _errors()[0])):
            s.direct(deployed, workspace, s.CODER, out="results-edit",
                     targets=[s.TARGET, s.SUPPLIED])
    assert s.published(workspace / "results-edit") == []

    claimed = {"available": True, "command": "python -m pytest", "report": "1 passed",
               "summary": "green"}
    _assert_refused_output(deployed, workspace, s.CODER, monkeypatch,
                           s.alter_payload(evidence=claimed), "results-claim")
    assert s.sources(workspace) == before


def test_build_pair_roles_run_independently_and_reject_each_others_scope(
    deployed, tmp_path, monkeypatch,
):
    # covers: DK-700a-5-xi
    # angle: discrimination
    writer = s.build_workspace(tmp_path, s.WRITER)
    coder = s.build_workspace(tmp_path, s.CODER)
    assert not (writer / s.SUPPLIED).exists(), "setup: the writer has no coder-side material"

    # A test-writer proposal left lying around is not the coder's supplied test.
    leftover = "results-writer/unit_tests/shop/test_leftover.py"
    s.put(coder / leftover, "def test_leftover():\n    assert False\n")
    _, coded = s.direct(deployed, coder, s.CODER)
    assert coded.output_payload.get("consumed_tests") == [s.SUPPLIED]
    _assert_refused_admission(deployed, coder, s.CODER, monkeypatch, "results-leftover",
                              supplied_tests=[])
    _, written = s.direct(deployed, writer, s.WRITER)
    assert _proposed(written, s.WRITER)

    # The other role's kind of path, and paths outside the grant.
    _assert_refused_output(deployed, writer, s.WRITER, monkeypatch,
                           s.move_proposal(s.WRITER, s.TARGET), "results-cross")
    _assert_refused_output(deployed, coder, s.CODER, monkeypatch,
                           s.move_proposal(s.CODER, "unit_tests/shop/test_new.py"),
                           "results-cross")
    for index, forbidden in enumerate(("src/shop/forbidden.py", "../escape.py")):
        _assert_refused_output(deployed, coder, s.CODER, monkeypatch,
                               s.move_proposal(s.CODER, forbidden, keep_original=True),
                               f"results-forbidden-{index}")
    assert not list(tmp_path.rglob("escape.py"))

    # Each role is held to its own template grants.
    admission_error, _ = _errors()
    for role, workspace in ((s.WRITER, writer), (s.CODER, coder)):
        with s.without_template_tools(deployed, role, "Write", "Edit"):
            with pytest.raises(admission_error):
                s.direct(deployed, workspace, role, out="results-revoked")
        assert s.published(workspace / "results-revoked") == []


def test_standalone_proposal_confers_no_publication_authority(deployed, tmp_path, monkeypatch):
    # covers: DK-700a-5-xi
    # angle: discrimination
    def forbidden(*args, **kwargs):
        pytest.fail("a standalone proposal run started a process or a connection")

    for role in (s.WRITER, s.CODER):
        workspace = s.build_workspace(tmp_path, role)
        before = s.sources(workspace)
        with monkeypatch.context() as patch:
            # Both templates grant Bash and Agent; neither may be exercised by this run.
            patch.setattr(subprocess, "Popen", forbidden)
            patch.setattr(os, "system", forbidden)
            patch.setattr(socket.socket, "connect", forbidden)
            _, result = s.direct(deployed, workspace, role)
        _assert_contract(result, role)
        assert not (workspace / s.MARKER).exists(), "the supplied test was executed"
        assert s.sources(workspace) == before

        # A proposal that asks for publication rights is not a valid result.
        for extra in ("commit", "approve", "merge", "command"):
            _assert_refused_output(deployed, workspace, role, monkeypatch,
                                   s.alter_payload(**{extra: "git push"}), f"results-{extra}")

        # The assignment cannot widen proposal-only writing either.
        from kernel.standalone_agent.errors import AdmissionError
        from kernel.standalone_agent.runner import run_assignment

        data = s.assignment(role)
        data["role_policy"]["write_mode"] = "commit"
        with pytest.raises(AdmissionError) as refused:
            run_assignment(data, workspace=workspace, install_root=deployed,
                           output_dir=workspace / "results-mode", provider="scripted")
        assert "no runnable specialist" not in str(refused.value)


def test_build_pair_group_is_reachable_through_the_real_cli(deployed, tmp_path):
    # covers: DK-700a-5-xi
    # angle: reachability
    workspace = s.build_workspace(tmp_path, s.CODER)
    before = s.sources(workspace)
    receipt = s.launch(deployed, workspace, s.CODER)
    assert receipt == {"status": "completed", "provider": "scripted",
                       "files": [s.TARGET], "error": None}
    assert s.published(workspace / "results") == [s.TARGET]
    assert s.AC_ID in (workspace / "results" / s.TARGET).read_text(encoding="utf-8")
    assert s.sources(workspace) == before
    assert not (workspace / s.MARKER).exists()


def test_proposed_patch_is_written_as_a_real_file_with_no_production_edits(deployed, tmp_path):
    # covers: DK-700a-5-xi
    # angle: real_artifact
    workspace = s.build_workspace(tmp_path, s.WRITER)
    before = s.sources(workspace)
    receipt = s.launch(deployed, workspace, s.WRITER)
    assert receipt["status"] == "completed" and receipt["files"]
    assert s.published(workspace / "results") == sorted(receipt["files"])
    for name in receipt["files"]:
        assert name.startswith(("unit_tests/", "tests/"))
        assert name.rsplit("/", 1)[-1].startswith("test_") and name.endswith(".py")
        text = (workspace / "results" / name).read_text(encoding="utf-8")
        ast.parse(text)
        assert s.AC_ID in text
    assert s.sources(workspace) == before
