"""
MODULE: kernel.graphs.build_run.merge_question
GOAL: The question "Merge pull request N?" of a build run and what its answer leads to.
BUSINESS CONTEXT: BO-4600i-1-vii. A merge cannot be undone, so it happens only on a person's
    recorded answer, and in doubt not at all.
ARCHITECTURE: question.py reads the pull request and asks; merge.py waits for the answer and
    carries it out through the shared merge step (scripts/merge_pr.py).
"""
