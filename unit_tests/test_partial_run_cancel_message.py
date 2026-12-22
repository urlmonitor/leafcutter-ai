"""
Behavioral test for buildCancelMessage()'s untracked-files warning in plan-feature.js.

Split out of test_partial_run_recovery.py (ACD-1300e-3) so that file stays within its size
ratchet; the test class is moved unchanged.

AC reference: ACD-300g-2-i
"""

from __future__ import annotations

import json
import textwrap
import unittest

from _plan_feature_e2_runner import NodeScriptError, run_isolated_e2
from test_partial_run_recovery import _PLAN_FEATURE_JS


class TestBuildCancelMessageUntrackedWarning(unittest.TestCase):
    """
    Verify that buildCancelMessage() mentions that untracked files require
    explicit removal (not just git checkout --).

    The original message only advised `git checkout -- docs/acceptance-criteria/`
    which does NOT remove untracked files. This test asserts the fix is in place.
    """

    PLAN_FEATURE_PATH = _PLAN_FEATURE_JS

    def _call_build_cancel_message(
        self, committed_acs: list, draft_acs: list, cancelled_at: str
    ) -> str:
        """Invoke buildCancelMessage() in isolation against the E2 source.

        buildCancelMessage() is a pure function; the E2 signature added the
        ``acStorePath`` and ``authoringWorktreePath`` parameters, so this helper
        passes the default store path and a null worktree path. Returns the
        string result.
        """
        driver = textwrap.dedent(f"""
            const result = buildCancelMessage(
                {json.dumps(committed_acs)},
                {json.dumps(draft_acs)},
                {json.dumps(cancelled_at)},
                'docs/acceptance-criteria',
                null
            );
            process.stdout.write(result);
        """)
        return run_isolated_e2(["buildCancelMessage"], driver, timeout=10)

    def test_cancel_message_mentions_untracked_files(self):
        """
        When buildCancelMessage() is called with draft ACs, the returned message
        MUST mention that untracked files require explicit removal (not just git checkout).

        This addresses the gap identified in the ticket: 'git checkout -- docs/acceptance-criteria/'
        will NOT remove UNTRACKED draft YAML files that were never staged.

        The message must convey that both operations (restore + explicit delete) are required.
        """
        try:
            message = self._call_build_cancel_message(
                committed_acs=[],
                draft_acs=["ACD-CANCEL-1"],
                cancelled_at="gate after product-owner",
            )
        except NodeScriptError as exc:
            self.fail(f"Node.js failed unexpectedly: {exc}")

        # Must mention "untracked" or that git checkout alone is insufficient.
        mentions_untracked = "untracked" in message.lower()
        mentions_both_steps = (
            "git checkout" in message or "git restore" in message
        ) and (
            "rm" in message or "delete" in message or "remove" in message or "explicit" in message
        )

        self.assertTrue(
            mentions_untracked or mentions_both_steps,
            msg=(
                "DEFECT: buildCancelMessage() does not warn about untracked files. "
                "The message must mention that git checkout -- alone does NOT remove "
                "untracked new AC files, and that explicit deletion is also required.\n"
                f"Got message:\n{message}"
            ),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
