"""
MODULE: unit_tests/build_orchestration/test_bo_4500a_4_ix_handoff_hook_id.py
COVERS: BO-4500a-4-ix -- "A refused check's handoff is looked up by the check's hook id,
    not by the display name pre-commit prints"

GOAL: The REAL shared commit step runs a REAL `git commit` through pre-commit with the
    real check-file-size and check-complexity hooks, whose display names differ from
    their ids exactly as in an install. Each test reads the step's own answer.

RED BEFORE THE FIX: commit_changes._handoff was given the display name (e.g.
    "Check Complexity (GE-131a-2 — per-function complexity ratchet)") as --hook-id;
    remedy_handoff.py found no gating hook by that name, so every answer carried
    handoff None, check-complexity's included.

DECISION HISTORY
- 2026-11-17 [BO-4500a-4-ix]: Initial authoring.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _real_step_handoff_support as S  # noqa: E402


class TestHandoffIsLookedUpByHookId(unittest.TestCase):
    def test_bo_4500a_4_ix_a_complexity_refusal_through_the_real_step_carries_its_handoff(self):
        # covers: BO-4500a-4-ix
        # angle: criterion
        # must_catch: the display name passed to remedy_handoff.py as the hook id
        """A new function over the complexity ceiling, committed through the real step:
        the answer is hook_failed naming the check by its display name, and it carries
        the handoff the check-complexity declaration names -- the restructuring
        specialist, the complexity-reduction skill and the refused function."""
        step = S.RealStep(self, {"keep.py": "x = 1\n"})
        answer = step.commit({"branchy.py": S.branchy_function(20)})
        self.assertEqual("hook_failed", answer["status"], msg=answer)
        self.assertEqual(S.manifest_hook("check-complexity")["name"], answer["hook_name"], msg=answer)
        handoff = answer.get("handoff")
        self.assertIsNotNone(handoff, msg=f"no handoff was built: {answer.get('hook_output', '')[-1500:]}")
        self.assertEqual(S.SPECIALIST, handoff["handoff_target"])
        self.assertEqual("check-complexity", handoff["remedy"]["hook_id"])
        self.assertEqual(["complexity-reduction"], handoff["remedy"]["skills"])
        self.assertEqual([("branchy.py", "branchy")], [(d["path"], d["function"]) for d in handoff["remedy"]["demand"]])
        self.assertEqual(handoff["remedy"], answer["remedy"])

    def test_bo_4500a_4_ix_the_file_size_handoff_is_keyed_by_its_hook_id_not_its_display_name(self):
        # covers: BO-4500a-4-ix
        # angle: discrimination
        # must_catch: a lookup that matches only when a check's display name equals its id
        """A second check whose display name differs from its id: a file-size demand of
        50 measured lines on a 2,677-line file. The answer keeps the display name in
        hook_name while its handoff names the check by its id."""
        base = S.assignments(2677, "v")
        step = S.RealStep(self, {"big.py": base})
        answer = step.commit({"big.py": S.replace_leading(base, 50, 50, "w")})
        self.assertEqual("hook_failed", answer["status"], msg=answer)
        self.assertEqual(S.manifest_hook("check-file-size")["name"], answer["hook_name"])
        self.assertNotEqual("check-file-size", answer["hook_name"])
        handoff = answer.get("handoff")
        self.assertIsNotNone(handoff, msg=f"no handoff was built: {answer.get('hook_output', '')[-1500:]}")
        self.assertEqual("check-file-size", handoff["remedy"]["hook_id"])


if __name__ == "__main__":
    unittest.main()
