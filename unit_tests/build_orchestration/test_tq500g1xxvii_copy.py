"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxvii_copy.py
GOAL: The wrong-version runs happen in a copy of the code as written, outside the workspace:
    the copy holds the uncommitted work, every alteration is applied only there, the workspace
    is byte for byte unchanged at every moment, and the verdict on a sound test is the same.

AC: docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/TQ-500g-1-xxvii.yaml

REAL ARTIFACTS: the sandbox of _tq500g1xxvii_fixtures (a real git repo with uncommitted work),
the real wrong_version_runner.py and wrong_version_gate.py CLIs, real pytest runs.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1_fixtures as g1
import unit_tests.build_orchestration._tq500g1ix_fixtures as ix
import unit_tests.build_orchestration._tq500g1xxvii_fixtures as fx
import unit_tests.build_orchestration.test_tq500g1xix_vitest_wrong_versions as xix

GATE = xix.GATE


def _assert_all_outside(box: fx.Box, records: list[dict]) -> None:
    assert records, "T1 never reported a run"
    in_workspace = [r["root"] for r in records if fx.inside(r["root"], box.work)]
    assert not in_workspace, f"T1 ran inside the workspace: {in_workspace}"


def test_runs_use_a_copy_holding_uncommitted_and_new_files(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path)
    _proc, verdict = fx.run(box)
    records = box.log()
    _assert_all_outside(box, records)
    first = records[0]  # the run on the code as written
    assert not fx.inside(first["module"], box.work), first["module"]
    assert first["target"] == g1.sha(box.as_written), "the changed, uncommitted file is not in the copy as written"
    assert first["rules"] == g1.sha(fx.RULES.encode("utf-8")), "the new, untracked file is not in the copy"
    assert first["env"] == fx.ENV_TEXT, "the ignored .env is missing in the copy"
    assert first["generated"] is True, "the ignored generated folder is missing in the copy"
    assert first["venv"] is False, "the virtual environment was copied"
    tests = {r["test"] for r in verdict["results"] if r["test"]}
    assert tests == {"fx_tests/test_refresh.py::" + fx.T1}, tests
    assert verdict["gate_passed"] is True, verdict


def test_named_undone_and_load_check_alterations_are_applied_in_the_copy_only(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path)
    loads = box.state / "loads.jsonl"
    reader = ("import hashlib,json,sys\n"
              "d=hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()\n"
              "open(sys.argv[2],'a').write(json.dumps({'module':sys.argv[3],'workspace':d})+chr(10))\n")
    recorder = ("from retry_rules import LABEL\nimport subprocess as _sp, sys as _sys\n"
                f"_sp.run([_sys.executable, '-I', '-S', '-c', {reader!r}, {str(box.work / fx.TARGET)!r}, "
                f"{str(loads)!r}, __file__], check=True)\n")
    declared = [{"path": fx.TARGET, "old": "from retry_rules import LABEL\n", "new": recorder},
                {"path": fx.TARGET, "old": "if refresh_due and retry_due:", "new": "if refresh_due:"}]
    gitfx.write_ac_yaml(box.ac_root, fx.AC_ID, [{
        "name": fx.T1, "must_catch": [fx.WV_DROP], "in_scope_files": [fx.TARGET, "fx_tests/test_refresh.py"],
        "declared_replacements": {fx.WV_DROP: declared}}])  # declared replacements get the load check
    reply = ix.reply_obj([], work_key="tq-9127-work")
    cmd = [sys.executable, str(GATE), "finish", "--work-key", "tq-9127-work", "--reply", "-", "--ac-ids", fx.AC_ID,
           "--ac-root", str(box.ac_root), "--test-root", str(box.work), "--base-ref", box.base_sha]
    proc = subprocess.run(cmd, cwd=box.work, input=json.dumps(reply), capture_output=True, text=True,
                          timeout=600, env=fx.env(box))
    out = g1.parse_json(proc)
    assert out["gate_passed"] is True, out
    as_written = g1.sha(box.as_written)
    seen = g1.jsonl(loads)
    assert len(seen) >= 2, f"the altered module was not executed by both the load check and the run: {seen}"
    assert not [s for s in seen if fx.inside(s["module"], box.work)], f"an altered file was loaded in the workspace: {seen}"
    assert {s["workspace"] for s in seen} == {as_written}, seen
    altered = [r for r in box.log() if r["altered"]]
    assert {r["target"] for r in altered} >= {g1.sha(fx.BASE.encode("utf-8"))}, "the fix undone never ran"
    assert len({r["target"] for r in altered}) == 2, f"expected the named version and the fix undone: {altered}"
    _assert_all_outside(box, altered)
    assert {r["workspace"]["target"] for r in box.log()} == {as_written}, box.log()


def test_vitest_wrong_version_is_caught_in_the_copy_with_node_modules(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: seam
    work, base = xix._build(tmp_path, [{"name": xix.CAUGHT, "must_catch": ["revert the fix"]}])  # noqa: SLF001
    log = tmp_path / "vitest_runs.jsonl"
    binary = xix.standin_script(work)
    loop = "for spec in map(Path, files):\n"
    probe = (loop + "    import subprocess\n"
             "    seen = subprocess.run([sys.executable, '-I', '-S', '-c', 'import sys;print(open(sys.argv[1]).read())', "
             f"{str(work / xix.WIDGET_REL)!r}], capture_output=True, text=True, check=True).stdout.strip()\n"
             "    mod = spec.parent.parent / 'widget.ts'\n"
             f"    with open({str(log)!r}, 'a', encoding='utf-8') as fh:\n"
             "        fh.write(json.dumps({'spec': str(spec.resolve()), 'module': mod.read_text(encoding='utf-8').strip(), "
             "'workspace': seen}) + '\\n')\n")
    fake = binary.read_text(encoding="utf-8")
    assert loop in fake, "the stand-in vitest no longer has the loop this test hooks"
    binary.write_text(fake.replace(loop, probe), encoding="utf-8")
    before = (work / xix.WIDGET_REL).read_bytes()
    verdict = xix._run(work, base)  # noqa: SLF001
    assert [r["result"] for r in xix._rows(verdict, "::" + xix.CAUGHT)] == ["caught"], verdict  # noqa: SLF001
    runs = g1.jsonl(log)
    assert [r for r in runs if r["module"] == "export const value = 1;"], f"the wrong version never ran: {runs}"
    assert not [r["spec"] for r in runs if fx.inside(r["spec"], work)], f"a spec ran inside the workspace: {runs}"
    assert {r["workspace"] for r in runs} == {"export const value = 2;"}, runs
    assert (work / xix.WIDGET_REL).read_bytes() == before


def test_workspace_files_are_as_written_while_a_test_runs_under_a_wrong_version(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path)
    _proc, verdict = fx.run(box)
    records = box.log()
    assert len([r for r in records if r["altered"]]) == 2, f"expected the named version and the fix undone: {records}"
    changed = [(r["altered"], r["workspace"]) for r in records
               if r["workspace"].get("diff") != [] or r["workspace"].get("status_same") is not True]
    assert not changed, f"the workspace differed from the code as written during a run: {changed}"
    assert [r["result"] for r in fx.wrong_rows(verdict, fx.T1)] == ["caught", "caught"], verdict


def test_t1_is_caught_in_the_copy_as_it_was_in_place(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: criterion
    box = fx.build_box(tmp_path)
    _proc, verdict = fx.run(box)
    manifest = json.loads(box.manifest.read_text(encoding="utf-8"))["entries"][0]
    rows = g1.rows(verdict, fx.T1, fx.WV_DROP)
    assert [r["result"] for r in rows] == ["caught"], verdict
    assert rows[0].get("alteration_id") == manifest.get("alteration_id"), rows
    assert verdict["gate_passed"] is True, verdict
    _assert_all_outside(box, [r for r in box.log() if r["altered"]])


def test_runner_cli_runs_in_a_throwaway_copy_end_to_end(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: reachability
    box = fx.build_box(tmp_path)
    proc, verdict = fx.run(box)
    assert proc.returncode == 0 and verdict["gate_passed"] is True, (proc.returncode, verdict)
    records = box.log()
    _assert_all_outside(box, records)
    left = sorted({r["root"] for r in records if os.path.exists(r["root"])})
    assert not left, f"the copy was not removed: {left}"
