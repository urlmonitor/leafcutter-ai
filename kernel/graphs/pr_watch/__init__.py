"""
MODULE: kernel.graphs.pr_watch
GOAL: What a run learns about its pull request from GitHub.
BUSINESS CONTEXT: DK-900b-1-i, DK-900e-1-iii. A notification only wakes a run; GitHub decides.
ARCHITECTURE: pull_request.py is the one reading (no graph, no LangGraph), gh_call.py its
    time-limited `gh` call; settings.py says which GitHub account and interval the project names;
    reported.py says which required checks have finished; watcher.py watches and wakes the run;
    block.py is what the run list and status show. Importing the package loads none of them.
"""

# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The package of the pull-request reading. (#DK-900b-1-i)
# - 2026-12-26 [python-coder]: Also the watching of a pull request. (#DK-900e-1-iii)
# ====================================================================
