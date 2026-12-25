"""
MODULE: kernel.standalone_agent.families.review
GOAL: The two roles that judge finished work on their own: pr-reviewer and test-breaker.
BUSINESS CONTEXT: DK-700a-5. Both answer with one decision the runner writes; neither proposes
    a file or changes the workspace.
ARCHITECTURE: Gather / check / stand-in functions listed in
    kernel.standalone_agent.families.planning.family.STAGES, which admits and publishes them
    like the other roles that only decide.
"""

# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: New package. (#DK-700a-5)
# ====================================================================
