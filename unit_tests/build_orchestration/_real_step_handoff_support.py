"""
MODULE: unit_tests/build_orchestration/_real_step_handoff_support.py
COVERS: BO-4500a-4-ix and GE-127f-3 (shared fixture -- carries no tests of its own)

GOAL: One scratch repository in which the REAL shared commit step
    (templates/scripts/commit_changes.py) runs a REAL `git commit` through
    pre-commit with the REAL check-file-size and check-complexity hooks, so a
    test reads the step's own answer -- status, hook name and handoff -- for a
    refusal, and nothing about the handoff is called by hand.

WHAT IS REAL AND WHERE IT COMES FROM.
    - The checks: templates/scripts/commit_guardian/ copied whole to
      scripts/commit_guardian/ (the deployed shape, with its real
      commit_guardian.json limits and remedy_handoff.py beside them).
    - The declarations: templates/scripts/precommit-autofix.json copied to
      scripts/precommit-autofix.json, the package-seed location the shared
      loader reads; there is no local table, so the seed is what is in force.
    - The pre-commit config: each hook's id, display name and entry are read
      from the real hooks_manifest, so the display name differs from the id
      exactly as it does in an install.

DECISION HISTORY
- 2026-11-17 [BO-4500a-4-ix / GE-127f-3]: Initial authoring.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _commit_step_support import StepScenario  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
GUARDIAN_SRC = REPO_ROOT / "templates" / "scripts" / "commit_guardian"
SEED = REPO_ROOT / "templates" / "scripts" / "precommit-autofix.json"
HOOK_IDS = ("check-file-size", "check-complexity")
SPECIALIST = "restructuring-specialist"


def manifest_hook(hook_id: str) -> dict:
    """Return the real hooks_manifest entry for *hook_id*."""
    manifest = json.loads((GUARDIAN_SRC / "commit_guardian.json").read_text(encoding="utf-8"))
    for hook in manifest["hooks_manifest"]["hooks"]:
        if hook["id"] == hook_id:
            return hook
    message = f"{hook_id} is not in the real hooks_manifest"
    raise AssertionError(message)


def precommit_config(hook_ids: tuple[str, ...] = HOOK_IDS) -> str:
    """A .pre-commit-config.yaml carrying the real id, name and entry of each hook."""
    lines = ["repos:", "  - repo: local", "    hooks:"]
    for hook_id in hook_ids:
        hook = manifest_hook(hook_id)
        entry = hook["entry"].replace("{{config.output_root}}/", "")
        lines += [
            f"      - id: {hook['id']}",
            f"        name: {json.dumps(hook['name'], ensure_ascii=False)}",
            f"        entry: {entry}",
            "        language: system",
            "        pass_filenames: false",
            "        always_run: true",
            "        verbose: true",
        ]
    return "\n".join(lines) + "\n"


def assignments(n_lines: int, tag: str) -> str:
    """*n_lines* one-statement assignments: every line measured, no function."""
    return "\n".join(f"{tag}_{i:06d} = {i}" for i in range(n_lines)) + "\n"


def replace_leading(base: str, remove: int, insert: int, tag: str) -> str:
    """Replace the first *remove* lines of *base* by *insert* fresh assignments."""
    lines = base.splitlines()
    lines[:remove] = assignments(insert, tag).splitlines()
    return "\n".join(lines) + "\n"


def branchy_function(branches: int) -> str:
    """One function whose complexity grows with *branches* (one `if` each)."""
    body = "".join(f"    if x == {i}:\n        return {i}\n" for i in range(branches))
    return f"def branchy(x):\n{body}    return -1\n"


class RealStep:
    """A scratch repository wired to the real hooks, driven through the real step."""

    def __init__(self, case: unittest.TestCase, baseline: dict[str, str]) -> None:
        self.scenario = StepScenario(case)
        repo = self.scenario.repo
        shutil.copytree(GUARDIAN_SRC, repo / "scripts" / "commit_guardian", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(SEED, repo / "scripts" / "precommit-autofix.json")
        (repo / ".pre-commit-config.yaml").write_text(precommit_config(), encoding="utf-8")
        # The oversized baseline enters HEAD before any hook exists to guard it.
        self.scenario.seed_and_commit(baseline)
        installed = subprocess.run(
            ["pre-commit", "install", "-f"], cwd=repo, env=self.scenario.env,
            capture_output=True, text=True, timeout=120, check=False,
        )
        if installed.returncode != 0:
            case.fail(f"pre-commit install failed: {installed.stdout}{installed.stderr}")

    def commit(self, files: dict[str, str]) -> dict:
        """Write *files* and hand exactly those paths to the real step; return its answer."""
        for rel, text in files.items():
            self.scenario.write(rel, text)
        return self.scenario.run_step(list(files))
