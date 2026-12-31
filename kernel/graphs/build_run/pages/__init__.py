"""
MODULE: kernel.graphs.build_run.pages
GOAL: What a build run does differently for a how-to or reference page.
BUSINESS CONTEXT: BO-3500e-3 (ADR-086 amendment 1). A page has no test: a script checks it where
    a code build has its green gate, and the reviewer judges what it says.
ARCHITECTURE: admission.py refuses before the claim; gate.py is the page's green gate. Which run
    is a page run is read from the requirement's producer (profiles.is_page) every time.
"""
