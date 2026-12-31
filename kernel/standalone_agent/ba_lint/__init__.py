"""
MODULE: kernel.standalone_agent.ba_lint
GOAL: Group the BA draft, lint and single-correction loop with its snapshot and checkers.
BUSINESS CONTEXT: DK-700f-5.
ARCHITECTURE: ba_lint_loop drives the rounds; ac_snapshot stages drafts in a disposable copy
    of the store; ac_lint runs the checkers over that staged change.
"""
