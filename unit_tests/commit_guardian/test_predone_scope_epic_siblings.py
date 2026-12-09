"""
MODULE: test_predone_scope_epic_siblings
GOAL: Verify BP-1100e-4 -- check-predone-scope judges a done ticket inside an
    epic folder on its own share of the epic branch: a changed source file that
    a sibling ticket of the same epic declares in files_touched is accounted
    for, and a file no ticket of the epic declares is still refused.
BUSINESS CONTEXT: Every ticket of an epic shares one branch, and the hook
    compares each done ticket against the WHOLE branch diff (origin/main...HEAD).
    Observed 2026-10-07 (TICKET-20261007-PredoneScopeIsPerTicketOnEpicBranches),
    2026-10-14 (KI-CG-20261014-predone-scope-unions-only-staged-tickets) and
    2026-12-09 on a 39-ticket consumer epic: ticket N had to list every earlier
    sibling's files under out_of_scope, hundreds of lines by the end, or the drive
    halted at each close.
ARCHITECTURE: Each test builds a real temporary git repository with an
    origin/main ref, a branch carrying the source changes, an epic folder of two
    tickets written with column-0 block lists (how the ticket store serialises
    them), and a strict files_touched_reconciliation config. The hook SCRIPT is
    run as a subprocess from the repository root -- the production entry point,
    reading the real index and branch diff. A subprocess also gives every test a
    fresh _FS_CASE_INSENSITIVE cache. Paths are lowercase so case-folding cannot
    matter.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK_PATH = (
    REPO_ROOT / "templates" / "scripts" / "commit_guardian" / "hooks"
    / "check_files_touched_reconciliation.py"
)
EPIC = "tickets/00_inbox/epics/EPIC-Demo"


def _ticket(status: str, files_touched: list[str], out_of_scope: list[str] | None = None) -> str:
    """Render a ticket whose list fields use column-0 block serialization."""
    lines = ["---", "title: demo", f"status: {status}", "files_touched:"]
    lines += [f"- {p}" for p in files_touched]
    if out_of_scope:
        lines += ["out_of_scope:"] + [f"- {p}" for p in out_of_scope]
    return "\n".join([*lines, "---", "", "# Ticket", ""])


class _EpicRepo(unittest.TestCase):
    """A temporary repository on a branch off origin/main, with a strict config."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._git("init", "-q", "-b", "main")
        self._git("config", "user.email", "test@example.invalid")
        self._git("config", "user.name", "test")
        config = {"files_touched_reconciliation": {"enabled": True, "strict": True}}
        self._write("scripts/commit_guardian/commit_guardian.json", json.dumps(config))
        self._write("README.md", "base\n")
        self._commit("base")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")
        self._git("checkout", "-q", "-b", "epic/demo")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True)

    def _write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _commit(self, message: str) -> None:
        self._git("add", "-A")
        self._git("commit", "-q", "-m", message)

    def _branch_changes(self, *sources: str) -> None:
        for rel in sources:
            self._write(rel, "x = 1\n")
        self._commit("work")

    def _run_hook(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(HOOK_PATH)], cwd=self.root, capture_output=True, text=True
        )

    def _stage_done(self, rel: str, files_touched: list[str]) -> None:
        self._write(rel, _ticket("done", files_touched))
        self._git("add", rel)


class TestEpicSiblingScope(_EpicRepo):
    """BP-1100e-4: siblings' files_touched count, nothing else does."""

    def setUp(self) -> None:
        super().setUp()
        self._write(f"{EPIC}/01_first.md", _ticket("in_progress", ["src/first.py"]))
        self._write(f"{EPIC}/02_second.md", _ticket("in_progress", ["src/second.py"]))
        self._commit("tickets")

    def test_sibling_declared_file_is_not_undeclared_for_done_ticket(self) -> None:
        # covers: BP-1100e-4
        self._branch_changes("src/first.py", "src/second.py")
        self._stage_done(f"{EPIC}/01_first.md", ["src/first.py"])

        result = self._run_hook()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("src/second.py", result.stdout)

    def test_sibling_in_done_subfolder_also_counts(self) -> None:
        # covers: BP-1100e-4
        self._git("rm", "-q", f"{EPIC}/02_second.md")
        self._write(f"{EPIC}/done/02_second.md", _ticket("done", ["src/second.py"]))
        self._commit("move")
        self._branch_changes("src/first.py", "src/second.py")
        self._stage_done(f"{EPIC}/01_first.md", ["src/first.py"])

        result = self._run_hook()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_file_no_epic_ticket_declares_still_blocks(self) -> None:
        # covers: BP-1100e-4
        self._branch_changes("src/first.py", "src/second.py", "src/stray.py")
        self._stage_done(f"{EPIC}/01_first.md", ["src/first.py"])

        result = self._run_hook()

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("src/stray.py", result.stdout)
        self.assertNotIn("src/second.py", result.stdout)

    def test_sibling_out_of_scope_does_not_cover_a_file(self) -> None:
        # covers: BP-1100e-4
        self._write(
            f"{EPIC}/02_second.md",
            _ticket("in_progress", ["src/second.py"], out_of_scope=["src/stray.py"]),
        )
        self._commit("disclaim")
        self._branch_changes("src/first.py", "src/second.py", "src/stray.py")
        self._stage_done(f"{EPIC}/01_first.md", ["src/first.py"])

        result = self._run_hook()

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("src/stray.py", result.stdout)


class TestSingleTicketBranchUnchanged(_EpicRepo):
    """BP-1100e-4: outside an epic folder, other tickets are not siblings."""

    def test_single_ticket_branch_is_unchanged(self) -> None:
        # covers: BP-1100e-4
        self._write("tickets/00_inbox/TICKET-20261007-Other.md", _ticket("todo", ["src/second.py"]))
        self._commit("other ticket")
        self._branch_changes("src/first.py", "src/second.py")
        self._stage_done("tickets/00_inbox/TICKET-20261007-Single.md", ["src/first.py"])

        result = self._run_hook()

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("src/second.py", result.stdout)


if __name__ == "__main__":
    unittest.main()
