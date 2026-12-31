"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxv_progress_lines.py
GOAL: RED tests for TQ-500g-1-xxv: while it runs, the gate says on its error stream which step and
    which test file it is on; standard output stays one JSON object; no line carries alteration text.
BUSINESS CONTEXT: A silent 25-minute finish step cannot be told from a hung one. The heartbeat test,
    which is deliberately slow, lives in its own file (test_tq500g1xxv_heartbeat.py).
ARCHITECTURE: Every test drives the real CLIs as subprocesses on the sandboxes of
    _tq500g1xxv_fixtures.py, which documents the line wording these tests pin.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import yaml

import unit_tests.build_orchestration._tq500g1xxv_fixtures as p
import unit_tests.build_orchestration._tq500g3i_fixtures as sfx


def test_each_step_writes_a_start_and_an_end_line(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: criterion
    repo = p.fix_repo(tmp_path)
    proc, _out = p.passed_finish(repo)
    for step in p.STEPS:
        p.assert_start_and_end(proc.stderr, step)
    lines = proc.stderr.splitlines()
    totals: set[str] = set()
    for number, name in enumerate(p.NAMES, start=1):
        for word in ("start", "end"):
            found = p.find(lines, re.escape(name), rf"\b{number} of \d+\b", rf"\b{word}\b")
            assert found, f"no {word!r} line for wrong version {number} {name!r}: {proc.stderr[-1500:]!r}"
            totals.update(n for ln in found for n in re.findall(rf"\b{number} of (\d+)\b", ln))
    assert len(totals) == 1 and totals <= {"3", "4"}, f"the named wrong versions share no one total: {totals}"


def test_each_test_file_start_is_announced(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: discrimination
    repo = p.fix_repo(tmp_path)
    proc, _out = p.passed_finish(repo)
    lines = proc.stderr.splitlines()
    starts = [i for i, ln in enumerate(lines) if p.find([ln], "sweep", r"\bstart\b")]
    ends = [i for i, ln in enumerate(lines) if p.find([ln], "sweep", r"\bend\b")]
    assert starts and ends, f"no sweep start/end lines: {proc.stderr[-1500:]!r}"
    during = lines[starts[0] + 1:ends[-1]]
    for mine, other in ((r"test_a\.py", r"test_b\.py"), (r"test_b\.py", r"test_a\.py")):
        own = [ln for ln in p.find(during, mine) if not p.find([ln], other)]
        assert own, f"no line of its own names {mine} during the sweep: {during}"


def test_lines_can_be_read_while_the_gate_is_still_running(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: discrimination
    release = tmp_path / "release"
    body = ("    import os, time\n"
            "    deadline = time.monotonic() + 90\n"
            f"    while not os.path.exists({str(release)!r}) and time.monotonic() < deadline:\n"
            "        time.sleep(0.2)\n")
    repo = p.slow_repo(tmp_path, body)
    live = p.Live(p.finish_cmd(repo, ac_ids=None), repo, {p.TIMEOUT_ENV: "300"})
    try:
        deadline = time.monotonic() + 30
        seen = False
        while time.monotonic() < deadline and live.proc.poll() is None and not seen:
            texts = live.texts()
            seen = bool(p.find(texts, "sweep", r"\bstart\b")) and bool(p.find(texts, r"test_b\.py"))
            time.sleep(0.2)
        assert seen, f"within 30 s no sweep start and test_b.py line arrived: {live.texts()[-20:]}"
        assert live.proc.poll() is None, "the gate had already ended when the lines arrived"
        release.write_text("go", encoding="utf-8")
        assert live.wait(300) == 0, (live.stdout_text(), live.texts()[-20:])
    finally:
        release.write_text("go", encoding="utf-8")
        live.close()


def _one_json(proc) -> None:
    """The whole stripped stdout is one JSON object with no progress line inside."""
    try:
        parsed = json.loads(proc.stdout.strip())
    except ValueError as exc:
        raise AssertionError(f"stdout is not exactly one JSON object: {proc.stdout[:600]!r}") from exc
    assert isinstance(parsed, dict), parsed
    assert len(proc.stdout.strip().splitlines()) == 1, f"stdout holds more than one line: {proc.stdout[:600]!r}"


def test_stdout_holds_exactly_one_json_object(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: discrimination
    repo = p.fix_repo(tmp_path)
    proc, out = p.passed_finish(repo)
    _one_json(proc)
    p.assert_start_and_end(proc.stderr, "sweep")  # the lines exist, so their absence on stdout means something
    check = p.run([sys.executable, str(sfx.SWEEP), "check", "--test-root", str(repo.root), "--base-ref", "HEAD"], repo)
    _one_json(check)
    assert p.find(check.stderr.splitlines(), r"test_b\.py"), f"check alone names no file: {check.stderr[-800:]!r}"
    runner = p.run([sys.executable, str(p.RUNNER), "run", "--ac-ids", p.AC_ID, "--test-root", str(repo.root),
                    "--ac-root", str(repo.ac_root), "--base-ref", "HEAD",
                    "--alterations", out["writer"]["manifest_path"]], repo)
    _one_json(runner)
    assert p.find(runner.stderr.splitlines(), re.escape(p.W2), r"\b2 of \d+\b"), (
        f"the runner alone announces no wrong version: {runner.stderr[-800:]!r}")


def test_no_progress_line_holds_alteration_text(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: discrimination
    repo = p.fix_repo(tmp_path)
    progress = tmp_path / "progress.log"
    proc, _out = p.passed_finish(repo, {p.PROGRESS_ENV: str(progress)})
    assert progress.is_file(), f"no progress file at the path given in {p.PROGRESS_ENV}"
    written = progress.read_text(encoding="utf-8")
    for label, text in (("error stream", proc.stderr), ("progress file", written)):
        for name in p.NAMES:
            assert name in text, f"{name!r} is not announced on the {label}: {text[-800:]!r}"
        for forbidden in (*p.MARKERS, *p.OLD_LINES, "@@ ", "--- a/", "+++ b/"):
            assert forbidden not in text, f"alteration text {forbidden!r} on the {label}"


def test_finish_cli_reports_progress_end_to_end(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: reachability
    repo = p.fix_repo(tmp_path)
    proc, out = p.passed_finish(repo)
    assert proc.returncode == 0 and json.loads(proc.stdout.strip()) == out
    for step in p.STEPS:
        p.assert_start_and_end(proc.stderr, step)


def _declare_first_wrong_version(repo) -> None:
    """Declare W1's replacement in the AC record, so the writer runs its holder test itself."""
    path = repo.ac_root / f"{p.AC_ID}.yaml"
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["test_spec"][0]["declared_replacements"] = {
        p.W1: [{"path": "calc.py", "old": p.OLD_LINES[0], "new": "return a"}]}
    path.write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")


def test_each_test_file_start_is_announced_during_the_preparation(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: discrimination
    repo = p.fix_repo(tmp_path)
    _declare_first_wrong_version(repo)
    proc, _out = p.passed_finish(repo)
    lines = proc.stderr.splitlines()
    starts = [i for i, ln in enumerate(lines) if p.find([ln], r"^gate progress: preparation start \|")]
    ends = [i for i, ln in enumerate(lines) if p.find([ln], r"^gate progress: preparation end \|")]
    assert len(starts) == 1 and len(ends) == 1, f"not one start and one end line: {proc.stderr[-1500:]!r}"
    during = lines[starts[0] + 1:ends[0]]
    assert p.find(during, r"preparation file start", r"test_a\.py"), (
        f"no file-start line during the preparation: {during}")


def test_each_test_file_start_is_announced_while_the_owed_list_is_planned(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: discrimination
    repo = p.fix_repo(tmp_path)
    _declare_first_wrong_version(repo)
    listed = p.run([sys.executable, str(p.ix.WRITER), "list", "--work-key", p.WORK_KEY, "--ac-ids", p.AC_ID,
                    "--ac-root", str(repo.ac_root), "--test-root", str(repo.root), "--base-ref", "HEAD"], repo)
    _one_json(listed)
    assert listed.returncode == 0, (listed.stdout, listed.stderr[-800:])
    assert p.find(listed.stderr.splitlines(), r"preparation file start", r"test_a\.py"), (
        f"list runs the holder test without naming its file: {listed.stderr[-800:]!r}")


def test_each_test_file_start_is_announced_without_the_gate_folder_on_the_path(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: discrimination
    seen = tmp_path / "seen.txt"
    # The run inside the step records whether it can import a module that only the gate folder holds.
    body = ("    import importlib.util\n"
            f"    with open({str(seen)!r}, 'a', encoding='utf-8') as fh:\n"
            "        fh.write(f\"{importlib.util.find_spec('_wvr_scope') is not None}\\n\")\n")
    repo = p.slow_repo(tmp_path, body)
    check = p.run([sys.executable, str(sfx.SWEEP), "check", "--test-root", str(repo.root), "--base-ref", "HEAD"], repo,
                  extra_env={"PYTHONPATH": ""})
    _one_json(check)
    assert check.returncode == 0, (check.stdout, check.stderr[-800:])
    assert seen.is_file(), f"test_b.py did not run inside the sweep step: {check.stderr[-800:]!r}"
    assert set(seen.read_text(encoding="utf-8").split()) == {"False"}, (
        "a test run inside a step can import a module that exists only in scripts/build_orchestration/")
    assert p.find(check.stderr.splitlines(), r"sweep file start", r"test_b\.py"), (
        f"no file-start line for test_b.py: {check.stderr[-800:]!r}")
