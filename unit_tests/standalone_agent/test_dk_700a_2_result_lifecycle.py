"""Red-first floor tests for DK-700a-2 not already pinned by test_standalone_agent_cli.py.

DK-700a-2: "Run one specialist through the one versioned contract and return one typed
result" -- the clause this file targets is the one no existing test pins directly: the
result's status is restricted to exactly the five lifecycle states the kernel's
CapabilityResult enforces (completed/waiting/partial/blocked/failed), and the run record
links the attempt, input fingerprint and elapsed time to a result a real caller actually
consumes, not merely inspects.

Uses the shared, session-wide deployed reference layout (read-only) per CLAUDE.md's
"Tests must not spawn their own build.py" rule.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "eval" / "standalone-agent" / "consumer"
pytestmark = pytest.mark.shared_layout_reader


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_result_status_is_restricted_to_exactly_the_five_lifecycle_states(
    shared_reference_layout, tmp_path,
):
    # covers: DK-700a-2
    # angle: criterion
    """A completed run's status must be a member of exactly {completed, waiting, partial,
    blocked, failed} -- not a looser string check, and the enum itself must carry no sixth
    state that would let a result silently fall outside the lifecycle this AC names."""
    from kernel.contracts.enums import ResultStatus
    from kernel.standalone_agent.runner import run_assignment

    assert {member.value for member in ResultStatus} == {
        "completed", "waiting", "partial", "blocked", "failed",
    }

    install_root = Path(shared_reference_layout) / ".leafcutter"
    workspace = shutil.copytree(FIXTURE, tmp_path / "consumer")
    assignment = _read(workspace / "assignment.json")
    invocation, result = run_assignment(
        assignment, workspace=workspace, install_root=install_root,
        output_dir=workspace / "results", provider="scripted",
    )
    assert result.status.value in {"completed", "waiting", "partial", "blocked", "failed"}
    assert result.status == ResultStatus.COMPLETED
    assert result.invocation_id == invocation.id


def test_cli_receipt_files_are_the_actual_result_the_run_published(
    shared_reference_layout, tmp_path,
):
    # covers: DK-700a-2
    # angle: reachability
    """Invoke the real installed `agent run` launcher (production entry, subprocess). The
    receipt's file list must be CONSUMED to find and verify each published artifact on disk
    -- not merely checked for the right length -- proving the typed result the runner
    returned is the thing that drove the files a caller finds afterward."""
    import os
    import subprocess
    import sys

    install_root = Path(shared_reference_layout) / ".leafcutter"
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
    assert receipt["status"] == "completed" and receipt["error"] is None
    # Consume the receipt's own file list to drive the on-disk check -- the loop
    # bound is the result, not an independently recomputed expectation.
    on_disk = set()
    for name in receipt["files"]:
        published = workspace / "results" / name
        assert published.is_file(), f"receipt named {name} but it was never published"
        on_disk.add(name)
    assert on_disk == {p.name for p in (workspace / "results").iterdir()}
