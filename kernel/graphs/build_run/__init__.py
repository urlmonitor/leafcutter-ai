"""
MODULE: kernel.graphs.build_run
GOAL: The AC-driven build route: one approved requirement built as a LangGraph run in which
    code decides and checks and only the authoring steps call a model.
BUSINESS CONTEXT: DK-900b-1 / DK-900b-1-ii. `leafcutter run build-feature <AC-id>`.
ARCHITECTURE: kernel.graphs.routes imports BuildRequest and start_build_run from here.
"""

from __future__ import annotations

from kernel.graphs.build_run.api import (
    continue_build_run,
    read_build_state,
    resume_build_run,
    start_build_run,
)
from kernel.graphs.build_run.request import (
    BuildOutcome,
    BuildRefused,
    BuildRequest,
    DecisionRefused,
    PendingGate,
)

__all__ = [
    "BuildOutcome", "BuildRefused", "BuildRequest", "DecisionRefused", "PendingGate",
    "continue_build_run", "read_build_state", "resume_build_run", "start_build_run",
]

# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: New package. (#DK-900b-1)
# ====================================================================
