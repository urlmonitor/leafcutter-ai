"""Tests for BP-1400b-1: a blocking web-app style check.

A pull request that changes a file under leafcutter-web/ must get a dedicated
style check, separate from the build/type-check check (BP-1400a-1), that runs
``next lint`` (ESLint with eslint-config-next) over the web app, fails on any
style-rule violation, and is a hard, blocking check.

Two kinds of test:

* Structural assertions over the real ``.github/workflows/ci.yml``: the job
  exists under its stable name (the cross-AC contract BP-1400a-4 wires into the
  required checks), installs then lints inside leafcutter-web/ with
  ``--max-warnings 0`` (a rule reported as a warning is still a violation), and
  carries no ``continue-on-error`` or ``|| true`` that would turn a red lint
  green.
* Behavioural runs of the job's own change-detection step, executed out of
  ci.yml in a throwaway git repository, plus a check that it is the SAME step
  the build/type-check job uses, so one web-app change can never trigger one
  check while the other silently skips (BP-1400a-2).

The failing path on a real unescaped-entity violation is BP-1400b-1-i, not this AC.

DECISION HISTORY
- 2026-12-21 [ac/bp-1400-web-ci-gate]: Carried over from the abandoned
  EPIC-ChangesToTheWebAppCantReachUsersBroken worktree (never committed) and
  strengthened: stable name pinned verbatim, --max-warnings 0, step-level
  continue-on-error, shared detect step, detect step executed behaviourally.
"""
from __future__ import annotations

import pytest

from . import _web_ci_jobs as ci

LINT_COMMAND = "next lint"
BUILD_COMMAND = "next build"
STABLE_NAME = "Web app style (next lint) (BP-1400b-1)"


@pytest.fixture(scope="module")
def jobs() -> dict:
    """The parsed ``jobs`` mapping of ci.yml."""
    return ci.load_jobs()


@pytest.fixture(scope="module")
def style_job(jobs: dict) -> dict:
    """The ci.yml job that runs ``next lint``; fails the test when absent."""
    _, job = ci.find_job(jobs, LINT_COMMAND)
    assert job is not None, (
        "No job in .github/workflows/ci.yml runs 'next lint': the web app has no style check."
    )
    return job


def test_dedicated_style_job_carries_the_stable_check_name(style_job: dict) -> None:
    # covers: BP-1400b-1
    """The job's name is the exact string BP-1400a-4 adds to the required checks."""
    assert style_job.get("name") == STABLE_NAME


def test_style_job_is_separate_from_the_build_job(jobs: dict, style_job: dict) -> None:
    # covers: BP-1400b-1
    """The style check is its own job and does not also build the web app."""
    style_id, _ = ci.find_job(jobs, LINT_COMMAND)
    build_id, _ = ci.find_job(jobs, BUILD_COMMAND)
    assert build_id is not None, "the build/type-check job (BP-1400a-1) must exist alongside"
    assert style_id != build_id
    assert BUILD_COMMAND not in ci.step_runs(style_job)


def test_style_job_installs_then_lints_inside_the_web_app(style_job: dict) -> None:
    # covers: BP-1400b-1
    """``npm ci`` runs before ``next lint``, both in leafcutter-web/."""
    steps = style_job.get("steps") or []
    install = ci.steps_running(style_job, "npm ci")
    lint = ci.steps_running(style_job, LINT_COMMAND)
    assert install, "the job must install dependencies with 'npm ci'"
    assert lint, "the job must run 'next lint'"
    assert steps.index(install[0]) < steps.index(lint[0]), "npm ci must run before next lint"
    for step in (install[0], lint[0]):
        assert step.get("working-directory") == ci.WEB_DIR, step


def test_lint_fails_on_warnings_too(style_job: dict) -> None:
    # covers: BP-1400b-1
    """Every reported rule violation fails the check, including those ESLint grades as warnings."""
    lint_run = str(ci.steps_running(style_job, LINT_COMMAND)[0]["run"])
    assert "--max-warnings 0" in lint_run


def test_style_job_is_blocking_not_informational(style_job: dict) -> None:
    # covers: BP-1400b-1
    """No continue-on-error on the job or any step, no '|| true', no job-level skip."""
    assert "continue-on-error" not in style_job, "the job must not carry continue-on-error"
    assert "if" not in style_job, "a job-level if: skips the job and it then reports nothing"
    for step in style_job.get("steps") or []:
        assert "continue-on-error" not in step, step
        assert "|| true" not in str(step.get("run", "")), step


def test_style_job_uses_the_same_web_app_detect_step_as_the_build_job(jobs: dict, style_job: dict) -> None:
    # covers: BP-1400b-1
    """One scoping rule for both checks, and it gates the install and lint steps."""
    _, build_job = ci.find_job(jobs, BUILD_COMMAND)
    assert build_job is not None, "the build/type-check job (BP-1400a-1) must exist alongside"
    style_detect = ci.required_detect_step(style_job)
    assert style_detect == ci.detect_step(build_job), (
        "the style and build/type-check jobs must share an identical detect step"
    )
    for step in ci.steps_running(style_job, "npm ci") + ci.steps_running(style_job, LINT_COMMAND):
        assert step.get("if") == ci.GATE_CONDITION, step


@pytest.mark.parametrize(
    ("changed_path", "event_name", "expected_run"),
    [
        ("leafcutter-web/components/hero.tsx", "pull_request", "true"),
        ("docs/unrelated.md", "pull_request", "false"),
        ("docs/unrelated.md", "push", "true"),
    ],
)
def test_detect_step_runs_the_style_check_exactly_for_web_app_changes(
    style_job: dict, tmp_path, changed_path: str, event_name: str, expected_run: str
) -> None:
    # covers: BP-1400b-1
    """Web-app PR change: lint. Other PR change: pass without linting. Push to main: lint."""
    repo = ci.make_pr_repo(tmp_path, changed_path)
    base_ref = "main" if event_name == "pull_request" else ""
    completed, outputs = ci.run_detect_step(
        ci.required_detect_step(style_job), repo, event_name=event_name, base_ref=base_ref
    )
    assert completed.returncode == 0, completed.stderr
    assert outputs.get("run") == expected_run
