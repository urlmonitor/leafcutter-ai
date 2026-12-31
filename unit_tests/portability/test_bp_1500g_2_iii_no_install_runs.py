"""
MODULE: unit_tests/portability/test_bp_1500g_2_iii_no_install_runs.py
GOAL: AC BP-1500g-2-iii -- a run that installs no copies must not make the
    next ordinary build report unedited items as collisions.
AC: docs/acceptance-criteria/build_pipeline/BP-1500-honest-builds/BP-1500g-2-iii.yaml
"""

from __future__ import annotations

import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _bp1500g2iii_harness as h  # noqa: E402


def test_bp_1500g_2_iii_a_run_that_installs_no_copies_does_not_make_unedited_items_collide() -> None:
    # covers: BP-1500g-2-iii
    # angle: failure
    shared = h.shared_project()
    target = h.clone(shared)
    h.build(shared, target, "--no-overwrite")
    h.build(shared, target, "--no-shims")
    output = h.build(shared, target)
    files = h.state(target)
    # Collisions first: a record taken over by a no-install run also keeps the
    # output root on the old version, which the premise below would mask.
    assert not h.collision_lines(output), h.collision_lines(output)
    h.assert_v2_reached_output(shared, files)
    for item in shared.changed.values():
        h.assert_current_version(files, item)
