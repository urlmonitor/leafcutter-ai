"""
MODULE: unit_tests.test_dk_900b_2_carried_files
GOAL: An installed copy carries the model-step module with its defaults and can import both.
BUSINESS CONTEXT: DK-900b-2 / ADR-084 section 6.2. A route graph runs from the install, so a
    module or data file left behind would fail only in the adopter's project.
ARCHITECTURE: Runs the real standalone deploy phase into a temporary folder and imports from
    that folder alone in a fresh interpreter.
"""

from __future__ import annotations

from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_phases_standalone_agent import build_standalone_agent_runtime  # noqa: E402

_IMPORT = """
import sys
from pathlib import Path
from kernel.graphs import model_step, runtime
assert "langgraph" not in sys.modules
from kernel.standalone_agent import graph_node
settings = model_step.load_step_settings("implement")
assert runtime.run_model_step is model_step.run_model_step
for module in (model_step, graph_node):
    assert Path(module.__file__).is_relative_to(Path.cwd()), module.__file__
print(settings.allowance_tokens)
"""


def test_the_installed_copy_imports_the_model_step_and_its_defaults(tmp_path):
    # covers: DK-900b-2
    # angle: reachability
    install = tmp_path / "install"
    build_standalone_agent_runtime(install, {}, False, True)

    done = subprocess.run(
        [sys.executable, "-c", _IMPORT], cwd=install, capture_output=True, encoding="utf-8",
        errors="replace", timeout=300, check=False,
        env={**os.environ, "PYTHONPATH": str(install)},
    )

    assert done.returncode == 0, done.stderr[-3000:]
    assert done.stdout.split() == ["110000"]
