"""DK-900d-1 review: what was held, why a start failed and where a run works are all shown."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys

import pytest
import yaml

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.run_list_support import ok
from tests.kernel.integration.run_start import _support as start_sup

pytestmark = pytest.mark.shared_layout_reader


def test_held_records_are_named_in_the_outcome_and_the_runs_reason(
        project, monkeypatch, capsys):
    # covers: DK-900d-1
    # angle: criterion
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent.families.planning import family

    real = family.STAGES["enrich"].stand_in

    def held(case):
        files = real(case)
        for name, text in files.items():
            data = yaml.safe_load(text)
            data["hold_reason"] = "reference file pending"
            files[name] = yaml.safe_dump(data, sort_keys=False)
        return files

    monkeypatch.setitem(family.STAGES, "enrich",
                        family.STAGES["enrich"]._replace(stand_in=held))
    outcome, _ = sup.run_to_end(project)

    assert sorted(item["id"] for item in outcome.held) == ["UXP-1000a-1", "UXP-1000a-1-i"]
    reason = ok(["status", sup.RUN_ID], project.install, capsys)["reason"]
    assert reason["code"] == "approval_held"
    assert "UXP-1000a-1" in reason["text"] and "reference file pending" in reason["text"]


def _worker_install(project, tmp_path):
    """A private install whose model steps use the offline provider."""
    install = tmp_path / "worker-consumer" / ".leafcutter"
    shutil.copytree(project.install, install)
    settings = install / "kernel" / "graphs" / "model_steps.json"
    data = json.loads(settings.read_text(encoding="utf-8"))
    data["default"]["provider"] = "scripted"
    settings.write_text(json.dumps(data), encoding="utf-8")
    return install


def _run(install, project, tmp_path, fields):
    request = tmp_path / "request.json"
    request.write_text(json.dumps(fields), encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c",
         "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
         "from kernel.graphs.cli import main; "
         "sys.exit(main(sys.argv[2:], install_root=Path(sys.argv[1])))",
         str(install), "run", "plan-feature", "--request", str(request),
         "--workspace", str(project.workspace)],
        capture_output=True, encoding="utf-8", env=start_sup.clean_env(), check=False,
        timeout=600)
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout)["run_id"]


def _settled(project, run_id):
    start_sup.wait_for(
        lambda: project.record(run_id).status.value != "running", f"{run_id} to settle")
    return project.record(run_id)


def test_the_run_command_reaches_the_first_gate_and_the_list_shows_the_branch(
        project, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-1
    # angle: reachability
    monkeypatch.setattr(start_sup, "WAIT_SECONDS", 420)
    install = _worker_install(project, tmp_path)
    fields = {"text": _answers.REQUEST, "component": _answers.COMPONENT, "flow": sup.FLOW,
              "nodes": list(sup.NODES)}

    run_id = _run(install, project, tmp_path, fields)

    record = _settled(project, run_id)
    assert record.status.value == "waiting_human", record.failure
    (listed,) = ok(["list"], install, capsys)["runs"]
    assert (listed["status"], listed["branch"]) == ("waiting_human", sup.BRANCH)


def test_a_refused_worker_start_says_why_in_the_remedy(project, tmp_path, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    monkeypatch.setattr(start_sup, "WAIT_SECONDS", 420)
    install = _worker_install(project, tmp_path)
    sup.git(project.workspace, "checkout", "-q", "-b", "main")

    run_id = _run(install, project, tmp_path,
                  {"text": _answers.REQUEST, "component": _answers.COMPONENT})

    record = _settled(project, run_id)
    assert record.failure.code == "worker_failed"
    assert "is on main" in record.failure.remedy
