"""
MODULE: unit_tests/portability/test_bp_1500g_2_iii_interrupted_install.py
GOAL: AC BP-1500g-2-iii -- what a run installed before its copy step died is
    package content: a newer package must still update it.
AC: docs/acceptance-criteria/build_pipeline/BP-1500-honest-builds/BP-1500g-2-iii.yaml
"""

from __future__ import annotations

import shutil
import stat
import sys
import tempfile
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _bp1500g2iii_harness as h  # noqa: E402
from _bp1500g1_harness import run_build  # noqa: E402

_V3 = "bp1500g2iii-package-v3"


def test_bp_1500g_2_iii_an_interrupted_install_does_not_freeze_what_it_installed() -> None:
    # covers: BP-1500g-2-iii
    # angle: failure
    shared = h.shared_project()
    target = h.clone(shared)
    blocked = target / shared.changed["workflows"].installed
    mode = blocked.stat().st_mode
    blocked.chmod(stat.S_IREAD)
    try:
        with h.shim_env("copy"):
            died = run_build(target, timeout=h.BUILD_TIMEOUT, build_script=shared.build_script)
    finally:
        blocked.chmod(mode)
    assert died.returncode != 0, "premise: the install must die on the read-only file"
    done = (shared.changed["agents"], shared.changed["hooks"])
    for item in done:
        assert h.V2_TAG.encode() in (target / item.installed).read_bytes(), "premise: not installed"

    with tempfile.TemporaryDirectory(prefix="bp1500g2iii-v3-") as tmp:
        package = Path(tmp) / "package_copy"
        shutil.copytree(shared.build_script.parents[1], package, symlinks=True)
        for item in done:
            source = package / "templates" / item.family / item.rel
            marker = f"<!-- {_V3} -->" if source.suffix == ".md" else f"# {_V3}"
            source.write_bytes(source.read_bytes() + f"\n{marker}\n".encode())
        newer = shared._replace(build_script=package / "scripts" / shared.build_script.name)
        output = h.build(newer, target)

    assert not h.collision_lines(output), h.collision_lines(output)
    for item in done:
        assert _V3.encode() in (target / item.installed).read_bytes(), f"frozen: {item.installed}"
