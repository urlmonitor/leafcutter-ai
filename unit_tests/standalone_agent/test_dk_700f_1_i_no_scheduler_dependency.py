"""Red-first floor tests for DK-700f-1-i: "Keep the direct path free of any dependency on a
running scheduler or graph service."

Given the direct run path, when a specialist is run directly with no graph node present, it
must complete with no dependency on a running decision scheduler or LangGraph service, and
must import no LangGraph run state to produce its result (ADR-083 Decision 1: "MUST NOT
require the decision scheduler's routing, split, interaction, lifecycle, or integrate nodes,
and MUST NOT import LangGraph run state").

Today kernel/standalone_agent/runner.py imports neither `langgraph` nor
`kernel.scheduler.*`, so these tests are expected to be green at baseline on the EXISTING
direct path -- the red/at-risk half of this AC is that a future change (e.g. wiring the
thin graph node added for DK-700f-1 into the SAME module, or sharing state) could
reintroduce the dependency silently; this file is the guard that would turn red if that
happened. Both tests are still genuinely new coverage: no existing test asserts
`sys.modules` cleanliness for this module.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "eval" / "standalone-agent" / "consumer"
pytestmark = pytest.mark.shared_layout_reader


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _install_root(shared_reference_layout) -> Path:
    return Path(shared_reference_layout) / ".leafcutter"


def test_direct_run_completes_without_importing_langgraph_or_the_scheduler(
    shared_reference_layout, tmp_path,
):
    # covers: DK-700f-1-i
    # angle: criterion
    """Run the specialist directly (no graph node present) in a FRESH interpreter and check
    sys.modules afterward -- a fresh process is the only way to prove absence rather than
    merely "not yet imported by something earlier in this test session"."""
    install_root = _install_root(shared_reference_layout)
    workspace = shutil.copytree(FIXTURE, tmp_path / "consumer")
    script = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "from kernel.standalone_agent.runner import run_assignment\n"
        f"assignment = json.loads(Path(r'{workspace / 'assignment.json'}').read_text(encoding='utf-8'))\n"
        f"invocation, result = run_assignment(assignment, workspace=Path(r'{workspace}'), "
        f"install_root=Path(r'{install_root}'), output_dir=Path(r'{workspace}') / 'results', "
        "provider='scripted')\n"
        "assert result.status == 'completed'\n"
        "forbidden = [m for m in sys.modules "
        "if m == 'langgraph' or m.startswith('langgraph.') "
        "or m == 'kernel.scheduler' or m.startswith('kernel.scheduler.')]\n"
        "assert not forbidden, f'direct run imported {forbidden}'\n"
        "print('DIRECT_RUN_SCHEDULER_FREE')\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, encoding="utf-8",
        errors="replace", timeout=60,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "DIRECT_RUN_SCHEDULER_FREE" in completed.stdout


def test_installed_cli_entry_completes_with_no_scheduler_service_running(
    shared_reference_layout, tmp_path,
):
    # covers: DK-700f-1-i
    # angle: reachability
    """Invoke the real installed `agent run` launcher (production entry point, subprocess)
    with no LangGraph/scheduler service of any kind started beforehand. A successful,
    schema-valid completed receipt -- consumed here by locating every file it names on disk
    -- is the proof that the direct path never needed one."""
    install_root = _install_root(shared_reference_layout)
    workspace = shutil.copytree(FIXTURE, tmp_path / "consumer")
    launcher = install_root / "bin" / ("leafcutter.cmd" if os.name == "nt" else "leafcutter")
    assert launcher.is_file(), f"Missing installed launcher {launcher.name}"
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATH", "PATHEXT", "HOME", "USERPROFILE",
    }}
    env["PATH"] = os.pathsep.join([str(launcher.parent), str(Path(sys.executable).parent), env["PATH"]])
    env["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [str(launcher), "agent", "run", "business-analyst", "--provider", "scripted",
         "--input", "assignment.json", "--output", "results"],
        cwd=workspace, env=env, encoding="utf-8", capture_output=True, timeout=60,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    receipt = json.loads(result.stdout)
    assert receipt["status"] == "completed"
    for name in receipt["files"]:
        assert (workspace / "results" / name).is_file()
