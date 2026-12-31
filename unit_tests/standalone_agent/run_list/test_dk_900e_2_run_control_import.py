"""DK-900e-2: the standalone deploy phase, built alone, carries everything the run command's
modules import."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))

from build_phases_standalone_agent import build_standalone_agent_runtime  # noqa: E402

_IMPORT = """
import importlib, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
for name in ("kernel.graphs.run_control", "kernel.graphs.runtime", "kernel.graphs.cli"):
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve()), name
"""


def test_the_standalone_phase_alone_imports_the_run_command_modules(tmp_path):
    # covers: DK-900e-2
    # angle: deployed
    install = tmp_path / "install"
    build_standalone_agent_runtime(install, {}, False, True)

    done = subprocess.run(
        [sys.executable, "-I", "-B", "-c", _IMPORT, str(install)], cwd=tmp_path,
        capture_output=True, encoding="utf-8", errors="replace", timeout=300, check=False,
        env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})

    assert done.returncode == 0, done.stderr[-3000:]
