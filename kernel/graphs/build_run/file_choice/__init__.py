"""
MODULE: kernel.graphs.build_run.file_choice
GOAL: Propose, without a model, the files a requirement's work will change.
BUSINESS CONTEXT: DK-900b-6-i. A later step lets a small model choose from this short list, so
    the build no longer depends on a file list written while planning.
ARCHITECTURE: snapshot.py reads the files of one commit from git, search.py ranks them,
    measure.py replays merged pull requests through the search. Nothing imports it yet.
"""

# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: New package. (#DK-900b-6-i)
# ====================================================================
