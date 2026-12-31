"""
MODULE: kernel.graphs
GOAL: The graph-run command surface: list and status of the project's runs.
BUSINESS CONTEXT: DK-900e-2. Every caller reads the same runs from the runs' own records.
ARCHITECTURE: Importing this package loads no LangGraph and no model client.
"""

# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: Created the package. (#DK-900e-2)
# ====================================================================
