"""
MODULE: kernel.graphs.planning.checks
GOAL: The check of a stage's drafts: a copy of the workspace, the store's own scripts and the
    index entry of a product-truth draft.
BUSINESS CONTEXT: DK-900d-1. Nothing a check writes may touch what a person is working on.
ARCHITECTURE: step is the graph node; the other modules are what it uses.
"""
