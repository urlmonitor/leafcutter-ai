"""
MODULE: unit_tests/commit_guardian/_ge_133a_1_harness.py
GOAL: Shared harness for the GE-133a-1 suite. Builds a scratch git repository
    whose pre-commit hook runs the DEPLOYED folder-density check copied out of
    the shared_reference_layout (read-only: the layout is only copied FROM),
    lets a test vary folder_density.set_aside_locations in the scratch copy of
    commit_guardian.json, and drives a real ``git commit``.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

STORE = "docs/acceptance-criteria"
STORE_FOLDER = f"{STORE}/build-orchestration/BO-3800-refusal-summons-specialist"
GROUND = "Holds records that tools read and nobody navigates by hand."
_TIMEOUT = 120
_TOO_DENSE = re.compile(r"FOLDER TOO DENSE: (?P<folder>\S+?)/?\s*\n\s*Non-markdown files: (?P<n>\d+)")

REMOVE = object()

_ENV = {
    **os.environ,
    "COMMIT_AGENT_MODE": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "PYTHONIOENCODING": "utf-8",
}


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """Run real git with cwd=root and an isolated config."""
    return subprocess.run(
        ["git", *args], cwd=str(root), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=_TIMEOUT, check=check, env=_ENV,
    )


class Scratch:
    """A scratch repo with the deployed density check wired as pre-commit."""

    def __init__(self, layout: Path, base: Path) -> None:
        self.root = base / "repo"
        self.hook_dir = base / "commit_guardian"
        self.root.mkdir()
        deployed = (layout / "scripts" / "commit_guardian").resolve()
        shutil.copytree(deployed, self.hook_dir, ignore=shutil.ignore_patterns("__pycache__"))
        self.config_path = self.hook_dir / "commit_guardian.json"
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "ge133a1")
        git(self.root, "config", "commit.gpgsign", "false")
        py = Path(sys.executable).as_posix()
        run_hook = (self.hook_dir / "run_hook.py").as_posix()
        check = (self.hook_dir / "check_folder_density.py").as_posix()
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text(f'#!/bin/sh\nexec "{py}" "{run_hook}" "{check}"\n', encoding="utf-8", newline="\n")
        hook.chmod(0o755)

    def set_declaration(self, value) -> None:
        """Set folder_density.set_aside_locations; REMOVE drops the key."""
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        if value is REMOVE:
            cfg["folder_density"].pop("set_aside_locations", None)
        else:
            cfg["folder_density"]["set_aside_locations"] = value
        self.config_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    def config_bytes(self) -> bytes:
        return self.config_path.read_bytes()

    def write(self, folder: str, prefix: str, count: int) -> None:
        d = self.root / folder
        d.mkdir(parents=True, exist_ok=True)
        for i in range(count):
            (d / f"{prefix}{i:02d}.json").write_text(json.dumps({"i": i}), encoding="utf-8")

    def parent_revision(self, folders: dict[str, int]) -> None:
        """Commit *folders* (path -> countable files) with the hook bypassed."""
        for folder, n in folders.items():
            self.write(folder, "base", n)
        (self.root / "README.txt").write_text("x\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--no-verify", "-m", "parent")

    def stage(self) -> None:
        git(self.root, "add", "-A")

    def commit(self) -> tuple[int, str]:
        self.stage()
        r = git(self.root, "commit", "-q", "-m", "change", check=False)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def run_check_directly(self) -> tuple[int, str]:
        """Invoke the deployed check through run_hook.py on the staged set."""
        self.stage()
        r = subprocess.run(
            [sys.executable, str(self.hook_dir / "run_hook.py"), str(self.hook_dir / "check_folder_density.py")],
            cwd=str(self.root), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=_TIMEOUT, env=_ENV,
        )
        return r.returncode, (r.stdout or "") + (r.stderr or "")


def too_dense(output: str) -> dict[str, int]:
    """Folders the output names as FOLDER TOO DENSE, with the count it states."""
    return {m["folder"].replace("\\", "/"): int(m["n"]) for m in _TOO_DENSE.finditer(output)}
