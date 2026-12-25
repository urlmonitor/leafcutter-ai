"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxvii_endings.py
GOAL: A test that read the workspace's code is invalid; a killed run, a copy that cannot be
    made, a copy that cannot be removed and a journal of the older version are all handled
    without ever altering the workspace.

AC: docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/TQ-500g-1-xxvii.yaml

REAL ARTIFACTS: the sandbox of _tq500g1xxvii_fixtures, the real runner CLI and RunGate; faults
are injected into the runner process by the sandbox's sitecustomize.py.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

import unit_tests.build_orchestration._tq500g1_fixtures as g1
import unit_tests.build_orchestration._tq500g1xxvii_fixtures as fx

_SCRIPTS = str(g1.REPO_ROOT / "scripts" / "build_orchestration")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

T2 = "test_t2_reads_the_workspace"
T3 = "test_t3_sound_survivor_reads_the_copy"
_DEF = f"def {T2}():\n    # covers: @AC@\n"
_T2_FILES = {
    "imports": ("import sys\nsys.path.insert(0, @WORK@)\nfrom refresh_config import refresh_config\n\n\n"
                + _DEF + '    assert refresh_config(True, False) == "skip"\n'),
    "opens_and_execs": ("import sys\nfrom pathlib import Path\nsys.path.insert(0, @WORK@)\n\n\n" + _DEF
                        + '    ns = {}\n    source = Path(@WORK@, "refresh_config.py").read_text(encoding="utf-8")\n'
                        + '    exec(compile(source, "rc", "exec"), ns)\n'
                        + '    assert ns["refresh_config"](True, False) == "skip"\n'),
    "child_process": ("import subprocess, sys\n\n\n" + _DEF
                      + '    code = ("import sys; sys.path.insert(0, sys.argv[1]); "\n'
                      + '            "from refresh_config import refresh_config; print(refresh_config(True, False))")\n'
                      + '    out = subprocess.run([sys.executable, "-c", code, @WORK@], capture_output=True, text=True, check=True)\n'
                      + '    assert out.stdout.strip() == "skip"\n'),
}
# A child started with -I -S inherits no import path: it execs the file in the folder it is given.
_HIDDEN = '''\
import subprocess, sys
from pathlib import Path
CODE = ("import sys; sys.path.insert(0, sys.argv[1]); ns = {}; "
        "exec(open(sys.argv[1] + '/refresh_config.py').read(), ns); print(ns['refresh_config'](*map(int, sys.argv[2:])))")


def _child(folder, *flags):
    return subprocess.run([sys.executable, "-I", "-S", "-c", CODE, str(folder), *flags], capture_output=True,
                          text=True, check=True).stdout.strip()


def test_t2_reads_the_workspace():
    # covers: @AC@
    assert _child(@WORK@, "1", "0") == "skip"


def test_t3_sound_survivor_reads_the_copy():
    # covers: @AC@
    assert _child(Path(__file__).resolve().parents[1], "0", "0") == "skip"
'''


def _spec(*names: str) -> list[dict]:
    return [{"name": n, "must_catch": [fx.WV_DROP]} for n in names]


def _assert_invalid_for_reading_the_workspace(verdict: dict) -> None:
    rows = fx.wrong_rows(verdict, T2)
    assert rows and {r["result"] for r in rows} == {"invalid"}, verdict["results"]
    assert all("workspace" in r["detail"].lower() for r in rows), rows
    assert verdict["gate_passed"] is False, verdict


@pytest.mark.parametrize("variant", sorted(_T2_FILES))
def test_a_test_that_reads_workspace_code_is_invalid_not_survived_or_caught(tmp_path: Path, variant: str):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path, tests={"test_reads.py": _T2_FILES[variant]}, spec=_spec(T2))
    _proc, verdict = fx.run(box)
    _assert_invalid_for_reading_the_workspace(verdict)
    assert verdict["reason"] == "unfinished", verdict


def test_survivor_that_hides_from_the_hook_is_shown_invalid_by_the_extra_run(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path, tests={"test_hidden.py": _HIDDEN}, spec=_spec(T2, T3))
    _proc, verdict = fx.run(box)
    _assert_invalid_for_reading_the_workspace(verdict)
    sound = [r["result"] for r in g1.rows(verdict, T3, fx.WV_DROP)]
    assert sound == ["survived"], verdict["results"]


def test_killed_run_leaves_workspace_as_written_and_next_run_removes_the_copy(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path)
    before = box.workspace()
    proc = fx.start_blocked(box)
    g1.kill_tree(proc)
    assert box.workspace() == before, "the killed run left the workspace altered; no recover step was run"
    copy = Path(box.log()[-1]["root"])
    assert not fx.inside(copy, box.work), f"the run was in the workspace: {copy}"
    assert copy.is_dir(), "a killed run cannot have removed its copy"
    recorded = "".join(p.read_text(encoding="utf-8", errors="replace")
                       for p in box.gate_dir.rglob("*") if p.is_file())
    recorded = g1.norm(recorded.replace("\\\\", "/"))
    assert any(g1.norm(str(p)) in recorded for p in (copy, copy.parent)), f"{copy} is not recorded under {box.gate_dir}"
    box.mode("pass")
    _proc, verdict = fx.run(box)
    assert verdict["gate_passed"] is True, verdict
    assert not copy.exists(), f"the next run left the dead run's copy behind: {copy}"
    assert box.workspace() == before


def test_copy_failure_runs_no_wrong_version_and_never_alters_the_workspace(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path)
    before = box.workspace()
    refused = box.state / "clone.jsonl"
    _proc, verdict = fx.run(box, TQ_XXVII_FAIL_CLONE=str(refused))
    assert verdict["gate_passed"] is False, f"the work passed although no copy could be made: {verdict}"
    assert g1.jsonl(refused), "git clone --shared was never attempted, so the injected failure was not met"
    assert "copy" in str(verdict["reason"]).lower(), verdict["reason"]
    assert not fx.judged(verdict), verdict["results"]
    assert not [r for r in box.log() if r["altered"]], box.log()
    assert box.workspace() == before


def test_copy_is_removed_after_every_ending_and_a_stuck_copy_is_named(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path)
    for mode, passes in (("pass", True), ("weak", False), ("baseline_fail", False), ("interrupt", False)):
        box.mode(mode)
        box.clear_log()
        trigger = box.state / "interrupt.trigger"
        extra = {"TQ_XXVII_TRIGGER": str(trigger)} if mode == "interrupt" else {}
        _proc, verdict = fx.run(box, **extra)
        roots = sorted({r["root"] for r in box.log()})
        assert roots, f"{mode}: T1 never ran: {verdict}"
        assert not [r for r in roots if fx.inside(r, box.work)], f"{mode}: the run was in the workspace"
        assert verdict["gate_passed"] is passes, (mode, verdict)
        assert not [r for r in roots if os.path.exists(r)], f"{mode}: the copy was left behind: {roots}"
    box.mode("pass")
    refused = box.state / "refused.jsonl"
    _proc, verdict = fx.run(box, TQ_XXVII_STUCK_OUTSIDE=str(box.work), TQ_XXVII_REFUSED=str(refused))
    stuck = fx.noted_folders(refused)
    assert stuck, "no folder outside the workspace holding refresh_config.py was removed"
    said = g1.norm(" ".join(g1.walk_strings(verdict)).replace("\\\\", "/"))
    assert any(g1.norm(path) in said for path in stuck), f"the stuck copy {stuck} is not named in {verdict}"


def test_journal_of_an_older_run_is_still_put_back_into_the_workspace(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    import _wvr_gate as gate_mod

    box = fx.build_box(tmp_path)
    target = box.work / fx.TARGET

    def leave_altered(run_id: str) -> None:
        gate_mod.RunGate(box.work, box.gate_dir / run_id).apply(fx.WV_DROP, {fx.TARGET: fx.ALTERED.encode("utf-8")})
        assert target.read_bytes() != box.as_written

    leave_altered("20260101T000000-1")
    proc, out = g1.run_recover(box)  # recover reads only the folder it runs in
    assert proc.returncode == 0 and out["ok"] is True, out
    assert target.read_bytes() == box.as_written, "the recover step did not put the older journal back"
    leave_altered("20260101T000001-2")
    _proc, verdict = fx.run(box)
    assert target.read_bytes() == box.as_written, "the next run did not put the older journal back"
    assert verdict["gate_passed"] is True, verdict
    records = box.log()
    assert records and not [r["root"] for r in records if fx.inside(r["root"], box.work)], records
