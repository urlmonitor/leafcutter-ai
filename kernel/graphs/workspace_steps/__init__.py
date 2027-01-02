"""
MODULE: kernel.graphs.workspace_steps
GOAL: What the steps of any flow need that builds in a git workspace.
BUSINESS CONTEXT: DK-1300a-1. The build run and the blocks use the same code; there is no copy.
ARCHITECTURE: env.py holds the drive a step is handed and the stop it raises, tree.py the ledger of
    the run's files, models.py the model step, scripts.py the call of an install script, drafts.py
    what a proposal becomes in the workspace, gates.py the fast lane's gates, the lint check and
    the question after a refusal. Nothing here imports a flow or a block.
"""

# criterion: DK-1300a-1
# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: New package, moved out of kernel.graphs.build_run. (#DK-1300a-1)
# ====================================================================
