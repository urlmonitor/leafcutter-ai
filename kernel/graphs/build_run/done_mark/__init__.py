"""
MODULE: kernel.graphs.build_run.done_mark
GOAL: What the done mark of a build run changes in the two stores.
BUSINESS CONTEXT: ACD-600c-3. Finished parents and the derived product-truth statuses go into
    the same commit as the requirement.
ARCHITECTURE: rehearsal.py works the changes out on a throwaway copy; the mark_done step
    (finish_steps) writes them into the workspace through the run's ledger.
"""
