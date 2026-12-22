"""Shared readers for the web-app CI gate tests (BP-1400a-1, BP-1400b-1 and their -i cases).

Every reader here parses the real on-disk ``.github/workflows/ci.yml``, never an
inline YAML literal, so the tests built on it fail the moment the workflow
drifts (real-artifact mandate, BP-1100f-2).

Besides the structural readers, ``run_detect_step`` EXECUTES the job's own
change-detection script, copied byte-for-byte out of ci.yml, in a throwaway git
repository. That is the behavioural half: it proves the scoping rule really
switches the check on for a web-app change and off for any other change, and
that a broken diff fails the job instead of reporting a misleading green.

DECISION HISTORY
- 2026-12-21 [ac/bp-1400-web-ci-gate]: Created. The two web-app jobs share one
  detect step, so its reader and runner live here rather than in each test file.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_YML_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
WEB_DIR = "leafcutter-web"
WEB_ROOT = REPO_ROOT / WEB_DIR
DETECT_STEP_ID = "changed"
GATE_CONDITION = "steps.changed.outputs.run == 'true'"


def web_bin(name: str) -> Path:
    """Path of the web app's own *name* executable from leafcutter-web/node_modules.

    Missing means ``npm ci --prefix leafcutter-web`` has not run. That FAILS the
    calling test rather than skipping it, because a skip is not proof
    (docs/how-to/prove-ac-done.md); every CI test shard installs the web toolchain.
    """
    path = WEB_ROOT / "node_modules" / ".bin" / name
    assert path.exists(), f"{path} is missing: run `npm ci --prefix {WEB_DIR}` first"
    return path


def load_jobs() -> dict:
    """Parse ci.yml and return its ``jobs`` mapping."""
    with CI_YML_PATH.open(encoding="utf-8") as handle:
        workflow = yaml.safe_load(handle) or {}
    return workflow.get("jobs") or {}


def step_runs(job: dict) -> str:
    """Join every step's ``run:`` script of *job* into one string."""
    return "\n".join(str(step.get("run", "")) for step in job.get("steps") or [])


def find_job(jobs: dict, command: str) -> tuple[str | None, dict | None]:
    """Return ``(job_id, job)`` of the first job whose steps run *command*."""
    for job_id, job in jobs.items():
        if command in step_runs(job):
            return job_id, job
    return None, None


def steps_running(job: dict, command: str) -> list[dict]:
    """Return the steps of *job* whose ``run:`` script contains *command*."""
    return [step for step in job.get("steps") or [] if command in str(step.get("run", ""))]


def detect_step(job: dict) -> dict | None:
    """Return the change-detection step (``id: changed``) of *job*, if any."""
    for step in job.get("steps") or []:
        if step.get("id") == DETECT_STEP_ID:
            return step
    return None


def required_detect_step(job: dict) -> dict:
    """Return the change-detection step of *job*; fails the calling test when absent."""
    step = detect_step(job)
    assert step is not None, "the job must have a change-detection step with id: changed"
    return step


def _git(repo: Path, *args: str) -> None:
    """Run one git command in *repo* with a per-command identity (never git config)."""
    subprocess.run(
        ["git", "-c", "user.name=ci-test", "-c", "user.email=ci-test@example.invalid", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )


def make_pr_repo(root: Path, changed_path: str, *, base_ref: str = "main") -> Path:
    """Build a repo whose ``origin/<base_ref>`` is one commit behind a change to *changed_path*."""
    repo = root / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "update-ref", f"refs/remotes/origin/{base_ref}", "HEAD")
    target = repo / changed_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("changed\n", encoding="utf-8")
    _git(repo, "add", changed_path)
    _git(repo, "commit", "-q", "-m", "change")
    return repo


def run_detect_step(
    step: dict, repo: Path, *, event_name: str, base_ref: str
) -> tuple[subprocess.CompletedProcess, dict[str, str]]:
    """Execute *step*'s ``run:`` script the way a GitHub runner does (``bash -e``).

    The step's ``env:`` values are GitHub expressions; they are replaced by the
    values the runner would substitute for *event_name* and *base_ref*. Returns
    the finished process and the key=value pairs the script wrote to
    ``$GITHUB_OUTPUT``.
    """
    output_file = repo.parent / "github_output"
    output_file.write_text("", encoding="utf-8")
    expression_values = {
        "${{ github.event_name }}": event_name,
        "${{ github.base_ref }}": base_ref,
    }
    step_env = {
        key: expression_values.get(str(value).strip(), str(value))
        for key, value in (step.get("env") or {}).items()
    }
    env = {**os.environ, **step_env, "GITHUB_OUTPUT": str(output_file)}
    completed = subprocess.run(
        ["bash", "-e", "-c", str(step["run"])],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    outputs = {}
    for line in output_file.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        outputs[key] = value
    return completed, outputs
