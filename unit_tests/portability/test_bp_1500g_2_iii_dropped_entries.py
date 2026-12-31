"""
MODULE: unit_tests/portability/test_bp_1500g_2_iii_dropped_entries.py
GOAL: AC BP-1500g-2-iii -- a run that drops record entries while the copies
    stay installed must not freeze unedited items on the old version.
AC: docs/acceptance-criteria/build_pipeline/BP-1500-honest-builds/BP-1500g-2-iii.yaml
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _bp1500g2iii_harness as h  # noqa: E402


def test_bp_1500g_2_iii_a_run_that_drops_entries_does_not_freeze_unedited_items() -> None:
    # covers: BP-1500g-2-iii
    # angle: failure
    shared = h.shared_project()
    target = h.clone(shared)
    config_path = target / ".claude" / "skills_config.json"
    enabled = config_path.read_text(encoding="utf-8")
    disabled = json.loads(enabled)
    disabled["workflows"] = {"enabled": False}
    disabled["platforms"] = {"claude": True, "antigravity": False}
    config_path.write_text(json.dumps(disabled), encoding="utf-8")
    h.build(shared, target)
    config_path.write_text(enabled, encoding="utf-8")

    output = h.build(shared, target)

    files = h.state(target)
    assert not h.collision_lines(output), h.collision_lines(output)
    h.assert_v2_reached_output(shared, files)
    for item in shared.changed.values():
        h.assert_current_version(files, item)
        if item.mirror:
            assert h.V2_TAG.encode() in files[item.mirror], f"mirror frozen: {item.mirror}"
