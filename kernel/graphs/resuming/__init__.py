"""
MODULE: kernel.graphs.resuming
GOAL: Know whether a run's process lives, and continue a stopped run with `resume`.
BUSINESS CONTEXT: DK-900f-2. A run whose process died says so and is continued from its last
    saved step, never with two processes.
ARCHITECTURE: liveness (the run's locks), launch (starting a run's process), fingerprint (the
    route a run started on), workspace (the check before the interrupted step), command (the
    `resume` command) and continuation (what the new process does). Imports nothing itself.
"""
