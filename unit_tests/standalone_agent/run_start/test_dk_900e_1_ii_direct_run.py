"""DK-900e-1-ii: the direct one-specialist run stays a one-shot call of the same launcher.

Each test first pins today's behaviour and only then asks for the precondition of the record
("the same launcher that starts planning and build runs"), so it fails today for that alone.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator

DIRECT = ["agent", "run", "business-analyst", "--provider", "scripted",
          "--input", "assignment.json", "--output", "./results"]
_PROBE = """
import json, sys
from pathlib import Path
install = Path(sys.argv[1])
sys.path.insert(0, str(install))
from kernel.standalone_agent.cli import main
code = main(sys.argv[2:], install_root=install)
graph = sorted(n for n in sys.modules
               if n.startswith(("langgraph", "kernel.graphs")))
print(json.dumps({"code": code, "graph": graph}))
"""


def assert_launcher_starts_runs(deployed, cwd) -> None:
    """The Given of the record: this launcher is also the one that starts runs."""
    done = launch(deployed, ["run", "no-such-route"], cwd)
    reason = json.loads(done.stdout)["reason"]
    assert (done.returncode, reason["code"]) == (2, "unknown_route"), reason


def test_direct_agent_run_receipt_and_exit_codes_are_unchanged_through_the_same_launcher(
        deployed, workspace):
    # covers: DK-900e-1-ii
    # angle: reachability
    done = launch(deployed, DIRECT, workspace)
    assert done.returncode == 0, done.stderr
    assert done.stdout == json.dumps({
        "status": "completed", "provider": "scripted",
        "files": ["UXP-920a-1-i.yaml", "UXP-920a-1.yaml"], "error": None}) + "\n"
    refused = launch(deployed, [*DIRECT[:2], "no-such-role", *DIRECT[3:]], workspace)
    receipt = json.loads(refused.stdout)
    assert refused.returncode == 2 and set(receipt) == {"status", "provider", "files", "error"}
    assert (receipt["status"], receipt["files"]) == ("blocked", []) and receipt["error"]
    assert_launcher_starts_runs(deployed, workspace)


def test_direct_agent_run_adds_no_entry_to_the_run_list_and_imports_no_graph_code(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900e-1-ii
    # angle: criterion
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    with declared_log_root(deployed, tmp_path / "durable") as log_root:
        done = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c", _PROBE, str(deployed), *DIRECT],
            cwd=workspace, capture_output=True, encoding="utf-8", timeout=120)
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout.splitlines()[-1]) == {"code": 0, "graph": []}
        listed = launch(deployed, ["list"], workspace)
        assert json.loads(listed.stdout) == {"runs": []}, listed.stdout
        assert not (log_root / "runs").exists()
        assert_launcher_starts_runs(deployed, workspace)
