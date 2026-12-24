"""
MODULE: scripts/evals/test_breaker_eval/__init__.py
GOAL: The assertion kinds and the dispatch input of the test-breaker eval set (TQ-500g-1-xxxvii).
BUSINESS CONTEXT: scripts/evals/ is at its folder file limit, so what only this agent's set uses
    lives in this sub-package instead of in sibling modules. test-breaker's output is a reply file
    or an inline reply, so its kinds read those, the changed files and the recorded transcript.
ARCHITECTURE: ``kinds`` holds the six assertion kinds (``KINDS``, spread into
    produced_tests_scoring.KINDS); ``dispatch`` builds the live input of a row.
    ``produced_tests_mode`` reaches ``build_dispatch_input`` through the agent's ``input_builder``
    config key.
"""

from __future__ import annotations

from test_breaker_eval.dispatch import build_dispatch_input
from test_breaker_eval.kinds import KINDS

__all__ = ["KINDS", "build_dispatch_input"]


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 09:07 [python-coder]: Sub-package for test-breaker's kinds and input builder, because scripts/evals/ is at its folder file limit. (#TICKETLESS reason=fast-lane-build-TQ-500g-1-xxxvii)
