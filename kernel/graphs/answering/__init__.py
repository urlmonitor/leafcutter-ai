"""
MODULE: kernel.graphs.answering
GOAL: The answer, submit and cancel commands of the run command.
BUSINESS CONTEXT: DK-900f-1 / ADR-085 sections 2 and 3.
ARCHITECTURE: `commands` parses argv, `dialogue` talks with the person, `operations` checks and
    writes, `waiting` reads the open questions, `continuation` is the worker's side. Nothing is
    imported here: the worker loads `continuation` alone.
"""

# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: A subfolder, because kernel/graphs is full. (#DK-900f-1)
# ====================================================================
