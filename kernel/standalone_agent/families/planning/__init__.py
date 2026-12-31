"""
MODULE: kernel.standalone_agent.families.planning
GOAL: The planning role family: the roles that triage, classify and draft requirements and
    product truth before anything is built.
BUSINESS CONTEXT: DK-700a-5-x. Each role runs alone from a supplied upstream result.
ARCHITECTURE: family is the runner's adapter; decisions, truth and records hold the three
    kinds of result; store and handoff read the sources; validators runs the repository's own
    checkers.
"""
