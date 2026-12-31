"""
MODULE: kernel.graphs.run_list
GOAL: What the run list shows of a run beyond its state: name, progress, waiting line, priority
    and order, and how the runner records the step list they are read from.
BUSINESS CONTEXT: BO-4600f-1 / BO-4600f-2. Every caller reads the same figures.
ARCHITECTURE: No module here loads LangGraph.
"""


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: A sub-package: kernel/graphs is full. (#BO-4600f-1)
# ====================================================================
