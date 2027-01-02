"""
MODULE: kernel.graphs.build_run.review_return
GOAL: Send serious findings of the code review back to the author who can repair them, twice a run,
    and ask a person after that.
BUSINESS CONTEXT: DK-900b-1-xviii. A run used to end for good at the first serious finding.
ARCHITECTURE: findings.py holds what belongs to whom, the state of a return and the texts the
    authors are given; author_steps uses it. turn.py is the way through the graph; graph.py uses it.
"""

# criterion: DK-900b-1-xviii
# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-01 [python-coder]: New package. (#DK-900b-1-xviii)
# ====================================================================
