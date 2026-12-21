"""
MODULE: kernel.standalone_agent
GOAL: Run exactly one installed specialist (business-analyst) directly from a validated
    assignment, with curated context only — no scheduler, no LangGraph service, no context
    preparation or retrieval, and no live model adapter in this offline slice.
BUSINESS CONTEXT: ADR-083 Decision 1 (scheduler-free single-capability path) and Decision 4
    (neither optional context stage may block the curated-input baseline). This package is the
    first separately usable journey built on the shared kernel contracts.
ARCHITECTURE: kernel.standalone_agent.runner.run_assignment() is the Python API; kernel.standalone_agent.cli.main()
    is the installed CLI surface an external launcher calls with install_root. Both return the
    real kernel.contracts.work.CapabilityInvocation and kernel.contracts.capability.CapabilityResult.
"""

from __future__ import annotations
