"""DK-900e-1-i (and the other refusals of a start): refused, and nothing is created."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from tests.kernel.integration.run_start import _driver
from tests.kernel.integration.run_start import _support as sup

_PROBE = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from kernel.graphs.cli import main
code = main(["run", "plan-feture"], install_root=Path(sys.argv[2]))
loaded = sorted(n for n in sys.modules if n.split(".")[0].startswith("langgraph"))
print(json.dumps({"code": code, "langgraph": loaded}))
"""


def nothing_happened(project) -> None:
    assert project.run_ids() == [] and project.workers() == []
    assert not (project.log_root / "runs").exists()


def test_unknown_route_creates_no_run_record_runs_no_step_and_calls_no_model(project):
    # covers: DK-900e-1-i
    # angle: discrimination
    """must_catch: drop the route is registered condition; the gate always allows. Either one
    writes a run folder, starts a worker or answers exit 0 here."""
    reason = project.command("run", "plan-feture", sup.SUBJECT).refused("unknown_route")
    assert reason["requested"] == "plan-feture" and "plan-feture" in reason["text"]
    assert reason["registered"] == ["plan-feature", "build-feature", "held-route",
                                    "raising-route", "dying-route", "absent-route"]
    nothing_happened(project)
    done = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", _PROBE, str(sup.ROOT),
         str(project.install)], cwd=project.workspace, env=sup.clean_env(),
        capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.splitlines()[-1]) == {"code": 2, "langgraph": []}
    nothing_happened(project)


def test_unknown_route_refusal_is_identical_for_all_three_callers(project):
    # covers: DK-900e-1-i
    # angle: criterion
    answers = [project.command("run", "plan-feture", sup.SUBJECT, caller=caller)
               for caller in ("session", "atlas", "terminal")]
    assert [answer.code for answer in answers] == [2, 2, 2], answers[0].out
    assert answers[0].out == answers[1].out == answers[2].out
    assert answers[0].json()["reason"]["code"] == "unknown_route"
    nothing_happened(project)


@pytest.mark.parametrize("name", ["plan", "Plan-Feature", "build the feature", ""])
def test_near_misses_and_free_text_are_not_resolved_to_a_route(project, name):
    # covers: DK-900e-1-i
    # angle: boundary
    project.command("run", name, sup.SUBJECT).refused("unknown_route")
    nothing_happened(project)


def test_route_that_refuses_its_subject_starts_nothing(project):
    # covers: DK-900e-1
    # angle: failure
    """A cancelled or unknown subject is the route's to say, before anything is written."""
    reason = project.command("run", "build-feature", _driver.REFUSED_SUBJECT).refused(
        "request_refused")
    assert _driver.CANCELLED_WORDS in reason["text"]
    nothing_happened(project)


@pytest.mark.parametrize("content", [None, "{not json", '["a list"]'])
def test_unreadable_request_file_starts_nothing(project, content):
    # covers: DK-900e-1
    # angle: failure
    path = project.base / "request.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    project.command("run", "plan-feature", "--request", str(path)).refused("request_refused")
    nothing_happened(project)


def test_registered_route_that_is_not_part_of_the_install_starts_nothing(project):
    # covers: DK-900e-1
    # angle: failure
    project.command("run", "absent-route", sup.SUBJECT).refused("route_unavailable")
    nothing_happened(project)


@pytest.mark.parametrize("args", [(), ("build-feature", "--what", "x"),
                                  ("build-feature", "--request")])
def test_malformed_start_is_a_usage_refusal(project, args):
    # covers: DK-900e-1
    # angle: boundary
    project.command("run", *args).refused("usage")
    nothing_happened(project)
