"""
MODULE: unit_tests/commit_guardian/test_bo_2500b_1_iv_parent_ticket_closes.py
GOAL: Verify BO-2500b-1-iv -- check-ticket-ac-status-parity accepts a done
    ticket whose source AC is work_status: in_progress ONLY because the AC is a
    composite waiting on unfinished covered_by children, and keeps refusing every
    other done-ticket / not-done-AC mismatch.
BUSINESS CONTEXT: Observed 2026-12-09 on a 39-ticket consumer epic. mark_ac_done.py
    correctly leaves a parent AC at in_progress while it has unfinished children
    ("unfinished children: EXP-200f-1-i"), and the children are built AFTER the
    parent because they depend on it. The parity hook then refused every parent
    ticket (about 10 of 39) at the moment its own work was finished, so the epic
    drive halted at each one until a human hand-edited ticket records.
ARCHITECTURE: Drives the real check_ticket_ac_parity entry point over on-disk AC
    YAML and ticket files written with yaml.safe_dump, plus a real covers-tagged
    test tree, and one subprocess run of the hook script inside a real temporary
    git repository (the production entry point, reading the git index). The
    composite judgement is the shared _done_proof_composite classifier, so no
    fake of it is used: the refusal cases are what keep the acceptance honest --
    a hook that simply stopped reading in_progress would pass the first test and
    fail the rest.
"""

from __future__ import annotations

import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from typing import Any

import yaml

_REPO_ROOT = Path(__file__).resolve().parents[2]
_HOOK_SCRIPT = (
    _REPO_ROOT / "templates" / "scripts" / "commit_guardian" / "check_ticket_ac_status_parity.py"
)


def _load_hook() -> Any:
    """Load the parity hook from the template source tree.

    Returns:
        The executed hook module (typed ``Any``: its surface is defined by the file).
    """
    cg_dir = str(_HOOK_SCRIPT.parent)
    if cg_dir not in sys.path:
        sys.path.insert(0, cg_dir)
    spec = importlib.util.spec_from_file_location("parity_hook_bo_2500b_1_iv", _HOOK_SCRIPT)
    if spec is None or spec.loader is None:
        msg = f"cannot load {_HOOK_SCRIPT}"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_ac(root: Path, ac_id: str, work_status: str, covered_by: list[str]) -> None:
    """Write one active AC record under ``root/docs/acceptance-criteria/demo/``."""
    ac_dir = root / "docs" / "acceptance-criteria" / "demo"
    ac_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "id": ac_id,
        "title": f"Demo {ac_id}",
        "status": "active",
        "work_status": work_status,
        "covered_by": covered_by,
    }
    (ac_dir / f"{ac_id}.yaml").write_text(yaml.safe_dump(record), encoding="utf-8")


def _write_done_ticket(root: Path, name: str, source_ac: str) -> Path:
    """Write a status: done ticket naming *source_ac* under ``root/tickets/``."""
    ticket_dir = root / "tickets" / "00_inbox"
    ticket_dir.mkdir(parents=True, exist_ok=True)
    path = ticket_dir / name
    front = yaml.safe_dump({"title": name, "status": "done", "source_ac": source_ac})
    path.write_text(f"---\n{front}---\n\n# Body\n", encoding="utf-8")
    return path


def _write_covers(root: Path, ac_ids: list[str]) -> None:
    """Write a test file carrying a covers tag for each id in *ac_ids*."""
    test_dir = root / "unit_tests"
    test_dir.mkdir(parents=True, exist_ok=True)
    # The tag is assembled so this file's own source carries no covers tag for "{ac}".
    lines = [f"def test_{i}():\n    {'#'} covers: {ac}\n    assert True\n" for i, ac in enumerate(ac_ids)]
    (test_dir / "test_demo.py").write_text("\n".join(lines), encoding="utf-8")


class TestParentTicketClosesWhileChildrenAreUnfinished(unittest.TestCase):
    """BO-2500b-1-iv: in_progress is accepted only for a composite's unfinished children."""

    def setUp(self) -> None:
        self.hook = _load_hook()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ac_root = self.root / "docs" / "acceptance-criteria"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _check(self, ticket: Path) -> tuple[list[dict], str]:
        buf = io.StringIO()
        with redirect_stderr(buf):
            violations = self.hook.check_ticket_ac_parity(
                [ticket], ac_root=self.ac_root, test_root=self.root
            )
        return violations, buf.getvalue()

    def test_done_parent_ticket_with_unfinished_child_is_accepted(self) -> None:
        """The defect: parent's own work is done, its child is not built yet."""
        # covers: BO-2500b-1-iv
        _write_ac(self.root, "DEMO-200f-1", "in_progress", ["DEMO-200f-1-i"])
        _write_ac(self.root, "DEMO-200f-1-i", "todo", [])
        ticket = _write_done_ticket(self.root, "01_TICKET-parent.md", "DEMO-200f-1")

        violations, stderr = self._check(ticket)

        self.assertEqual(violations, [], f"parent ticket refused: {violations}")
        self.assertIn("DEMO-200f-1-i", stderr, "acceptance must name the unfinished child")

    def test_in_progress_composite_whose_children_are_all_proven_is_refused(self) -> None:
        """Nothing is unfinished, so in_progress is a stale record, not a wait."""
        # covers: BO-2500b-1-iv
        _write_ac(self.root, "DEMO-200f-1", "in_progress", ["DEMO-200f-1-i"])
        _write_ac(self.root, "DEMO-200f-1-i", "done", [])
        _write_covers(self.root, ["DEMO-200f-1-i"])
        ticket = _write_done_ticket(self.root, "01_TICKET-parent.md", "DEMO-200f-1")

        violations, _ = self._check(ticket)

        self.assertEqual([v["source_ac"] for v in violations], ["DEMO-200f-1"])

    def test_in_progress_leaf_is_still_refused(self) -> None:
        """A leaf (covered_by holds only a test path) has no children to wait on."""
        # covers: BO-2500b-1-iv
        _write_ac(self.root, "DEMO-300a", "in_progress", ["unit_tests/test_demo.py"])
        ticket = _write_done_ticket(self.root, "02_TICKET-leaf.md", "DEMO-300a")

        violations, _ = self._check(ticket)

        self.assertEqual([v["work_status"] for v in violations], ["in_progress"])

    def test_todo_composite_with_unfinished_child_is_still_refused(self) -> None:
        """todo means mark_ac_done never ran for the parent: its own close is missing."""
        # covers: BO-2500b-1-iv
        _write_ac(self.root, "DEMO-200f-2", "todo", ["DEMO-200f-2-i"])
        _write_ac(self.root, "DEMO-200f-2-i", "todo", [])
        ticket = _write_done_ticket(self.root, "03_TICKET-todo-parent.md", "DEMO-200f-2")

        violations, _ = self._check(ticket)

        self.assertEqual([v["work_status"] for v in violations], ["todo"])


class TestHookEntryPointInARealRepository(unittest.TestCase):
    """BO-2500b-1-iv through the production entry point: the script reading the git index."""

    def _git(self, root: Path, *args: str) -> None:
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True)

    def test_staged_parent_ticket_commits_and_stale_parent_is_blocked(self) -> None:
        # covers: BO-2500b-1-iv
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._git(root, "init", "-q")
            _write_ac(root, "DEMO-400b-1", "in_progress", ["DEMO-400b-1-i"])
            _write_ac(root, "DEMO-400b-1-i", "todo", [])
            _write_ac(root, "DEMO-400b-2", "in_progress", [])
            _write_done_ticket(root, "01_TICKET-parent.md", "DEMO-400b-1")
            self._git(root, "add", "tickets/00_inbox/01_TICKET-parent.md")

            ok = subprocess.run(
                [sys.executable, str(_HOOK_SCRIPT)], cwd=root, capture_output=True, text=True
            )
            self.assertEqual(ok.returncode, 0, ok.stderr)

            _write_done_ticket(root, "02_TICKET-stale.md", "DEMO-400b-2")
            self._git(root, "add", "tickets/00_inbox/02_TICKET-stale.md")
            blocked = subprocess.run(
                [sys.executable, str(_HOOK_SCRIPT)], cwd=root, capture_output=True, text=True
            )
            self.assertEqual(blocked.returncode, 1, blocked.stderr)
            self.assertIn("DEMO-400b-2", blocked.stderr)
            self.assertNotIn("source_ac:  DEMO-400b-1\n", blocked.stderr)


if __name__ == "__main__":
    unittest.main()
