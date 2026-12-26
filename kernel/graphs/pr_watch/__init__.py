"""
MODULE: kernel.graphs.pr_watch
GOAL: What a run learns about its pull request from GitHub.
BUSINESS CONTEXT: DK-900b-1-i, DK-900e-1-iii. A notification only wakes a run; GitHub decides.
ARCHITECTURE: pull_request.py is the one reading (no graph, no LangGraph), gh_call.py its
    time-limited `gh` call; settings.py says which GitHub account the project names. Importing the package loads neither.
"""

# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The package of the pull-request reading. (#DK-900b-1-i)
# ====================================================================
