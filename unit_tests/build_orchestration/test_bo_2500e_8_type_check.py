"""
MODULE: unit_tests/build_orchestration/test_bo_2500e_8_type_check.py
GOAL: With TypeScript covering tests the green check also needs a clean type check of the web
    project, and its answer carries the compiler's messages.

AC: docs/acceptance-criteria/build-orchestration/BO-2500-mechanical-done-proof/BO-2500e-8.yaml

REAL ARTIFACTS: a real node process runs a CommonJS stand-in at node_modules/typescript/bin/tsc
that shows the settings it is asked for, keeps the arguments of a check and answers it with the
text and exit code of tsc.json. node is required: without it these tests fail, they never skip.
The real compiler is used in test_bo_2500e_8_real_compiler.py.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import unit_tests.build_orchestration._tq500f3i_fixtures as fx
from unit_tests.build_orchestration.test_bo_2500e_7_vitest_launch import add_vitest

import _fl_coverage  # noqa: E402  # on sys.path through the module above

AC_ID = "TQ-94001a-1"
TODAYS_KEYS = {"green", "coverage_ok", "uncovered_ac_ids", "failing_tests"}
ERROR = "x.ts(1,1): error TS2322: Type 'string' is not assignable to type 'number'."

_TSC = """\
const fs = require("node:fs");
const argv = process.argv.slice(2);
if (argv[0] === "--showConfig") {
  const shown = { files: ["./a.ts"], ...JSON.parse(fs.readFileSync(argv[2], "utf-8")) };
  process.stdout.write(JSON.stringify(shown));
  process.exit(0);
}
fs.writeFileSync("argv.json", JSON.stringify(argv));
const answer = JSON.parse(fs.readFileSync("tsc.json", "utf-8"));
process.stdout.write(answer.text);
process.exitCode = answer.code;
"""


def _site(root: Path, *, text: str = "", code: int = 0, folder: str = "site") -> Path:
    """A web project with one covering test and the stand-in compiler."""
    assert shutil.which("node"), "node is not on PATH; this proof needs it"
    site = root / folder
    fx.write(site / "package.json", '{"name":"site"}')
    fx.write(site / "tsconfig.json", "{}")
    fx.write(site / "__tests__" / "a.test.ts", f'it("t", () => {{\n  // covers: {AC_ID}\n}});\n')
    fx.write(site / "node_modules" / "typescript" / "bin" / "tsc", _TSC)
    fx.write(site / "tsc.json", json.dumps({"text": text, "code": code}))
    fx.write_ac_yaml(root / "acs", AC_ID, [{"name": "t"}])
    return site


def _check(root: Path, monkeypatch: pytest.MonkeyPatch, *, failing: tuple[str, ...] = ()) -> dict:
    """The green check of AC_ID on *root* with the test run replaced by its verdict."""
    verdict = {"eligible": not failing, "failing_tests": list(failing)}
    monkeypatch.setattr(_fl_coverage, "verify_done_eligible", lambda ac_id, **kw: verdict)
    return _fl_coverage.verify_green_and_coverage(ac_ids=[AC_ID], test_root=root, ac_root=root / "acs")


def test_the_type_check_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # covers: BO-2500e-8
    # angle: boundary
    # must_catch: run the compiler without --incremental false
    site = _site(tmp_path)
    _check(tmp_path, monkeypatch)
    argv = json.loads((site / "argv.json").read_text(encoding="utf-8"))
    assert argv == ["--noEmit", "--composite", "false", "--incremental", "false",
                    "--declarationMap", "false", "--emitDeclarationOnly", "false", "-p", str((site / "tsconfig.json").resolve())]


@pytest.mark.parametrize(("failing", "code", "green"), [((), 0, True), ((), 2, False), (("a.test.ts",), 0, False)])
def test_green_needs_passing_tests_and_no_type_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failing: tuple[str, ...], code: int, green: bool,
):
    # covers: BO-2500e-8
    # angle: discrimination
    # must_catch: drop the failing-tests condition; drop the type-check condition; the gate always allows
    _site(tmp_path, code=code)  # a compiler that fails without a message is not green either
    answer = _check(tmp_path, monkeypatch, failing=failing)
    assert (answer["green"], answer["coverage_ok"]) == (green, True), answer
    assert bool(answer["type_errors"]) is (code != 0), answer


def test_the_answer_names_the_first_twenty_error_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # covers: BO-2500e-8
    # angle: criterion
    # must_catch: leave the compiler's messages out of the answer
    lines = [f"x.ts({n},1): error TS2322: ä ✓" for n in range(1, 31)]
    _site(tmp_path, text="\n".join(lines) + "\n", code=2)
    assert _check(tmp_path, monkeypatch)["type_errors"] == lines[:20]


@pytest.mark.parametrize(("cause", "named"), [("no compiler", "tsc"), ("no node", "node"), ("too slow", "300")])
def test_a_compiler_that_cannot_run_is_not_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cause: str, named: str,
):
    # covers: BO-2500e-8
    # angle: failure
    # must_catch: treat a compiler that cannot run as no errors
    site = _site(tmp_path)

    def too_slow(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    if cause == "no compiler":
        shutil.rmtree(site / "node_modules" / "typescript")
    elif cause == "no node":
        (tmp_path / "empty").mkdir()
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    else:
        monkeypatch.setattr(subprocess, "run", too_slow)
    answer = _check(tmp_path, monkeypatch)
    assert answer["green"] is False, answer
    assert len(answer["type_errors"]) == 1, answer
    assert "type check" in answer["type_errors"][0] and named in answer["type_errors"][0], answer


@pytest.mark.parametrize("case", ["python test", "typescript test of another requirement", "no tsconfig.json"])
def test_a_python_requirement_gets_todays_answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str):
    # covers: BO-2500e-8
    # angle: seam
    if case == "python test":
        fx.write(tmp_path / "test_a.py", f"def test_a():\n    # covers: {AC_ID}\n    assert True\n")
    else:
        site = _site(tmp_path)
        if case == "no tsconfig.json":
            (site / "tsconfig.json").unlink()
        else:
            fx.write(site / "__tests__" / "a.test.ts", 'it("t", () => {\n  // covers: TQ-94001a-2\n});\n')
    started: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: started.append(a))
    answer = _check(tmp_path, monkeypatch)
    assert set(answer) == TODAYS_KEYS and answer["green"] is True, answer
    assert started == []


def _cli(work: Path) -> dict:
    """The answer of the real green check on *work*, which must not pass."""
    done = subprocess.run(
        [sys.executable, str(fx.GATE_SCRIPT), "verify_green_and_coverage", "--ac-ids", AC_ID,
         "--test-root", str(work), "--ac-root", str(work / "acs")],
        capture_output=True, encoding="utf-8", errors="replace", timeout=120, check=False,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert done.returncode != 0, done.stdout
    return json.loads(done.stdout)


def test_green_check_cli_reports_a_type_error(tmp_path: Path):
    # covers: BO-2500e-8
    # angle: reachability
    work, _sha = fx.make_worktree(tmp_path, {"README.md": "x\n"})
    add_vitest(_site(work, text=ERROR + "\n", code=2))
    answer = _cli(work)
    assert answer["failing_tests"] == [] and answer["coverage_ok"] is True, answer
    assert answer["green"] is False and answer["type_errors"] == [ERROR], answer


def test_two_web_projects_are_both_tested_and_both_checked(tmp_path: Path):
    # covers: BO-2500e-8
    # angle: boundary
    # must_catch: check only the first web project; run every test in the first web project
    work, _sha = fx.make_worktree(tmp_path, {"README.md": "x\n"})
    sites = [_site(work, folder="a"), _site(work, folder="b", text=ERROR + "\n", code=2)]
    for site in sites:
        add_vitest(site)
    answer = _cli(work)
    assert answer["failing_tests"] == [] and answer["coverage_ok"] is True, answer
    assert answer["green"] is False and answer["type_errors"] == [ERROR], answer
    for site in sites:  # tsc's arguments replaced vitest's, so each project was checked
        argv = json.loads((site / "argv.json").read_text(encoding="utf-8"))
        assert argv[-1] == str((site / "tsconfig.json").resolve())


@pytest.mark.parametrize("above_repository", [False, True])
def test_the_compiler_is_found_up_to_the_repository_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, above_repository: bool,
):
    # covers: BO-2500e-8
    # angle: boundary
    # must_catch: look for the compiler in the package's own node_modules only; look above the repository
    site = _site(tmp_path / "repo")
    ((site if above_repository else tmp_path / "repo") / ".git").mkdir()
    shutil.move(site / "node_modules", tmp_path / "repo" / "node_modules")
    answer = _check(tmp_path / "repo", monkeypatch)
    assert answer["green"] is not above_repository, answer
    assert bool(answer["type_errors"]) is above_repository, answer


@pytest.mark.parametrize("above_repository", [False, True])
def test_the_nearest_tsconfig_inside_the_repository_governs_the_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, above_repository: bool,
):
    # covers: BO-2500e-8
    # angle: boundary
    # must_catch: read a tsconfig.json only in the package folder; read one above the repository
    site = _site(tmp_path / "repo", text=ERROR, code=2)
    ((site if above_repository else tmp_path / "repo") / ".git").mkdir()
    for name in ("tsconfig.json", "tsc.json"):
        shutil.move(site / name, tmp_path / "repo" / name)
    answer = _check(tmp_path / "repo", monkeypatch)
    if above_repository:
        assert set(answer) == TODAYS_KEYS and answer["green"] is True, answer
    else:
        assert answer["green"] is False and answer["type_errors"] == [ERROR], answer


@pytest.mark.parametrize(("listed", "unchecked"), [
    (["./scripts/s.ts"], ["a", "b"]), (["./a/x.ts"], ["b"]), (["./a/x.ts", "./b/x.ts"], []),
])
def test_every_package_of_a_shared_tsconfig_needs_a_listed_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listed: list[str], unchecked: list[str],
):
    # covers: BO-2500e-8
    # angle: failure
    # must_catch: call a check of other files clean; look at the first package of a shared tsconfig.json only
    for folder in ("a", "b"):
        (_site(tmp_path, folder=folder) / "tsconfig.json").unlink()
    (tmp_path / ".git").mkdir()
    fx.write(tmp_path / "tsconfig.json", json.dumps({"files": listed}))
    fx.write(tmp_path / "tsc.json", '{"text": "", "code": 0}')
    answer = _check(tmp_path, monkeypatch)
    assert answer["green"] is (not unchecked), answer
    assert len(answer["type_errors"]) == len(unchecked), answer
    for folder, line in zip(unchecked, answer["type_errors"], strict=True):
        assert f"checked nothing in {(tmp_path / folder).resolve()}:" in line, answer


@pytest.mark.parametrize(("asked", "python_passes"), [(AC_ID, True), (AC_ID, False), ("TQ-94001a", False)])
def test_tests_vitest_could_not_judge_are_named_and_never_green(tmp_path: Path, asked: str, python_passes: bool):
    # covers: BO-2500e-7
    # angle: failure
    # must_catch: call the requirement uncovered; stay green without a failing test; lose the failing Python test
    site = _site(tmp_path)
    (site / "tsconfig.json").unlink()
    fx.write(tmp_path / "test_a.py", f"def test_a():\n    # covers: {AC_ID}\n    assert {python_passes}\n")
    fx.write(tmp_path / "pytest.ini", "[pytest]\n")
    fx.write_ac_yaml(tmp_path / "acs", "TQ-94001a", [], covered_by=[AC_ID])
    answer = _fl_coverage.verify_green_and_coverage(
        ac_ids=[asked], test_root=tmp_path, ac_root=tmp_path / "acs")
    assert answer["green"] is False, answer
    assert answer["uncovered_ac_ids"] == [] and answer["coverage_ok"] is True, answer
    assert [n.rsplit("::", 1)[-1] for n in answer["failing_tests"]] == ([] if python_passes else ["test_a"]), answer
    assert len(answer["not_judged"]) == 1, answer
    assert "not judged" in answer["not_judged"][0] and "vitest" in answer["not_judged"][0], answer
