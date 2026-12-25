"""
MODULE: unit_tests/portability/test_bp_1500g_2_iii_commit_gate.py
GOAL: AC BP-1500g-2-iii -- the output-drift commit gate lets through exactly
    what the build kept and named, and nothing edited since.
AC: docs/acceptance-criteria/build_pipeline/BP-1500-honest-builds/BP-1500g-2-iii.yaml
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _bp1500g2iii_harness as h  # noqa: E402


def _gate(target: Path) -> tuple[int, str]:
    result = subprocess.run(
        [sys.executable, str(target / "scripts" / "commit_guardian" / "check_output_drift.py")],
        cwd=target,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return result.returncode, result.stdout + result.stderr


def test_bp_1500g_2_iii_the_commit_gate_accepts_only_what_the_build_kept() -> None:
    # covers: BP-1500g-2-iii
    # angle: seam
    shared = h.shared_project()
    target = h.clone(shared)
    for item in (h.SKILL, h.COMMAND):
        h.edit(target, item)
    h.build(shared, target)
    h.build(shared, target, "--no-shims")

    code, output = _gate(target)

    assert code == 0, f"a kept edit blocks the commit:\n{output}"
    kept = [line for line in output.splitlines() if " KEPT " in line]
    assert len(kept) == 2, f"expected one line per accepted item: {kept}"

    since = (
        target / h.COMMAND.installed,
        target / h.COMMAND.mirror,
        target / h.AGENT.installed,
    )
    for path in since:
        before = path.read_bytes()
        path.write_bytes(before + b"\nedited after the build\n")
        code, output = _gate(target)
        path.write_bytes(before)
        relative = path.relative_to(target).as_posix()
        assert code == 1 and relative in output, f"{relative} not blocked:\n{output}"


def test_bp_1500g_2_iii_a_mirror_edited_differently_is_named_on_its_own() -> None:
    # covers: BP-1500g-2-iii
    # angle: discrimination
    shared = h.shared_project()
    target = h.clone(shared)
    h.edit(target, h.AGENT)
    mirror = target / h.AGENT.mirror
    own = mirror.read_bytes() + b"\na different edit in the mirror\n"
    mirror.write_bytes(own)

    output = h.build(shared, target)

    assert mirror.read_bytes() == own
    names = [name for name, _ in h.lines_for(shared, output, h.AGENT)]
    assert sorted(names) == [h.AGENT.installed, h.AGENT.mirror], h.collision_lines(output)
    code, gate_output = _gate(target)
    assert code == 0, gate_output
    kept = [line for line in gate_output.splitlines() if " KEPT " in line]
    assert len(kept) == 2 and any(h.AGENT.mirror in line for line in kept), kept
