"""Red-first tests of DK-900e-2 through the installed launcher of a consumer built outside
the source tree."""

from __future__ import annotations

import json
from pathlib import Path
import site
import subprocess
import sys

import pytest

from tests.kernel.run_list_support import THREE_RUNS, states, write_three_runs
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

ROOT = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.shared_layout_mutator
EXPECTED = {run_id: status.value for run_id, status in THREE_RUNS.items()}


def _answer(done: subprocess.CompletedProcess) -> dict:
    assert done.returncode == 0, (done.returncode, done.stdout, done.stderr)
    return json.loads(done.stdout)


def test_three_callers_receive_the_same_three_runs_with_the_same_state(
    deployed, tmp_path, monkeypatch,
):
    # covers: DK-900e-2
    # angle: reachability
    """Agent session, Atlas and terminal, each from another folder, get identical output."""
    folders = [tmp_path / name for name in ("worktree-a", "worktree-b", "main-checkout")]
    for folder in folders:
        folder.mkdir()
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        monkeypatch.chdir(folders[0])
        write_three_runs(log_root)
        outputs = []
        for folder, extra in zip(folders, ({"CLAUDECODE": "1"}, {}, {}), strict=True):
            done = launch(deployed, ["list"], folder, extra_env=extra)
            assert states(_answer(done)) == EXPECTED
            outputs.append(done.stdout)
    assert outputs[0] == outputs[1] == outputs[2]


def _python_without_langgraph(base: Path) -> str:
    """Return a venv interpreter that sees this environment but cannot import LangGraph."""
    venv = base / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)],
                   check=True, capture_output=True, timeout=120)
    python = next(p for p in (venv / "Scripts" / "python.exe", venv / "bin" / "python")
                  if p.is_file())
    purelib = subprocess.run(
        [str(python), "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        check=True, capture_output=True, encoding="utf-8", timeout=60).stdout.strip()
    packages = [p for p in site.getsitepackages() if p.endswith("-packages")]
    (Path(purelib) / "zz_outer.pth").write_text("\n".join(packages) + "\n", encoding="utf-8")
    for name in ("langgraph", "aiosqlite"):
        (Path(purelib) / name).mkdir()
        (Path(purelib) / name / "__init__.py").write_text(
            f"raise ImportError('{name} is not installed here')\n", encoding="utf-8")
    probe = "import pydantic\nfor n in ('langgraph', 'aiosqlite'):\n    try:\n" \
            "        __import__(n)\n    except ImportError:\n        continue\n" \
            "    raise SystemExit(n + ' importable')\n"
    subprocess.run([str(python), "-I", "-c", probe], check=True, capture_output=True,
                   timeout=60)
    return str(python)


def test_list_and_status_answer_in_a_clean_install_without_langgraph(
    deployed, workspace, tmp_path,
):
    # covers: DK-900e-2
    # angle: reachability
    """list and status answer with only the direct-run requirements; agent run still works."""
    python = _python_without_langgraph(tmp_path)
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        write_three_runs(log_root)
        listing = _answer(launch(deployed, ["list"], workspace, python=python))
        assert states(listing) == EXPECTED
        status = _answer(launch(deployed, ["status", "gr-plan-0203"], workspace, python=python))
        assert status["status"] == "waiting_human"
    agent = launch(deployed, ["agent", "run", "business-analyst", "--provider", "scripted",
                              "--input", "assignment.json", "--output", "results"],
                   workspace, python=python)
    assert _answer(agent)["status"] == "completed"
    assert (deployed / "kernel" / "graphs" / "run_states.json").is_file()
    checkout = {str(ROOT), ROOT.as_posix()}
    carried = [p for p in (deployed / "kernel").rglob("*") if p.suffix in {".py", ".json"}]
    assert carried
    assert not [p for p in carried
                if any(c in p.read_text(encoding="utf-8") for c in checkout)]


def test_list_and_status_refuse_when_the_shared_run_root_cannot_be_resolved(deployed, tmp_path):
    # covers: DK-900e-2
    # angle: criterion
    """Without operational_log_root both refuse with a reason; no empty list, no local fallback."""
    checkout = tmp_path / "checkout"
    local_root = checkout / "debugging" / "logs"
    local_root.mkdir(parents=True)
    write_three_runs(local_root)
    declaration = deployed / "config" / "knowledge_sink.json"
    if declaration.is_file():
        assert "operational_log_root" not in json.loads(declaration.read_text(encoding="utf-8"))
    for args in (["list"], ["status", "gr-plan-0203"]):
        done = launch(deployed, args, checkout)
        assert done.returncode != 0, done.stdout
        refusal = json.loads(done.stdout)
        assert "runs" not in refusal, "never an empty or a local list"
        assert "reason" in refusal, f"no stable reason code and words: {refusal}"
        assert refusal["reason"]["code"], refusal
        assert refusal["reason"]["text"], refusal
