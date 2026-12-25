"""
MODULE: kernel.graphs.planning
GOAL: The parts of the planning route graph (plan-feature, ADR-086 tier 1).
BUSINESS CONTEXT: DK-900d-1. Only request triage, product-truth classification and the authoring
    roles call a model; routing, checks, gates and stage saves are code.
ARCHITECTURE: kernel.graphs.plan_feature is the public entry. Only `graph` and `drive` import
    LangGraph at module level; `routing` and `request` do not.
"""

# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Created the package. (#DK-900d-1)
# ====================================================================
