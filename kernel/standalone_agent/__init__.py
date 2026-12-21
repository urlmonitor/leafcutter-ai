"""
MODULE: kernel.standalone_agent
GOAL: Run exactly one installed specialist (business-analyst) directly from a validated
    assignment, with curated context only — no scheduler, no LangGraph service, no context
    preparation or retrieval. Live Claude Code is opt-in via --provider claude; the default
    remains the offline scripted provider.
BUSINESS CONTEXT: ADR-083 Decision 1 (scheduler-free single-capability path) and Decision 4
    (neither optional context stage may block the curated-input baseline). This package is the
    first separately usable journey built on the shared kernel contracts.
ARCHITECTURE: kernel.standalone_agent.runner.run_assignment() is the Python API; kernel.standalone_agent.cli.main()
    is the installed CLI surface an external launcher calls with install_root. Both return the
    real kernel.contracts.work.CapabilityInvocation and kernel.contracts.capability.CapabilityResult.
"""

from __future__ import annotations


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 [python-coder]: Documented that Claude Code is now an opt-in
#   live provider (kernel.standalone_agent.ba.claude), kept separate from
#   the offline scripted default. (#DK-700a-2-ii)
# ====================================================================
