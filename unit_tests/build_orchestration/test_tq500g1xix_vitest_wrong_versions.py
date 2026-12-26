"""
MODULE: unit_tests/build_orchestration/test_tq500g1xix_vitest_wrong_versions.py
GOAL: The wrong-version runs find a declared vitest test by its it()/test() title and hold it
    to its wrong versions under vitest, with a name filter; undeclared, untitled and absent
    names are still refused, and a runner that cannot start leaves the tests not run.

AC: docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/TQ-500g-1-xix.yaml

REAL ARTIFACTS: a real git origin + clone, the real wrong_version_runner.py and
wrong_version_gate.py CLIs, a real AC store written by yaml.safe_dump, a reply written by
json.dumps. Node is not a dependency of this repository, so ``node_modules/.bin/vitest`` is a
small executable stand-in that reads each spec's it("...") calls, honours --testNamePattern
against the full name (describe titles + test title, as vitest does) and prints vitest's JSON
reporter shape: a test whose body expects ``value`` to be N passes when ../widget exports N, a
test that expects ``true`` always passes, and a spec whose import does not resolve, or whose
widget does not transform (no ``value = N`` in it), fails to load as it does under vitest.
Every argv it receives is appended to ``argv.jsonl`` beside the repository (it runs in the
throwaway copy, TQ-500g-1-xxvii, which is removed after the run). Windows cannot start a script
without an extension, so there ``.bin/vitest`` is pip's launcher running ``vitest_standin.py``.

BEFORE THE FIX: every declared vitest name came back "declared test not found" (the runner's
reader scanned .py files only and named no TypeScript test), so the gate stopped "unfinished".
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as fx
import unit_tests.build_orchestration._tq500g1_fixtures as g1

_SCRIPTS = str(fx.REPO_ROOT / "scripts" / "build_orchestration")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import _wvr_scope as scope_mod  # noqa: E402
import _wvr_vitest as vt  # noqa: E402

AC_ID = "TQ-94101a-1"
CAUGHT, WEAK, UNDECLARED = "test_value_is_two", "test_always_defined", "test_not_declared"
SPEC_REL = "site/__tests__/widget.spec.ts"
WIDGET_REL = "site/widget.ts"
GATE = fx.REPO_ROOT / "scripts" / "build_orchestration" / "wrong_version_gate.py"
NOT_FOUND = "declared test not found"

_FAKE_VITEST = r'''#!/usr/bin/env python3
import json, re, sys
from pathlib import Path

args = sys.argv[1:]
with open(@ARGV_LOG@, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\n")
pattern = args[args.index("--testNamePattern") + 1] if "--testNamePattern" in args else None
files = [a for a in args if a.endswith((".ts", ".tsx"))]
results = []
for spec in map(Path, files):
    text = spec.read_text(encoding="utf-8")
    module = spec.parent.parent / "widget.ts"
    if not module.exists():
        results.append({"name": str(spec), "status": "failed", "assertionResults": [],
                        "message": 'Error: Failed to resolve import "../widget". Does the file exist?'})
        continue
    found = re.search(r"value = (\d+)", module.read_text(encoding="utf-8"))
    if found is None:
        results.append({"name": str(spec), "status": "failed", "assertionResults": [],
                        "message": "Error: Transform failed with 1 error: widget.ts: ERROR: Unexpected \"<<\""})
        continue
    value = int(found.group(1))
    suite = (re.search(r'describe\("([^"]+)"', text) or [None, ""])[1]
    tests = []
    for title, body in re.findall(r'it\(["`]([^"`]+)["`], \(\) => \{(.*?)\n  \}\);', text, re.S):
        full = f"{suite} {title}".strip()
        if pattern is not None and not re.search(pattern, full):
            tests.append({"title": title, "fullName": full, "status": "skipped", "failureMessages": []})
            continue
        want = re.search(r"expect\(value\)\.toBe\((\d+)\)", body)
        ok = want is None or int(want.group(1)) == value
        msgs = [] if ok else [f"AssertionError: expected {value} to be {want.group(1)}"]
        tests.append({"title": title, "fullName": full, "ancestorTitles": [suite],
                      "status": "passed" if ok else "failed", "failureMessages": msgs})
    failed = any(t["status"] == "failed" for t in tests)
    results.append({"name": str(spec), "status": "failed" if failed else "passed", "message": "",
                    "assertionResults": tests})
print(json.dumps({"numTotalTestSuites": len(results), "testResults": results}))
'''

_SPEC = '''import { describe, expect, it } from "vitest";
import { value } from "../widget";

describe("Widget", () => {
  it("test_value_is_two", () => {
    // covers: @AC@
    expect(value).toBe(2);
  });

  it(`test_always_defined`, () => {
    // covers: @AC@
    expect(true).toBe(true);
  });

  it("test_not_declared", () => {
    // covers: @AC@
    expect(value).toBe(2);
  });

  // covers: @AC@
  const helper = (x: number) => x;

  it("test_orphan_tag_above_helper", () => {
    expect(helper(value)).toBe(2);
  });

  it(`test_${"interpolated"}`, () => {
    // covers: @AC@
    expect(value).toBe(2);
  });
});
'''


_WINDOWS_MAIN = (
    "import runpy, sys\nfrom pathlib import Path\n"
    "runpy.run_path(str(Path(sys.argv[0]).resolve().with_name('vitest_standin.py')), run_name='__main__')\n")


def standin_script(work: Path) -> Path:
    """The Python source of the stand-in vitest of *work*."""
    return work / "site" / "node_modules" / ".bin" / ("vitest_standin.py" if os.name == "nt" else "vitest")


def _windows_launcher() -> bytes:
    """A real executable for ``.bin/vitest``: pip's vendored launcher, a shebang and a zip that runs the script."""
    pip = importlib.util.find_spec("pip")
    assert pip is not None and pip.origin is not None, "pip, whose launcher the stand-in uses, is not installed"
    stub = Path(pip.origin).parent / "_vendor" / "distlib" / "t64.exe"
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("__main__.py", _WINDOWS_MAIN)
    return stub.read_bytes() + f'#!"{sys.executable}"\r\n'.encode() + archive.getvalue()


def _build(tmp: Path, test_spec: list[dict], *, runner: bool = True) -> tuple[Path, str]:
    """Repo whose base exports value 1 from site/widget.ts; the work (uncommitted) makes it 2 and adds the spec."""
    base = {".gitignore": "node_modules/\n", "site/package.json": json.dumps({"name": "site"}) + "\n",
            WIDGET_REL: "export const value = 1;\n"}
    work, base_sha = fx.make_worktree(tmp, base)
    (work / WIDGET_REL).write_text("export const value = 2;\n", encoding="utf-8")
    spec = work / SPEC_REL
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text(_SPEC.replace("@AC@", AC_ID), encoding="utf-8")
    fx.write_ac_yaml(work / "docs" / "acceptance-criteria", AC_ID, test_spec)
    if runner:
        binary = work / "site" / "node_modules" / ".bin" / "vitest"
        binary.parent.mkdir(parents=True, exist_ok=True)
        standin_script(work).write_text(_FAKE_VITEST.replace("@ARGV_LOG@", repr(str(_argv_log(work)))), encoding="utf-8")
        if os.name == "nt":
            binary.write_bytes(_windows_launcher())
        binary.chmod(binary.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return work, base_sha


def _run(work: Path, base_sha: str) -> dict:
    cmd = [sys.executable, str(g1.RUNNER), "run", "--ac-ids", AC_ID, "--test-root", str(work),
           "--ac-root", str(work / "docs" / "acceptance-criteria"), "--base-ref", base_sha]
    proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=300, env=g1._env())  # noqa: SLF001
    return g1.parse_json(proc)


def _argv_log(work: Path) -> Path:
    return work.parent / "argv.jsonl"


def _argv(work: Path) -> list[list[str]]:
    log = _argv_log(work)
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def _rows(verdict: dict, title: str) -> list[dict]:
    return [r for r in verdict["results"] if str(r["test"]).endswith(title)]


def test_declared_vitest_title_is_found_and_caught_under_the_fix_undone(tmp_path: Path):
    # covers: TQ-500g-1-xix
    work, base = _build(tmp_path, [{"name": CAUGHT, "must_catch": ["revert the fix"]}])
    verdict = _run(work, base)
    assert not [r for r in verdict["results"] if NOT_FOUND in r["detail"]], verdict["results"]
    assert [(r["wrong_version"], r["result"]) for r in _rows(verdict, "::" + CAUGHT)] == [("the fix undone", "caught")], verdict
    assert verdict["gate_passed"] is True, verdict
    patterns = [a[a.index("--testNamePattern") + 1] for a in _argv(work)]
    assert patterns == ["(?:test_value_is_two)$"] * 2, patterns  # the baseline, then the fix undone: only the declared title
    assert [r["result"] for r in _rows(verdict, "::" + UNDECLARED)] == ["not_in_scope"], verdict["results"]


def test_vitest_test_that_passes_under_the_fix_undone_is_a_survivor(tmp_path: Path):
    # covers: TQ-500g-1-xix
    work, base = _build(tmp_path, [{"name": WEAK, "must_catch": ["revert the fix"]}])
    verdict = _run(work, base)
    assert verdict["gate_passed"] is False, verdict
    assert verdict["reason"] == "survivor", verdict
    assert [s["test"].rsplit("::", 1)[-1] for s in verdict["survivors"]] == [WEAK, ""], verdict["survivors"]


def test_untitled_or_absent_declared_names_are_still_refused(tmp_path: Path):
    # covers: TQ-500g-1-xix
    names = ["test_orphan_tag_above_helper", "test_interpolated", "test_absent_from_the_file"]
    work, base = _build(tmp_path, [{"name": n, "must_catch": ["revert the fix"]} for n in names])
    verdict = _run(work, base)
    refused = sorted(r["test"] for r in verdict["results"] if NOT_FOUND in r["detail"])
    assert refused == sorted(names), verdict["results"]
    assert verdict["gate_passed"] is False and verdict["reason"] == "unfinished", verdict


def test_unlaunchable_vitest_leaves_the_tests_not_run(tmp_path: Path):
    # covers: TQ-500g-1-xix
    work, base = _build(tmp_path, [{"name": CAUGHT, "must_catch": ["revert the fix"]}], runner=False)
    verdict = _run(work, base)
    rows = _rows(verdict, "::" + CAUGHT)
    assert rows and all(r["result"] == "not_run" and "node_modules" in r["detail"] for r in rows), verdict["results"]
    assert verdict["gate_passed"] is False, verdict


def test_finish_holds_a_vitest_test_to_a_prepared_wrong_version(tmp_path: Path):
    # covers: TQ-500g-1-xix
    name = "the widget exports one again"
    work, base = _build(tmp_path, [{"name": CAUGHT, "must_catch": [name]}])
    reply = {"work_key": "xix-work", "anomalies": [], "entries": [
        {"name": name, "status": "prepared", "reason": None,
         "replacements": [{"path": WIDGET_REL, "old": "value = 2", "new": "value = 1"}]}]}
    cmd = [sys.executable, str(GATE), "finish", "--work-key", "xix-work", "--reply", "-", "--ac-ids", AC_ID,
           "--ac-root", str(work / "docs" / "acceptance-criteria"), "--test-root", str(work), "--base-ref", base]
    proc = subprocess.run(cmd, cwd=work, input=json.dumps(reply), capture_output=True, text=True, timeout=600,
                          env=g1._env())  # noqa: SLF001
    out = g1.parse_json(proc)
    assert out["gate_passed"] is True, out
    caught = [(r["wrong_version"], r["result"]) for r in _rows(out["verdict"], "::" + CAUGHT)]
    assert caught == [(name, "caught"), ("the fix undone", "caught")], out["verdict"]["results"]


def test_title_attribution_rules():
    # covers: TQ-500g-1-xix
    text = (
        'it.only("plain", () => {\n'            # 1
        "  // covers: A\n"                       # 2
        '  expect(f("(")).toMatch(/\\)\'/);\n'   # 3  a paren in a string, a quote and paren in a regex
        "});\n"                                  # 4
        "// covers: A\n"                         # 5  directly above the next call
        "test('it\\'s', async () => {\n"         # 6
        "  it(`inner`, () => {});\n"             # 7  nested call: its own title
        "  /* ) */ const x = 1 / 2;\n"           # 8  a paren in a block comment, a division
        "});\n"                                  # 9
        "// covers: A\n"                         # 10 not directly above: a code line follows
        "const y = 1;\n"                         # 11
        "it(`t_${y}`, () => {\n"                 # 12 interpolated: no title
        "  // covers: A\n"                       # 13
        "});\n"                                  # 14
    )
    lines = vt.titles_by_line(text)
    assert [lines.get(n) for n in range(1, 15)] == [
        "plain", "plain", "plain", "plain", "it's", "it's", "inner", "it's", "it's",
        None, None, None, None, None,
    ], lines
    assert vt.name_pattern(["a.b (c)", "a.b (c)", "x|y"]) == r"(?:a\.b \(c\)|x\|y)$"


def test_spec_tsx_is_a_test_path():
    # covers: TQ-500g-1-xix
    assert scope_mod.is_test_path("site/components/Widget.spec.tsx", None) is True
    assert scope_mod.is_test_path("site/components/Widget.tsx", None) is False
