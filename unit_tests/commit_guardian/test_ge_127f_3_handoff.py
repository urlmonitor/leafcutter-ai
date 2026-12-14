"""
MODULE: unit_tests/commit_guardian/test_ge_127f_3_handoff.py
COVERS: GE-127f-3 -- see test_ge_127f_3.py's module docstring.

GOAL: The disposition a file-size refusal states is the one the run acts on. The
    REAL shared commit step (templates/scripts/commit_changes.py) runs a REAL
    `git commit` through pre-commit with the real check-file-size hook and the real
    package-seed remedy declarations, and each test reads the step's own answer:
    a demand above the cut-off comes back with a handoff to the restructuring
    specialist carrying the file and the number of lines; a demand the author may
    clear comes back with no handoff at all.

DECISION HISTORY
- 2026-11-17 [GE-127f-3]: Initial authoring.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parent / "build_orchestration"))
import _ge_127f_3_fixture as f3  # noqa: E402
import _real_step_handoff_support as S  # noqa: E402


class TestTheRunActsOnTheStatedDisposition(unittest.TestCase):
    def setUp(self) -> None:
        self.base = S.assignments(f3.OVERSIZED, "v")
        self.step = S.RealStep(self, {"big.py": self.base})

    def test_ge_127f_3_a_demand_above_the_cut_off_is_handed_to_the_restructuring_specialist(self):
        # covers: GE-127f-3, GE-127f
        # angle: reachability
        # must_catch: the file-size declaration still naming the coder that wrote the change
        """A change to the 2,677-line file whose demand is 50 measured lines: the step's
        answer is hook_failed with a handoff to restructuring-specialist whose demand
        names big.py and 50 lines, with no skill (a size demand never asks for
        complexity-reduction)."""
        answer = self.step.commit({"big.py": S.replace_leading(self.base, 50, 50, "w")})
        self.assertEqual("hook_failed", answer["status"], msg=answer)
        handoff = answer.get("handoff")
        self.assertIsNotNone(handoff, msg=f"no handoff was built: {answer.get('hook_output', '')[-1500:]}")
        self.assertEqual(S.SPECIALIST, handoff["handoff_target"])
        self.assertEqual("engage-specialist", handoff["remedy"]["disposition"])
        self.assertEqual([], handoff["remedy"]["skills"])
        self.assertEqual([{"path": "big.py", "lines_to_remove": 50}], handoff["remedy"]["demand"])

    def test_ge_127f_3_a_demand_the_author_may_clear_brings_in_nobody(self):
        # covers: GE-127f-3
        # angle: discrimination
        # must_catch: a refusal record printed for a demand at or below the cut-off
        """A one-line replacement in the same file: the step's answer is hook_failed with
        no handoff and no remedy, and the check's own output tells the author the
        one line is theirs to take out."""
        answer = self.step.commit({"big.py": S.replace_leading(self.base, 1, 1, "w")})
        self.assertEqual("hook_failed", answer["status"], msg=answer)
        self.assertIsNone(answer.get("handoff"), msg=answer.get("handoff"))
        self.assertIsNone(answer.get("remedy"), msg=answer.get("remedy"))
        self.assertIn(f3.AUTHOR, answer.get("hook_output", ""))
        self.assertIn(f3.demand_line(1), answer.get("hook_output", ""))


if __name__ == "__main__":
    unittest.main()
