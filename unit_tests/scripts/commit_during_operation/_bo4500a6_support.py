"""
MODULE: unit_tests/scripts/commit_during_operation/_bo4500a6_support.py
GOAL: Scratch repositories with a REAL merge, cherry-pick or revert in progress,
      for the BO-4500a-6 tests of the shared commit step
      (templates/scripts/commit_changes.py).

Every operation is started by real git and every observation is read back from
git or from disk. Nothing here mocks git or the step. Git output that carries
paths is read NUL-separated and decoded as UTF-8, so names with spaces and
non-ASCII letters come back exactly.
"""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

from unit_tests.build_orchestration._bo4500a3_support import install_checks, run_count
from unit_tests.build_orchestration._commit_step_support import StepScenario

__all__ = ["OperationScenario", "install_checks", "run_count", "merge_of_main", "clean_merge"]


class OperationScenario(StepScenario):
    """A scratch repository on feature/x that can hold an operation in progress."""

    def __init__(self, case: unittest.TestCase) -> None:
        super().__init__(case)
        self.git("config", "core.autocrlf", "false")

    def git_raw(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        """Run git without judging the exit code (a conflicting merge exits 1)."""
        return subprocess.run(
            ["git", *args], cwd=cwd or self.repo, env=self.env, capture_output=True,
            text=True, encoding="utf-8", errors="replace", check=False,
        )

    def commit_all(self, message: str, *extra: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, *extra)
        return self.head()

    def rev(self, name: str, cwd: Path | None = None) -> str:
        return self.git_raw("rev-parse", "--verify", "-q", name, cwd=cwd).stdout.strip()

    def git_file(self, name: str, cwd: Path | None = None) -> Path:
        base = cwd or self.repo
        return base / self.git_raw("rev-parse", "--git-path", name, cwd=base).stdout.strip()

    def parents(self) -> list[str]:
        return self.git("rev-list", "--parents", "-n", "1", "HEAD").split()[1:]

    def tree(self, ref: str = "HEAD") -> dict[str, str]:
        """path -> '<mode> <blob>' for every file in *ref*."""
        out = self.git_raw("ls-tree", "-r", "-z", ref).stdout
        entries: dict[str, str] = {}
        for record in filter(None, out.split("\0")):
            meta, path = record.split("\t", 1)
            mode, _kind, blob = meta.split()
            entries[path] = f"{mode} {blob}"
        return entries

    def index_lines(self, cwd: Path | None = None) -> list[str]:
        """Every `git ls-files -s` record (mode, blob, stage, path)."""
        return [r for r in self.git_raw("ls-files", "-s", "-z", cwd=cwd).stdout.split("\0") if r]

    def lines_for(self, *paths: str) -> list[str]:
        return [r for r in self.index_lines() if r.split("\t", 1)[1] in paths]

    def work_files(self) -> dict[str, bytes]:
        return {
            p.relative_to(self.repo).as_posix(): p.read_bytes()
            for p in self.repo.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(self.repo).parts
        }

    def start_main(self, files: dict[str, str]) -> None:
        """Commit *files* as the baseline on feature/x and branch main off it."""
        self.seed_and_commit(files)
        self.git("branch", "main")

    def merge_main(self) -> None:
        """Merge main without committing; give feature/x its own commit first."""
        self.write("feature_only.txt", "work of feature/x\n")
        self.commit_all("work on feature/x")
        self.git_raw("merge", "--no-commit", "--no-ff", "main")
        self.case.assertTrue(self.git_file("MERGE_HEAD").is_file(), "fixture: no merge in progress")


def merge_of_main(case: unittest.TestCase, resolve: bool = True, edit_shared: bool = True) -> OperationScenario:
    """main adds new.py, edits shared.py and both.py; both.py conflicts with feature/x.

    With *resolve* the person has resolved both.py and marked it resolved.
    """
    sc = OperationScenario(case)
    sc.start_main({"shared.py": "shared = 1\n", "both.py": "both = 1\n", "notes.md": "notes\n"})
    sc.git("checkout", "-q", "main")
    sc.write("new.py", "new = 1\n")
    if edit_shared:
        sc.write("shared.py", "shared = 2\n")
    sc.write("both.py", "both = 'main'\n")
    sc.commit_all("main moves on")
    sc.git("checkout", "-q", "feature/x")
    sc.write("both.py", "both = 'feature'\n")
    sc.merge_main()
    if resolve:
        sc.write("both.py", "both = 'resolved'\n")
        sc.git("add", "both.py")
    return sc


def clean_merge(case: unittest.TestCase, base: dict[str, str], change) -> OperationScenario:
    """A conflict-free merge of main in progress; *change(sc)* makes main's edits."""
    sc = OperationScenario(case)
    sc.start_main(base)
    sc.git("checkout", "-q", "main")
    change(sc)
    sc.commit_all("main moves on")
    sc.git("checkout", "-q", "feature/x")
    sc.merge_main()
    return sc
