"""
MODULE: unit_tests/commit_guardian/test_ge_133a_2.py
COVERS: GE-133a-2 -- a set-aside folder is reported as set aside with its
    stated ground and counted apart from the judged ones, so a run that judged
    nothing never reads as a clean run.

Every test drives a real ``git commit`` (or the deployed check through its real
runner) in a scratch repository, reusing the GE-133a-1 harness. The wording of
the report is the implementer's, so the assertions read the figures and the
names through tolerant patterns, never one exact sentence.
"""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.suite_performance._shared_layout_producer import get_or_produce_shared_layout  # noqa: E402
import _ge_133a_1_harness as h  # noqa: E402

DECLARED = [{"path": f"{h.STORE}/", "ground": h.GROUND}]
STORE_A = h.STORE_FOLDER
STORE_B = f"{h.STORE}/guardrail-engine/GE-133-directories-stay-findable"
STORE_C = f"{h.STORE}/product-owner/PO-100-third-family"
JUDGED = ["scripts/tools", "unit_tests/tools", "docs/guides"]

_JUDGED_NUM = [re.compile(r"(\d+)\s+folders?\s+(?:were\s+|was\s+)?judged", re.I),
               re.compile(r"judged[^0-9\n]{0,12}(\d+)", re.I)]
_ASIDE_NUM = [re.compile(r"(\d+)\s+folders?\s+(?:were\s+|was\s+)?set[ -]aside", re.I),
              re.compile(r"set[ -]aside[^0-9\n]{0,12}(\d+)", re.I)]


def figure(patterns, out: str):
    for p in patterns:
        m = p.search(out)
        if m:
            return int(m.group(1))
    return None


def named_with_ground(out: str, folder: str) -> bool:
    """The folder and the ground appear together (same line or the next two)."""
    lines = out.replace("\\", "/").splitlines()
    for i, line in enumerate(lines):
        if folder in line and h.GROUND in "\n".join(lines[i:i + 3]):
            return True
    return False


def in_judged_reports(out: str, folder: str) -> list[str]:
    """Lines that report *folder* as within the limit or already over it."""
    bad = []
    for line in out.replace("\\", "/").splitlines():
        if folder in line and (re.search(r"\(\d+ files\)", line) or "PRE-EXISTING DENSITY" in line
                               or "FOLDER TOO DENSE" in line):
            bad.append(line)
    return bad


@pytest.mark.shared_layout_reader
@pytest.mark.usefixtures("shared_reference_layout")
class _Case(unittest.TestCase):
    def scratch(self) -> h.Scratch:
        tmp = tempfile.TemporaryDirectory(prefix="ge133a2_")
        self.addCleanup(tmp.cleanup)
        return h.Scratch(get_or_produce_shared_layout(), Path(tmp.name))

    def mixed(self, with_third: bool) -> h.Scratch:
        """2 store folders (18->19, 29->30) + 3 judged folders (<=15 after)."""
        s = self.scratch()
        s.set_declaration(DECLARED)
        base = {STORE_A: 18, STORE_B: 29, **{f: 10 for f in JUDGED}}
        if with_third:
            base[STORE_C] = 5
        s.parent_revision(base)
        for f in (STORE_A, STORE_B, *JUDGED, *([STORE_C] if with_third else [])):
            s.write(f, "added", 1)
        return s


class TestGe133a2(_Case):
    def test_set_aside_folders_reported_with_ground_and_counted_apart(self) -> None:
        # covers: GE-133a-2
        # angle: criterion
        """Arm 1: 3 judged, 2 set aside, both store folders named with the
        declared ground, neither listed as within the limit or already over."""
        s = self.mixed(with_third=False)
        code, out = s.commit()
        self.assertEqual(0, code, msg=out)
        self.assertEqual(3, figure(_JUDGED_NUM, out), msg=out)
        self.assertEqual(2, figure(_ASIDE_NUM, out), msg=out)
        for f in (STORE_A, STORE_B):
            self.assertTrue(named_with_ground(out, f), msg=f"{f} not named with ground:\n{out}")
            self.assertEqual([], in_judged_reports(out, f), msg=out)
        for f in JUDGED:
            self.assertIn(f, out.replace("\\", "/"))

    def test_set_aside_count_moves_with_its_population(self) -> None:
        # covers: GE-133a-2
        # angle: discrimination
        """Arm 2: a third store folder moves set aside to 3; judged stays 3.
        Catches printing the counts of the first arm as literals."""
        s = self.mixed(with_third=True)
        code, out = s.commit()
        self.assertEqual(0, code, msg=out)
        self.assertEqual(3, figure(_JUDGED_NUM, out), msg=out)
        self.assertEqual(3, figure(_ASIDE_NUM, out), msg=out)
        self.assertTrue(named_with_ground(out, STORE_C), msg=out)
        self.assertEqual([], in_judged_reports(out, STORE_C), msg=out)

    def test_store_only_commit_reports_zero_judged_and_no_clean_line(self) -> None:
        # covers: GE-133a-2
        # angle: discrimination
        """Arm 3: only store folders staged. Commit completes, 0 judged, each
        store folder named as set aside, no all-within-limits pass line."""
        s = self.scratch()
        s.set_declaration(DECLARED)
        s.parent_revision({STORE_A: 18, STORE_B: 29})
        s.write(STORE_A, "added", 1)
        s.write(STORE_B, "added", 1)
        code, out = s.commit()
        self.assertEqual(0, code, msg=out)
        self.assertEqual(0, figure(_JUDGED_NUM, out), msg=out)
        self.assertEqual(2, figure(_ASIDE_NUM, out), msg=out)
        for f in (STORE_A, STORE_B):
            self.assertTrue(named_with_ground(out, f), msg=out)
            self.assertEqual([], in_judged_reports(out, f), msg=out)
        self.assertNotIn("within limit", out.lower(), msg=out)
        self.assertNotIn("PASSED", out, msg=out)

    def test_ge_133a_2_reachable_from_entry_point(self) -> None:
        # covers: GE-133a-2
        # angle: reachability
        """Entry point: the deployed check_folder_density.py through its real
        runner (run_hook.py) as a subprocess, one judged and one set-aside
        folder; the figures and the ground come out of that run."""
        s = self.scratch()
        s.set_declaration(DECLARED)
        s.parent_revision({STORE_A: 18, JUDGED[0]: 10})
        s.write(STORE_A, "added", 1)
        s.write(JUDGED[0], "added", 1)
        code, out = s.run_check_directly()
        self.assertEqual(0, code, msg=out)
        self.assertEqual(1, figure(_JUDGED_NUM, out), msg=out)
        self.assertEqual(1, figure(_ASIDE_NUM, out), msg=out)
        self.assertTrue(named_with_ground(out, STORE_A), msg=out)


if __name__ == "__main__":
    unittest.main()
