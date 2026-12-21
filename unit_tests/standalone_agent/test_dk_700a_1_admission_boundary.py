"""Red-first floor tests for DK-700a-1 not already pinned by test_standalone_agent_cli.py.

DK-700a-1: "Accept one explicitly supplied assignment as a single validated request" --
the clause this file targets is the one no existing test asserts directly: accepting the
assignment starts no scheduler, routing, split, interaction or planning step implicitly,
and the caller identity / workspace / role selection come from the invocation surface
(the CLI), never from new fields inside assignment.json itself.

Uses the shared, session-wide deployed reference layout (read-only; this file never
mutates the package before build) per CLAUDE.md's "Tests must not spawn their own
build.py" rule.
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


def test_accepting_the_assignment_starts_no_scheduler_or_interaction_step(
    shared_reference_layout, tmp_path,
):
    # covers: DK-700a-1
    # angle: criterion
    """Admission alone (no scheduler/routing/split/interaction/planning step) must run in a
    process that never imports LangGraph or the kernel scheduler -- verified from a fresh
    interpreter so no earlier test's import can mask the check."""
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
        "assert invocation.attempt == 1 and invocation.continuation is None\n"
        "assert not any(m == 'langgraph' or m.startswith('langgraph.') for m in sys.modules)\n"
        "assert not any(m == 'kernel.scheduler' or m.startswith('kernel.scheduler.') for m in sys.modules)\n"
        "print('ADMISSION_OK')\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, encoding="utf-8",
        errors="replace", timeout=60,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "ADMISSION_OK" in completed.stdout


def test_cli_reads_role_and_workspace_from_the_invocation_not_from_assignment_json(
    shared_reference_layout, tmp_path,
):
    # covers: DK-700a-1
    # angle: reachability
    """The real installed `agent run` launcher (production entry, subprocess) determines the
    caller's role and workspace from its OWN argv/cwd -- a role field hidden inside
    assignment.json never substitutes for the CLI's own `<role>` argument, and the admission
    refusal that results is the thing a real caller consumes (a non-zero exit and a blocked
    receipt), not merely a value threaded through an argument."""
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
        [str(launcher), "agent", "run", "coder", "--provider", "scripted",
         "--input", "assignment.json", "--output", "results"],
        cwd=workspace, env=env, encoding="utf-8", capture_output=True, timeout=60,
    )
    assert result.returncode == 2, (result.stdout, result.stderr)
    receipt = json.loads(result.stdout)
    assert receipt["status"] == "blocked" and receipt["files"] == []
    assert "coder" in receipt["error"] or "coder" in result.stderr
