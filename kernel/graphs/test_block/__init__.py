"""
MODULE: kernel.graphs.test_block
GOAL: The test block: draft tests, check they are red, redraft once, then ask a person.
BUSINESS CONTEXT: DK-1300a-1. A finished part any flow can hold; the build run takes its steps
    from here too.
ARCHITECTURE: The public entry is kernel.graphs.test_block.graph.build. state.py is the written
    input and output, steps.py the steps. The package imports nothing from the build run; what both
    need is in kernel.graphs.workspace_steps.
"""

# criterion: DK-1300a-1
# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: New package. (#DK-1300a-1)
# ====================================================================
