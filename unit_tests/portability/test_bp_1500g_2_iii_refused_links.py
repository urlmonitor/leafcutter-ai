"""
MODULE: unit_tests/portability/test_bp_1500g_2_iii_refused_links.py
GOAL: AC BP-1500g-2-iii on the route where the copy layout is reached because
    the machine refuses links (strategy "auto", nothing declared).
AC: docs/acceptance-criteria/build_pipeline/BP-1500-honest-builds/BP-1500g-2-iii.yaml
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _bp1500g2iii_harness as h  # noqa: E402
from _bp1500g1_harness import run_build_with_symlink_disabled  # noqa: E402

# The probe's link "succeeds" (so "auto" resolves to symlink); every real
# link is refused, at creation time.
_REFUSE_AT_CREATION = '''
import os
import runpy
import sys


def _symlink(_src, dst, *_args, **_kwargs):
    if os.path.basename(str(dst)).startswith(".leafcutter-shim-probe-"):
        return None
    raise OSError("symlink refused at creation by test harness")


os.symlink = _symlink
sys.path.insert(0, os.path.dirname({build_script!r}))
sys.argv = [{build_script!r}] + sys.argv[1:]
runpy.run_path({build_script!r}, run_name="__main__")
'''


def _edited_project() -> tuple[h.Shared, Path, dict[h.Item, bytes]]:
    shared = h.shared_project()
    target = h.clone(shared)
    return shared, target, {item: h.edit(target, item) for item in h.ONE_PER_FAMILY}


def _assert_edits_kept_and_rest_updated(shared, edits, files, output) -> None:
    h.assert_v2_reached_output(shared, files)
    lost = [i.installed for i, c in edits.items() if files.get(i.installed) != c]
    assert not lost, f"adopter edits did not survive: {lost}"
    for item, _ in edits.items():
        winners = [w for _, w in h.lines_for(shared, output, item)]
        assert winners == ["adopter"], (
            f"{item.family}/{item.name} not named exactly once: {h.collision_lines(output)}"
        )
    for item in shared.changed.values():
        h.assert_current_version(files, item)


def test_bp_1500g_2_iii_a_refused_link_keeps_the_edits() -> None:
    # covers: BP-1500g-2-iii
    # angle: reachability
    shared, target, edits = _edited_project()
    with h.shim_env(None):
        result = run_build_with_symlink_disabled(
            target, timeout=h.BUILD_TIMEOUT, build_script=shared.build_script
        )
    output = result.stdout + "\n" + result.stderr
    assert result.returncode == 0, output
    _assert_edits_kept_and_rest_updated(shared, edits, h.state(target), output)


def test_bp_1500g_2_iii_a_link_refused_only_at_creation_updates_unedited_items() -> None:
    # covers: BP-1500g-2-iii
    # angle: discrimination
    shared, target, edits = _edited_project()
    with tempfile.TemporaryDirectory(prefix="bp1500g2iii-wrapper-") as wrapper_dir:
        wrapper = Path(wrapper_dir) / "refuse_at_creation.py"
        wrapper.write_text(
            _REFUSE_AT_CREATION.format(build_script=str(shared.build_script)), encoding="utf-8"
        )
        with h.shim_env(None):
            result = subprocess.run(
                [sys.executable, str(wrapper), "--target-dir", str(target)],
                capture_output=True,
                text=True,
                timeout=h.BUILD_TIMEOUT,
                check=False,
            )
    output = result.stdout + "\n" + result.stderr
    # No exit-code or total-line assertion: settings.json, the pre-commit
    # config and the scripts/ folders keep their present behaviour here.
    _assert_edits_kept_and_rest_updated(shared, edits, h.state(target), output)
    named = {
        item.installed: h.lines_for(shared, output, item)
        for item in shared.changed.values()
        if h.lines_for(shared, output, item)
    }
    assert not named, f"unedited items named as collisions: {named}"
