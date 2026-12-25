"""DK-900e-1 and DK-900e-1-i from a deployed install: the launcher and the install's own worker.

A normal install cannot be given a test route, and neither real route exists yet. So the
launcher is proven by its refusals, and a successful start by the deployed kernel driven through
the Python seam (tests/kernel/integration/run_start/_driver.py).
"""

from __future__ import annotations

import pytest

from tests.kernel.integration.run_start import _support as sup
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator


@pytest.fixture
def project(deployed, tmp_path, monkeypatch):
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        made = sup.Project(deployed, deployed, log_root, tmp_path)
        try:
            yield made
        finally:
            made.stop()


def test_unknown_route_is_refused_naming_the_route_and_the_registered_routes(project, deployed):
    # covers: DK-900e-1-i
    # angle: reachability
    done = launch(deployed, ["run", "plan-feture", sup.SUBJECT], project.workspace)
    assert done.returncode == 2, done.stdout + done.stderr
    reason = sup.Answered(done.returncode, done.stdout, done.stderr, 0).refused("unknown_route")
    assert reason["requested"] == "plan-feture" and "plan-feture" in reason["text"]
    assert reason["registered"] == ["plan-feature", "build-feature"]
    assert project.run_ids() == []


def test_start_returns_run_id_and_running_before_any_step_finishes(project, deployed):
    # covers: DK-900e-1
    # angle: deployed
    answer = project.command("run", "build-feature", sup.SUBJECT).ok()
    assert set(answer) == sup.ANSWER_KEYS and answer["status"] == "running"
    assert project.saved(answer["run_id"])["route"] == "build-feature"
    assert project.step_records(answer["run_id"]) == [], "no step has finished"
    assert project.report(answer["run_id"])["status_at_start"] == "running"
    listed = sup.Answered(*_listed(deployed, project), 0).ok()["runs"]
    assert [(e["run_id"], e["status"]) for e in listed] == [(answer["run_id"], "running")]
    project.release()
    project.wait_status(answer["run_id"], "completed")


def _listed(deployed, project) -> tuple[int, str, str]:
    done = launch(deployed, ["list"], project.workspace)
    return done.returncode, done.stdout, done.stderr


def test_installs_own_worker_starts_and_knows_no_route_a_test_put_in(project):
    # covers: DK-900e-1
    # angle: deployed
    """The default worker is shipped and starts; handed the id of a run of a route that only
    the caller knew, it runs nothing and says so in the run."""
    answer = project.command("run", "held-route", sup.SUBJECT, mode="default-worker").ok()
    project.wait_status(answer["run_id"], "failed")
    assert project.record(answer["run_id"]).failure.code == "worker_failed"
    log = project.log_root / "runs" / answer["run_id"] / "worker.log"
    sup.wait_for(lambda: "held-route" in log.read_text(encoding="utf-8"), "the worker log")
    assert not list(project.workspace.glob("report-*.json")), "the test route ran"
