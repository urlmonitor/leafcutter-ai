"""
MODULE: unit_tests/build_orchestration/test_bo_2500e_7_vitest_launch.py
GOAL: Front-end tests are run on Windows as they are on Linux: vitest is started with node on
    the package's own entry file, for the red gate and the done proof alike.

AC: docs/acceptance-criteria/build-orchestration/BO-2500-mechanical-done-proof/BO-2500e-7.yaml

REAL ARTIFACTS: a real node process runs an ES-module stand-in at node_modules/vitest/vitest.mjs
that prints vitest's JSON report shape and keeps its arguments. The script beside it in
node_modules/.bin always fails, so a run that starts it is noticed on every platform. node is
required: without it these tests fail, they never skip.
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
import unit_tests.build_orchestration.test_tq500f3vii_vitest_red_baseline as red

for _name in ("ac_store", "build_orchestration"):
    _dir = str(fx.REPO_ROOT / "scripts" / _name)
    if _dir not in sys.path:
        sys.path.insert(0, _dir)

import _fl_vitest_red  # noqa: E402
import done_proof  # noqa: E402

TITLE = "t — äöü ✓"

_VITEST_MJS = """\
import { writeFileSync } from "node:fs";
const args = process.argv.slice(2);
writeFileSync("argv.json", JSON.stringify(args));
const [status, message] = [@STATUS@, @MESSAGE@];
const files = args.filter((a) => a.endsWith(".ts") && a.startsWith(process.cwd()));  // like vitest: its own project only
console.log(JSON.stringify({ testResults: files.map((name) => ({
  name, status, message: "",
  assertionResults: [{ title: @TITLE@, status, failureMessages: message ? [message] : [] }],
})) }));
"""


def add_vitest(site: Path, *, status: str = "passed", message: str = "") -> Path:
    """Install the stand-in vitest package and an unusable .bin script in *site*; return that script."""
    assert shutil.which("node"), "node is not on PATH; this proof needs it"
    entry = site / "node_modules" / "vitest" / "vitest.mjs"
    entry.parent.mkdir(parents=True)
    source = _VITEST_MJS
    for mark, value in (("@STATUS@", status), ("@MESSAGE@", message), ("@TITLE@", TITLE)):
        source = source.replace(mark, json.dumps(value, ensure_ascii=False))
    entry.write_text(source, encoding="utf-8")
    script = site / "node_modules" / ".bin" / "vitest"
    script.parent.mkdir()
    script.write_bytes(b"#!/bin/sh\nexit 9\n")
    script.chmod(0o755)
    return script


def _site(tmp_path: Path, **report: str) -> tuple[Path, Path]:
    """A web project with the stand-in vitest; ``(site, spec)``."""
    site = tmp_path / "site"
    fx.write(site / "package.json", '{"name":"site"}')
    fx.write(site / "__tests__" / "a.test.ts", 'it("t", () => {});\n')
    add_vitest(site, **report)
    return site, site / "__tests__" / "a.test.ts"


def _argv(site: Path) -> list[str]:
    return json.loads((site / "argv.json").read_text(encoding="utf-8"))


def test_vitest_starts_with_node_and_its_report_is_read(tmp_path: Path):
    # covers: BO-2500e-7
    # angle: discrimination
    # must_catch: revert the fix; start the script in node_modules/.bin when the entry file exists
    site, spec = _site(tmp_path)
    assert done_proof.run_vitest_and_parse([spec], project_dir=site) == {str(spec): "PASSED"}
    assert _argv(site) == ["run", "--reporter=json", str(spec.resolve())]


def test_a_title_with_shell_characters_reaches_vitest_unchanged(tmp_path: Path):
    # covers: BO-2500e-7
    # angle: boundary
    # must_catch: start vitest through a command shell or a .cmd file
    site, spec = _site(tmp_path)
    pattern = '(?:a & b \\| c \\^ %PATH% "quoted" \\\\ <x>)$'
    report, refusal = _fl_vitest_red._launch(site, [spec], name_pattern=pattern)
    assert refusal is None and report is not None, refusal
    argv = _argv(site)
    assert argv[argv.index("--testNamePattern") + 1:] == [pattern]


def test_a_non_ascii_report_is_read(tmp_path: Path):
    # covers: BO-2500e-7
    # angle: boundary
    # must_catch: decode the output with the machine's default encoding
    message = "AssertionError: — ä ✓"
    site, spec = _site(tmp_path, status="failed", message=message)
    code = ("import json, sys; from pathlib import Path; sys.path[:0] = sys.argv[3:]; import _fl_vitest_red as v; "
            "print(json.dumps(v._launch(Path(sys.argv[1]), [Path(sys.argv[2])])))")
    # The child's default encoding is not UTF-8 on any platform: cp1252 on Windows, ASCII on Linux.
    env = {**os.environ, "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C"}
    env.pop("PYTHONIOENCODING", None)
    folders = [str(fx.REPO_ROOT / "scripts" / n) for n in ("ac_store", "build_orchestration")]
    done = subprocess.run([sys.executable, "-c", code, str(site), str(spec), *folders], env=env,
                          capture_output=True, encoding="utf-8", errors="replace", timeout=60, check=False)
    assert done.returncode == 0, done.stderr[-800:]
    report, refusal = json.loads(done.stdout)
    assert refusal is None, refusal
    result = report["testResults"][0]["assertionResults"][0]
    assert (result["title"], result["failureMessages"]) == (TITLE, [message])


def test_without_node_the_red_gate_says_not_judged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # covers: BO-2500e-7
    # angle: failure
    site, spec = _site(tmp_path)
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    report, refusal = _fl_vitest_red._launch(site, [spec])
    assert report is None and "not judged" in str(refusal), (report, refusal)
    with pytest.raises(done_proof.JsRunnerUnavailable):
        done_proof.run_vitest_and_parse([spec], project_dir=site)
    assert not (site / "argv.json").exists()


def test_a_project_without_the_entry_file_uses_the_bin_script(tmp_path: Path):
    # covers: BO-2500e-7
    # angle: boundary
    site, spec = _site(tmp_path)
    shutil.rmtree(site / "node_modules" / "vitest")
    script = site / "node_modules" / ".bin" / "vitest"
    command = done_proof._build_vitest_command(script, {str(spec): str(spec)}, [spec])
    assert command == [str(script), "run", "--reporter=json", str(spec)]


def test_red_gate_cli_judges_a_spec_through_node(tmp_path: Path):
    # covers: BO-2500e-7
    # angle: reachability
    # must_catch: revert the fix
    work = red._build(tmp_path, runner=False)
    add_vitest(work / red.SITE, status="failed", message="AssertionError: expected 1 to be 2")
    verdict = red._gate(work)
    assert verdict["gate_passed"] is True, verdict
    assert [e["nodeid"].replace("\\", "/").endswith(red.SPEC_REL) for e in verdict["red"]] == [True], verdict


@pytest.mark.parametrize("script_in_package", [False, True])
def test_a_vitest_installed_at_the_repository_root_is_used(tmp_path: Path, script_in_package: bool):
    # covers: BO-2500e-7
    # angle: boundary
    # must_catch: look for vitest in the package's own node_modules only
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    script = add_vitest(repo)
    site, spec = repo / "packages" / "site", repo / "packages" / "site" / "a.test.ts"
    fx.write(site / "package.json", '{"name":"site"}')
    fx.write(spec, 'it("t", () => {});\n')
    if script_in_package:  # yarn writes the script beside the package and keeps vitest itself at the root
        own = site / "node_modules" / ".bin" / "vitest"
        own.parent.mkdir(parents=True)
        shutil.copy2(script, own)
    report, refusal = _fl_vitest_red._launch(site, [spec])
    assert refusal is None and report is not None, refusal
    assert done_proof.run_vitest_and_parse([spec], project_dir=site) == {str(spec): "PASSED"}


def test_a_vitest_above_the_repository_is_not_used(tmp_path: Path):
    # covers: BO-2500e-7
    # angle: boundary
    # must_catch: look for vitest above the repository
    add_vitest(tmp_path)
    site, spec = tmp_path / "repo", tmp_path / "repo" / "a.test.ts"
    (site / ".git").mkdir(parents=True)
    fx.write(site / "package.json", '{"name":"site"}')
    fx.write(spec, 'it("t", () => {});\n')
    report, refusal = _fl_vitest_red._launch(site, [spec])
    assert report is None and "node_modules" in str(refusal) and "not judged" in str(refusal), refusal
    with pytest.raises(done_proof.JsRunnerUnavailable):
        done_proof.run_vitest_and_parse([spec], project_dir=site)
