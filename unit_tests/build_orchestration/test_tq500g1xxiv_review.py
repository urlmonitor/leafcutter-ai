# covers: TQ-500g-1-xxiv
"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxiv_review.py
GOAL: Review findings on TQ-500g-1-xxiv's overall limit: the watchdog's answer, the guard program,
    the rows and names of a timed-out answer, a second finish in one process, the vitest environment.
BUSINESS CONTEXT: Each test fails on the code as first written and keeps one finding fixed.
ARCHITECTURE: Direct-module tests; no full finish run. Where a step must stay silent, the gate's one
    process starter (``_wvg_tree.run``) is replaced, so no inner step is really run.
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "build_orchestration"
KEY = "T-xxiv-review"

# argv: scripts folder, work tree, the step that stays silent ("runner" or "pin"), marker file.
DRIVER = '''\
import json, subprocess, sys, time
from pathlib import Path

scripts, work, silent, marker = sys.argv[1:]
sys.path.insert(0, scripts)
import wrong_version_gate as gate
import gate_verdict_records as gvr


def run(cmd, **_kw):
    script = Path(cmd[1]).name
    out = {"passed": True}
    if script == "wrong_version_writer.py" and cmd[2] == "write":
        made = Path(marker).with_name("manifest.json")
        made.write_text(json.dumps({"work_key": "w", "entries": []}), encoding="utf-8")
        out = {"written": True, "manifest_path": str(made)}
    elif script == "wrong_version_runner.py":
        out = {"gate_passed": True, "results": []}
        assert gvr.write_record(Path(work), "@KEY@", "wrong_version", ["TQ-1"], out, "HEAD") is None
        Path(marker).write_text("record written", encoding="utf-8")
        if silent == "runner":
            time.sleep(60)
    elif script == "wrong_version_writer.py":
        time.sleep(60)
    return subprocess.CompletedProcess(cmd, 0, json.dumps(out).encode("utf-8"), b"")


gate._STOP_AFTER_SECONDS = 1
gate.tree.run = run
sys.exit(gate.main(["finish", "--work-key", "w", "--reply", "-", "--ac-root", work, "--test-root", work,
                    "--record", "@KEY@", "--limit-seconds", "3"]))
'''


def _manifest(folder: Path) -> str:
    """A real, minimal manifest in the writer's shape: the gate reads the file the writer stand-in names."""
    path = folder / "manifest.json"
    path.write_text(json.dumps({"work_key": "w", "entries": []}), encoding="utf-8")
    return str(path)


def _module(monkeypatch, name: str):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return importlib.import_module(name)


def _watchdog_run(tmp_path: Path, silent: str) -> tuple[dict, Path]:
    """Run ``main`` with *silent* never returning; return the answer and the record's path."""
    work, _seed = gitfx.make_worktree(tmp_path, {"README.md": "sandbox\n"})
    marker = tmp_path / "marker.txt"
    proc = subprocess.run([sys.executable, "-c", DRIVER.replace("@KEY@", KEY), str(SCRIPTS), str(work), silent, str(marker)],
                          input="", capture_output=True, text=True, timeout=50, check=False)
    assert marker.is_file(), f"the runner stand-in never wrote its record: {proc.stderr[-800:]}"
    out = json.loads(proc.stdout.strip())
    assert proc.returncode == 1 and out["gate_passed"] is False and out["outcome"] == "timed_out", out
    git_dir = Path(gitfx.run_git(["rev-parse", "--absolute-git-dir"], cwd=work).strip())
    return out, git_dir / "leafcutter" / "gate-verdicts" / KEY / "wrong_version.json"


def test_watchdog_answer_leaves_no_record_of_a_runner_that_did_not_exit(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: failure
    # must_catch: a timed-out answer does not remove the verdict record the runner wrote (wrong_version_gate._stop_answer)
    out, record = _watchdog_run(tmp_path, "runner")
    assert out["stopped_at"] is None, out
    assert not record.exists(), record.read_text(encoding="utf-8")


def test_watchdog_answer_in_the_recording_step_says_pin_and_leaves_no_record(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    # must_catch: the recording step is missing from the steps that set stopped_at, so a cut there says null (wrong_version_gate._STOPPED_AT)
    out, record = _watchdog_run(tmp_path, "pin")
    assert out["stopped_at"] == "pin", out
    assert not record.exists(), record.read_text(encoding="utf-8")


def test_guard_starts_the_command_despite_the_projects_own_modules(tmp_path: Path, monkeypatch):
    # covers: TQ-500g-1-xxiv
    # angle: failure
    # must_catch: the guard program is started without -I -S, so the project's PYTHONPATH modules load into it (_wvg_tree.run)
    assert (SCRIPTS / "_wvg_tree.py").is_file(), "the gate starts nothing through a guard program"
    tree = _module(monkeypatch, "_wvg_tree")
    for name in ("uuid.py", "logging.py"):
        (tmp_path / name).write_text("raise RuntimeError('the project module, not the standard one')\n", encoding="utf-8")
    (tmp_path / "sitecustomize.py").write_text(
        "import os, sys\nif '_wvg_guard' in ' '.join(sys.orig_argv):\n    os._exit(3)\n", encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(tmp_path), XXIV_MARK="kept")
    code = "import os; print(os.environ['XXIV_MARK']); print(os.environ['PYTHONPATH'])"

    done = tree.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)

    assert done.returncode == 0, (done.returncode, done.stderr[-800:])
    assert done.stdout.split("\n")[:2] == ["kept", str(tmp_path)], done.stdout


def test_crash_exit_code_arrives_unchanged_through_the_guard(monkeypatch):
    # covers: TQ-500g-1-xxiv
    # angle: boundary
    tree = _module(monkeypatch, "_wvg_tree")
    code = ("import os; os._exit(-1)" if sys.platform == "win32"
            else "import os, signal; os.kill(os.getpid(), signal.SIGKILL)")
    direct = subprocess.run([sys.executable, "-c", code], timeout=60, check=False).returncode

    through = tree.run([sys.executable, "-c", code], capture_output=True, timeout=60).returncode

    assert direct not in (0, 1) and through == direct, (direct, through)


def test_cut_in_the_recording_step_lists_the_rows_already_decided(tmp_path: Path, monkeypatch):
    # covers: TQ-500g-1-xxiv
    # angle: failure
    gate = _module(monkeypatch, "wrong_version_gate")
    verdicts = _module(monkeypatch, "_wvr_verdict")
    verdict = verdicts.assemble([verdicts.row("t.py::test_a", "drop the guard", "caught", "caught")])
    monkeypatch.setattr(gate, "_OVERALL", [])
    gitfx.run_git(["init", "-q"], cwd=tmp_path)  # the gate keeps the reply under the git directory

    def run(cmd, **_kw):
        script, out = Path(cmd[1]).name, {"passed": True}
        if script == "wrong_version_writer.py" and cmd[2] == "write":
            out = {"written": True, "manifest_path": _manifest(tmp_path)}
        elif script == "wrong_version_runner.py":
            out = verdict
        elif script == "wrong_version_writer.py":
            gate._OVERALL[0].deadline = time.time() - 1  # the limit is reached while recording
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out).encode("utf-8"), b"")

    monkeypatch.setattr(gate.tree, "run", run)
    args = gate._parser().parse_args(["finish", "--work-key", "w", "--reply", "-",  # noqa: SLF001
                                      "--ac-root", str(tmp_path), "--test-root", str(tmp_path)])

    out = gate.finish(args, b"")

    assert out["outcome"] == "timed_out" and out["stopped_at"] == "pin", out
    assert out["timed_out"]["rows"] == verdict["results"], out["timed_out"]


class _Silent(Exception):
    """Stands for a run that never returns: the state file is all the gate has then."""


def test_rows_not_prepared_or_not_applied_are_recorded_for_a_silent_run(tmp_path: Path, monkeypatch):
    # covers: TQ-500g-1-xxiv
    # angle: boundary
    runner = _module(monkeypatch, "wrong_version_runner")
    limits = _module(monkeypatch, "_wvg_limits")
    state = tmp_path / "state.json"
    monkeypatch.setenv(limits.STATE_ENV, str(state))
    monkeypatch.delenv(limits.DEADLINE_ENV, raising=False)
    early = {"not prepared": [runner.row("", "not prepared", "invalid", runner.NOT_PREPARED)],
             "not applied": [runner.row("", "not applied", "not_applied", runner.NOT_APPLIED)]}
    monkeypatch.setattr(runner, "_files_for", lambda wv, _ctx: ({}, early.get(wv.name, [])))
    seen: list = []

    def silent(*_args):
        seen.extend(limits.read_state(state).get("rows") or [])
        raise _Silent

    monkeypatch.setattr(runner, "_apply_run_restore", silent)
    versions = [runner.WrongVersion(n, n) for n in ("not prepared", "not applied", "silent")]
    limits.reset()
    try:
        with pytest.raises(_Silent):
            runner._drive(SimpleNamespace(manifest={}, undone=None, interrupted=False), versions, [], [])  # noqa: SLF001
    finally:
        limits.reset()

    assert [(r["wrong_version"], r["result"]) for r in seen] == [("not prepared", "invalid"), ("not applied", "not_applied")], seen


def test_timed_out_answer_reports_a_name_with_a_bracket_whole(monkeypatch):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    # must_catch: the timed-out verdict's row cuts the wrong version's name at ' (' (_wvr_verdict.timed_out_verdict)
    verdicts = _module(monkeypatch, "_wvr_verdict")
    assert hasattr(verdicts, "timed_out_verdict"), "the runner gives no timed-out answer at all"
    limits = _module(monkeypatch, "_wvg_limits")
    name = "drop the guard (retry only)"
    cut = limits.timed_out_facts({"step": "wrong version", "wrong_version": name, "number": 1, "of": 2})

    verdict = verdicts.timed_out_verdict([], cut)

    assert verdict["timed_out"]["wrong_version"] == name, verdict["timed_out"]
    assert [r["wrong_version"] for r in verdict["results"]] == [name], verdict["results"]


def test_second_finish_in_one_process_gets_its_own_clock_and_results(tmp_path: Path, monkeypatch):
    # covers: TQ-500g-1-xxiv
    # angle: failure
    gate = _module(monkeypatch, "wrong_version_gate")
    monkeypatch.setattr(gate, "_OVERALL", [])
    gitfx.run_git(["init", "-q"], cwd=tmp_path)  # a passing finish needs a git directory to keep the reply in
    calls: list = []

    def run(cmd, **_kw):
        script, out = Path(cmd[1]).name, {"passed": True, "call": len(calls)}
        calls.append(script)
        if len(calls) == 1:
            gate._OVERALL[0].deadline = time.time() - 1  # the first call runs out of time in its sweep
        elif script == "wrong_version_writer.py":
            out = {"written": True, "manifest_path": _manifest(tmp_path)}
        elif script == "wrong_version_runner.py":
            out = {"gate_passed": True}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out).encode("utf-8"), b"")

    monkeypatch.setattr(gate.tree, "run", run)
    args = gate._parser().parse_args(["finish", "--work-key", "w", "--reply", "-",  # noqa: SLF001
                                      "--ac-root", str(tmp_path), "--test-root", str(tmp_path)])

    first = gate.finish(args, b"")
    second = gate.finish(args, b"")

    assert first["outcome"] == "timed_out", first
    assert second["outcome"] == "passed" and second["timed_out"] is None, second
    assert second["sweep"]["call"] == 1, second["sweep"]


def test_vitest_run_does_not_inherit_the_gates_variables(tmp_path: Path, monkeypatch):
    # covers: TQ-500g-1-xxiv
    # angle: seam
    vitest = _module(monkeypatch, "_wvr_vitest")
    limits = _module(monkeypatch, "_wvg_limits")
    helpers = importlib.import_module("_done_proof_phase_helpers")
    monkeypatch.setenv(limits.DEADLINE_ENV, str(time.time() + 600))
    monkeypatch.setenv(limits.STATE_ENV, str(tmp_path / "state.json"))
    monkeypatch.setenv("XXIV_MARK", "kept")
    code = f"import json, os; print(json.dumps([k for k in {(*limits.GATE_ENV, 'XXIV_MARK')!r} if k in os.environ]))"
    printed: list = []

    def launch(project, _files, _pattern, limit=None, start=None):
        done = helpers._execute_vitest([sys.executable, "-c", code], project, timeout=60, start=start)  # noqa: SLF001
        printed.append(json.loads(done.stdout))
        return {"testResults": []}, None

    monkeypatch.setattr(vitest, "_launch", launch)
    spec = tmp_path / "widget.spec.ts"
    spec.write_text("it('t', () => {})\n", encoding="utf-8")
    limits.reset()

    vitest.run_vitest_selected([SimpleNamespace(file=spec, chain=("t",), identity="widget.spec.ts::t")])

    assert printed == [["XXIV_MARK"]], printed
