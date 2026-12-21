"""Tests for BP-1400a-1: a blocking web-app build and type-check check.

A pull request that changes a file under leafcutter-web/ must get a dedicated
check that installs the web app's dependencies and runs ``next build`` (which
runs the TypeScript compiler), fails on any build or type error, and is a hard,
blocking check rather than an informational one.

Two kinds of test:

* Structural assertions over the real ``.github/workflows/ci.yml``: the job
  exists under its stable name (the cross-AC contract BP-1400a-4 wires into the
  required checks), installs then builds inside leafcutter-web/, and carries no
  ``continue-on-error`` or ``|| true`` that would turn a red build green. That a
  non-zero step fails the job and a failed required check blocks the merge is
  GitHub Actions semantics, not something a unit test can re-prove.
* Behavioural runs of the job's own change-detection step, executed out of
  ci.yml in a throwaway git repository: a web-app change switches the check on,
  any other change lets it pass without building, a push to main always builds,
  and a diff that cannot be computed fails the job loudly.

The failing path on a real type error is BP-1400a-1-i, not this AC.

DECISION HISTORY
- 2026-12-21 [ac/bp-1400-web-ci-gate]: Carried over from the abandoned
  EPIC-ChangesToTheWebAppCantReachUsersBroken worktree (never committed) and
  strengthened: stable name pinned verbatim, install-before-build order, step-
  level continue-on-error, and the detect step executed behaviourally.
"""
from __future__ import annotations

import pytest
import yaml

from . import _web_ci_jobs as ci

BUILD_COMMAND = "next build"
STABLE_NAME = "Web app build and type-check (BP-1400a-1)"


@pytest.fixture(scope="module")
def build_job() -> dict:
    """The ci.yml job that runs ``next build``; fails the test when absent."""
    _, job = ci.find_job(ci.load_jobs(), BUILD_COMMAND)
    assert job is not None, (
        "No job in .github/workflows/ci.yml runs 'next build': the web app has no "
        "build/type-check check."
    )
    return job


def test_dedicated_job_carries_the_stable_check_name(build_job: dict) -> None:
    # covers: BP-1400a-1
    """The job's name is the exact string BP-1400a-4 adds to the required checks."""
    assert build_job.get("name") == STABLE_NAME


def test_job_installs_dependencies_then_builds_inside_the_web_app(build_job: dict) -> None:
    # covers: BP-1400a-1
    """``npm ci`` runs before ``next build``, both in leafcutter-web/."""
    steps = build_job.get("steps") or []
    install = ci.steps_running(build_job, "npm ci")
    build = ci.steps_running(build_job, BUILD_COMMAND)
    assert install, "the job must install dependencies with 'npm ci'"
    assert build, "the job must run 'next build'"
    assert steps.index(install[0]) < steps.index(build[0]), "npm ci must run before next build"
    for step in (install[0], build[0]):
        assert step.get("working-directory") == ci.WEB_DIR, step


def test_job_sets_up_node_with_the_web_lockfile_cache(build_job: dict) -> None:
    # covers: BP-1400a-1
    """Node comes from actions/setup-node with npm caching on the web lockfile."""
    setup = [s for s in build_job.get("steps") or [] if str(s.get("uses", "")).startswith("actions/setup-node@")]
    assert setup, "the job must set up Node with actions/setup-node"
    with_block = setup[0].get("with") or {}
    assert with_block.get("cache") == "npm"
    assert with_block.get("cache-dependency-path") == f"{ci.WEB_DIR}/package-lock.json"


def test_job_runs_on_every_pull_request_to_main(build_job: dict) -> None:
    # covers: BP-1400a-1
    """The workflow triggers on pull requests to main and the job has no job-level skip."""
    with ci.CI_YML_PATH.open(encoding="utf-8") as handle:
        workflow = yaml.safe_load(handle)
    triggers = workflow.get("on") or workflow.get(True) or {}
    assert "main" in (triggers.get("pull_request") or {}).get("branches", [])
    assert "if" not in build_job, (
        "a job-level if: can skip the job entirely, which never reports a result; "
        "scoping belongs in the detect step so the check always reports"
    )


def test_job_is_blocking_not_informational(build_job: dict) -> None:
    # covers: BP-1400a-1
    """No continue-on-error on the job or any step, and no '|| true' masking an exit code."""
    assert "continue-on-error" not in build_job, "the job must not carry continue-on-error"
    for step in build_job.get("steps") or []:
        assert "continue-on-error" not in step, step
        assert "|| true" not in str(step.get("run", "")), step


def test_install_and_build_are_gated_only_by_the_web_app_detect_step(build_job: dict) -> None:
    # covers: BP-1400a-1
    """The heavy steps run exactly when the detect step found a leafcutter-web/ change."""
    detect = ci.detect_step(build_job)
    assert detect is not None, "the job must have a change-detection step with id: changed"
    assert f"'{ci.WEB_DIR}/'" in str(detect.get("run", "")), "detect must diff the leafcutter-web/ pathspec"
    for step in ci.steps_running(build_job, "npm ci") + ci.steps_running(build_job, BUILD_COMMAND):
        assert step.get("if") == ci.GATE_CONDITION, step


def test_detect_step_switches_the_check_on_for_a_web_app_change(build_job: dict, tmp_path) -> None:
    # covers: BP-1400a-1
    """A pull request that changes a file under leafcutter-web/ builds the web app."""
    repo = ci.make_pr_repo(tmp_path, "leafcutter-web/app/page.tsx")
    completed, outputs = ci.run_detect_step(
        ci.required_detect_step(build_job), repo, event_name="pull_request", base_ref="main"
    )
    assert completed.returncode == 0, completed.stderr
    assert outputs.get("run") == "true"


def test_detect_step_passes_without_building_when_no_web_file_changed(build_job: dict, tmp_path) -> None:
    # covers: BP-1400a-1
    """A pull request touching only other files reports a pass without building."""
    repo = ci.make_pr_repo(tmp_path, "scripts/unrelated.py")
    completed, outputs = ci.run_detect_step(
        ci.required_detect_step(build_job), repo, event_name="pull_request", base_ref="main"
    )
    assert completed.returncode == 0, completed.stderr
    assert outputs.get("run") == "false"


def test_detect_step_always_builds_on_a_push_to_main(build_job: dict, tmp_path) -> None:
    # covers: BP-1400a-1
    """On a push there is no pull-request base, so the whole web app is built."""
    repo = ci.make_pr_repo(tmp_path, "scripts/unrelated.py")
    completed, outputs = ci.run_detect_step(ci.required_detect_step(build_job), repo, event_name="push", base_ref="")
    assert completed.returncode == 0, completed.stderr
    assert outputs.get("run") == "true"


def test_detect_step_fails_loudly_when_the_diff_cannot_be_computed(build_job: dict, tmp_path) -> None:
    # covers: BP-1400a-1
    """A missing base ref fails the job; it never falls through to a skipped, green check."""
    repo = ci.make_pr_repo(tmp_path, "leafcutter-web/app/page.tsx")
    completed, outputs = ci.run_detect_step(
        ci.required_detect_step(build_job), repo, event_name="pull_request", base_ref="no-such-base"
    )
    assert completed.returncode != 0
    assert "run" not in outputs
