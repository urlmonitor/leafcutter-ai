"""DK-900e-1: one command starts a run and writes one record naming who started it.

The starting channel is what the caller's environment and arguments say. It is recorded for
reading; it proves nothing about who called and these tests claim nothing of the kind.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from tests.kernel.integration.run_start import _support as sup

CALLERS = {"session": "session", "atlas": "atlas", "terminal": "terminal"}


def start(project, *, caller: str = "terminal") -> dict:
    return project.command("run", "build-feature", sup.SUBJECT, caller=caller).ok()


def three_runs(project) -> dict[str, str]:
    """Start the same build run as each caller; return {caller: run id}."""
    return {caller: start(project, caller=caller)["run_id"] for caller in CALLERS}


def test_each_channel_writes_exactly_one_run_record_with_the_required_fields(project):
    # covers: DK-900e-1
    # angle: criterion
    ids = three_runs(project)
    assert project.run_ids() == sorted(ids.values()), "exactly one run folder per start"
    for caller, run_id in ids.items():
        saved = project.saved(run_id)
        assert (saved["run_id"], saved["route"], saved["subject_ids"], saved["started_via"]) == (
            run_id, "build-feature", [sup.SUBJECT], CALLERS[caller])
        started = datetime.fromisoformat(saved["started_at"].replace("Z", "+00:00"))
        assert started.utcoffset() == timedelta(0)
        assert project.record(run_id).route == "build-feature", "the store reads it back"


def test_run_records_differ_only_in_run_id_start_time_and_starting_channel(project):
    # covers: DK-900e-1
    # angle: criterion
    ids = three_runs(project)
    project.release()
    records = []
    for run_id in ids.values():
        project.wait_status(run_id, "completed")
        saved = project.saved(run_id)
        for key in ("run_id", "started_at", "started_via", "created_at", "updated_at"):
            saved.pop(key)
        change = saved.pop("last_status_change", None) or {}
        saved["last_status_change"] = {k: v for k, v in change.items()
                                       if k not in ("at", "channel")}
        records.append(saved)
    assert records[0] == records[1] == records[2]


def test_every_host_cli_marker_records_a_session_even_with_the_atlas_arguments(project):
    # covers: DK-900e-1
    # angle: discrimination
    """A marker wins over the Atlas argument list, which wins over nothing."""
    from kernel.graphs import run_control

    assert "CLAUDECODE" in run_control.HOST_CLI_MARKERS
    assert len(run_control.HOST_CLI_MARKERS) >= 2, "Claude Code and Codex"
    assert list(run_control.ATLAS_START_ARGUMENTS) == ["--started-via", "atlas"]
    for marker in run_control.HOST_CLI_MARKERS:
        done = subprocess_start(project, {marker: "1"}, *run_control.ATLAS_START_ARGUMENTS)
        assert project.saved(done["run_id"])["started_via"] == "session", marker


def subprocess_start(project, extra: dict[str, str], *args: str) -> dict:
    """A start with named extra variables in the caller's environment."""
    import subprocess

    done = subprocess.run(
        project.command_line(("run", "build-feature", sup.SUBJECT, *args)), cwd=project.workspace,
        env=sup.clean_env(**extra), capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout)


def test_no_caller_can_name_another_starting_channel(project):
    # covers: DK-900e-1
    # angle: failure
    for value in ("terminal", "session", "person"):
        project.command("run", "build-feature", sup.SUBJECT, "--started-via", value).refused(
            "usage")
    assert project.run_ids() == [] and project.workers() == []


def test_start_run_record_is_written_to_the_real_operational_log_root(project, tmp_path):
    # covers: DK-900e-1
    # angle: real_artifact
    answer = start(project)
    run_dir = project.log_root / "runs" / answer["run_id"]
    assert answer["run_dir"] == str(run_dir)
    assert project.record(answer["run_id"]).subject_ids == [sup.SUBJECT]
    project.release()
    project.wait_status(answer["run_id"], "completed")
    written = {p for p in tmp_path.rglob("*") if p.is_file()}
    outside = [p for p in written if not p.is_relative_to(project.log_root)
               and not p.is_relative_to(project.workspace)
               and not p.is_relative_to(project.pid_dir)
               and not p.is_relative_to(project.install)]
    assert outside == []
    assert [p for p in project.install.rglob("run.json")] == []


def test_run_ids_are_unique_for_starts_at_the_same_time_and_match_one_pattern(project):
    # covers: DK-900e-1
    # angle: boundary
    with ThreadPoolExecutor(max_workers=4) as pool:
        answers = list(pool.map(lambda _: start(project), range(4)))
    from kernel.graphs import run_control

    ids = [answer["run_id"] for answer in answers]
    assert len(set(ids)) == 4 and project.run_ids() == sorted(ids)
    pattern = re.compile(run_control.RUN_ID_PATTERN)
    for run_id in [*ids, "gr-build-0301", "gr-plan-0203", "wf_799e0215-411"]:
        assert pattern.fullmatch(run_id), run_id
    for bad in ("", "..", "gr-build-0301/..", "a b", "nul:"):
        assert not pattern.fullmatch(bad), bad


def test_request_file_fields_and_workspace_reach_the_route(project):
    # covers: DK-900e-1
    # angle: seam
    """What a planning request needs gets to the route's own request type, unchanged."""
    fields = {"text": "Ein Kunde kauft eine Pflanze", "component": "catalog",
              "nodes": ["detail", "notify"]}
    request = project.base / "request file.json"
    request.write_text(json.dumps(fields), encoding="utf-8")
    elsewhere = project.base / "another workspace"
    elsewhere.mkdir()
    try:
        answer = project.command("run", "plan-feature", "--request", str(request),
                                 "--workspace", str(elsewhere)).ok()
        report = project.report(answer["run_id"], elsewhere)
    finally:
        (elsewhere / "release").touch()
    assert report["fields"] == fields and report["subject_ids"] == []
    assert report["workspace"] == str(elsewhere)
    assert project.saved(answer["run_id"])["subject_ids"] == []


def test_workspace_is_the_callers_folder_when_none_is_named(project):
    # covers: DK-900e-1
    # angle: boundary
    answer = start(project)
    report = project.report(answer["run_id"])
    assert report["workspace"] == str(project.workspace)
    assert report["subject_ids"] == [sup.SUBJECT]
