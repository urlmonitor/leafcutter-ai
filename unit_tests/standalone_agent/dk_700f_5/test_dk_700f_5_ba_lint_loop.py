"""DK-700f-5: one draft, the real lint, at most one correction, publish only a validated batch."""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent._graph_support import install_root
from unit_tests.standalone_agent.dk_700f_5 import _lint_support as s

pytestmark = pytest.mark.shared_layout_reader


def _setup(shared_reference_layout, tmp_path):
    root = install_root(shared_reference_layout)
    loop = s.require_api(root, tmp_path, "ba_lint_loop")
    workspace, base = s.make_repo(tmp_path)
    return root, loop, workspace, base


def test_fixable_violation_yields_precise_diagnostics(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-5
    # angle: criterion
    root, loop, workspace, base = _setup(shared_reference_layout, tmp_path)
    s.script_specialist(monkeypatch, s.stale, None)
    first = s.run_loop(loop, root, workspace, base).rounds[0]

    assert first["disposition"] == "rejected-ba-fixable"
    assert first["diagnostics"]
    for diagnostic in first["diagnostics"]:
        assert diagnostic["record_id"] == "UXP-920a-1"
        assert diagnostic["check"] == "requirement_rule_check"
        assert "test intent" in diagnostic["rule"].lower()
        assert diagnostic["remedy"].strip()
    verdicts = {c["check_name"]: (c["verdict"], c["exit_code"]) for c in first["checks"]}
    assert verdicts["requirement_rule_check"] == ("failed", 1)
    assert {verdicts[name][0] for name in s.HOOKS} == {"passed"}


def test_violation_drives_exactly_one_correction_and_whole_batch_recheck(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5
    # angle: criterion
    root, loop, workspace, base = _setup(shared_reference_layout, tmp_path)
    calls = s.script_specialist(monkeypatch, s.stale, None)
    run = s.run_loop(loop, root, workspace, base)

    assert len(calls) == 2
    first, second = (call["invocation"] for call in calls)
    assert first.id != second.id, "a correction is a new invocation"
    assert second.input_payload == first.input_payload, "the original approved facts are kept"
    assert "UXP-920a-1" in calls[1]["seen"] and "test intent" in calls[1]["seen"].lower()
    assert "test intent" not in calls[0]["seen"].lower(), "the draft receives no diagnostics"
    assert [r["kind"] for r in run.rounds] == ["draft", "correction"]
    recheck = run.rounds[1]
    assert sorted(recheck["staged_files"]) == s.STAGED
    assert {c["check_name"] for c in recheck["checks"]} == s.CHECKS
    for check in recheck["checks"]:
        for ac_id in ("UXP-920a-1", "UXP-920a-1-i"):
            assert ac_id in str(check["scope_asserted"]), check["check_name"]
    assert run.disposition == "accepted"


OTHER_SCOPE = [f"{s.STORE}/{name}" for name in ("X-1.yaml", "X-2.yaml", "X-3.yaml")]
_STOPPED = "stopped-checker-failure"


def _report(verdict, records_checked, exit_code, scope=()):
    return {"verdict": verdict, "records_checked": records_checked, "exit_code": exit_code,
            "records_to_commit": list(scope)}


@pytest.mark.parametrize(("report", "hook_override", "disposition"), [
    pytest.param(_report("passed", 0, 0), None, _STOPPED, id="no-records"),
    pytest.param(_report("passed", 1, 0), None, _STOPPED, id="fewer-records"),
    pytest.param(_report("failed", 2, 1), None, _STOPPED, id="failed-fewer-records"),
    pytest.param(_report("passed", 3, 0, OTHER_SCOPE), None, _STOPPED, id="same-count-other-scope"),
    pytest.param(None, {"records_checked": 0}, _STOPPED, id="hook-passed-nothing"),
    pytest.param(None, {"verdict": "failed", "exit_code": 0}, "rejected-with-evidence",
                 id="hook-failed-with-exit-0"),
])
def test_publish_only_on_pass_with_records_checked_over_exact_scope(
    shared_reference_layout, tmp_path, monkeypatch, report, hook_override, disposition,
):
    # covers: DK-700f-5
    # angle: discrimination
    root, loop, workspace, base = _setup(shared_reference_layout, tmp_path)
    s.script_specialist(monkeypatch)

    control_ws, control_base = s.make_repo(tmp_path, "accepted")
    control = s.run_loop(loop, root, control_ws, control_base)
    assert control.disposition == "accepted"
    assert s.published(control_ws) == sorted([*s.BATCH, "repair-manifest.json"])

    broken = s.copied_install(root, tmp_path)
    # Control: the stubbed report over the exact scope is accepted, so only the defect refuses.
    s.stub_rule_check(broken, verdict="passed", records_checked=len(s.STAGED), exit_code=0,
                      records_to_commit=s.STAGED)
    stub_ws, stub_base = s.make_repo(tmp_path, "stubbed")
    assert s.run_loop(loop, broken, stub_ws, stub_base).disposition == "accepted"

    if report:
        s.stub_rule_check(broken, **report)
    if hook_override:
        s.override_hook_result(monkeypatch, "check-ac-pattern-refs", **hook_override)
    run = s.run_loop(loop, broken, workspace, base)
    assert run.disposition == disposition
    assert s.published(workspace) == []


@pytest.mark.parametrize("limits", [
    {"reads": 25, "tokens": 40000, "seconds": 180},
    {"reads": 2500, "tokens": 4000000, "seconds": 1800},
])
def test_loop_makes_at_most_two_specialist_calls(
    shared_reference_layout, tmp_path, monkeypatch, limits,
):
    # covers: DK-700f-5
    # angle: criterion
    root, loop, workspace, base = _setup(shared_reference_layout, tmp_path)
    calls = s.script_specialist(monkeypatch, s.stale)
    run = s.run_loop(loop, root, workspace, base, limits=limits)

    assert len(calls) == 2
    assert len(run.rounds) == 2
    assert run.disposition == "rejected-with-evidence"
    assert s.published(workspace) == []


def test_lint_loop_runs_real_checkers_through_its_entry(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-5
    # angle: reachability
    root, loop, workspace, base = _setup(shared_reference_layout, tmp_path)
    calls = s.script_specialist(monkeypatch, s.stale, None)
    run = s.run_loop(loop, root, workspace, base)

    for round_ in run.rounds:
        assert {c["check_name"] for c in round_["checks"]} == s.CHECKS
        assert all(c["records_checked"] > 0 for c in round_["checks"])
    # The real checker's verdict is consumed: it alone caused the second call and then publication.
    assert len(calls) == 2
    assert run.disposition == "accepted"
    assert s.published(workspace) == sorted([*s.BATCH, "repair-manifest.json"])


def test_loop_publishes_batch_and_manifest_to_real_location(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5
    # angle: real_artifact
    import yaml

    root, loop, workspace, base = _setup(shared_reference_layout, tmp_path)
    s.script_specialist(monkeypatch)
    run = s.run_loop(loop, root, workspace, base)

    assert run.disposition == "accepted"
    out = workspace / "results"
    assert s.published(workspace) == sorted([*s.BATCH, "repair-manifest.json"])
    for name in s.BATCH:
        assert yaml.safe_load((out / name).read_text(encoding="utf-8"))["id"] == name[:-5]
    manifest = json.dumps(json.loads((out / "repair-manifest.json").read_text(encoding="utf-8")))
    assert "UXP-920a" in manifest and "covered_by" in manifest
