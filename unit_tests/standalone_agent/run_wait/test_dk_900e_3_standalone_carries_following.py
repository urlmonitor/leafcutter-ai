"""Test of DK-900e-3 and -5: the standalone deploy phase, built alone, carries everything the
run command imports."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))

import build_phases_deploy_failures as deploy_failures  # noqa: E402
from build_phases_standalone_agent import build_standalone_agent_runtime  # noqa: E402

_IMPORT = ("import sys; sys.path.insert(0, sys.argv[1]); import kernel.graphs.cli; "
           "print(kernel.graphs.cli.__file__)")


def test_run_command_imports_from_the_standalone_phase_built_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    # covers: DK-900e-3
    # covers: DK-900e-5
    # angle: deployed
    monkeypatch.setattr(deploy_failures, "_deploy_failures", [])
    out = tmp_path / "out"
    build_standalone_agent_runtime(out, {}, False, True)
    assert deploy_failures.get_deploy_failures() == []
    done = subprocess.run(
        [sys.executable, "-I", "-B", "-c", _IMPORT, str(out)], cwd=tmp_path,
        capture_output=True, encoding="utf-8", errors="replace", timeout=120, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    assert Path(done.stdout.strip()).resolve().is_relative_to(out.resolve())
