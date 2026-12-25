"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxvii_findings.py
GOAL: One test per confirmed review finding on which code a test read, on naming a copy that
    cannot be removed, and on environment variables that lead back into the workspace.

AC: docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/TQ-500g-1-xxvii.yaml

REAL ARTIFACTS: the sandbox of _tq500g1xxvii_fixtures, the real runner and writer CLIs, real
pytest runs; faults are injected into the CLI process by the sandbox's sitecustomize.py.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1_fixtures as g1
import unit_tests.build_orchestration._tq500g1xxvii_fixtures as fx

WRITER = g1.REPO_ROOT / "scripts" / "build_orchestration" / "wrong_version_writer.py"

# Passes as written and on the base content (which has no LABEL); fails only on the named drop.
_SOUND = '    assert not (hasattr(rc, "LABEL") and rc.refresh_config(True, False) == "refresh")\n'
_UNDONE = ("import sys\nfrom pathlib import Path\n\nsys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n"
           "import refresh_config as rc\n\n\n"
           "def test_u1_retry_gate():\n    # covers: @AC@\n" + _SOUND + "\n\n"
           "def test_u2_reads_the_workspace_readme():\n    # covers: @AC@\n"
           '    assert Path(@WORK@, "README.md").read_text(encoding="utf-8").startswith("sandbox")\n' + _SOUND)

_CACHED = '''\
import sys


def test_a_imports_from_the_workspace():
    # covers: @AC@
    sys.path.insert(0, @WORK@)
    from refresh_config import refresh_config
    assert refresh_config(True, False) == "skip"


def test_b_uses_the_cached_module():
    # covers: @AC@
    from refresh_config import refresh_config
    assert refresh_config(True, False) == "skip"
'''

_LOADS = {
    "reads_the_file": '''\
    ns = {}
    exec(Path(@WORK@, "refresh_config.py").read_text(encoding="utf-8"), ns)
    return ns["refresh_config"](True, False)
''',
    "starts_a_process": '''\
    code = ("import sys; sys.path.insert(0, sys.argv[1]); ns = {}; "
            "exec(open(sys.argv[1] + '/refresh_config.py').read(), ns); print(ns['refresh_config'](1, 0))")
    return subprocess.run([sys.executable, "-I", "-S", "-c", code, @WORK@], capture_output=True, text=True,
                          check=True).stdout.strip()
''',
}
_FIXTURE = '''\
import subprocess, sys
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def decision():
@LOAD@

def test_a_first_user(decision):
    # covers: @AC@
    assert decision == "skip"


def test_b_later_user(decision):
    # covers: @AC@
    assert decision == "skip"
'''

_ENV_TEST = '''\
import json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from refresh_config import refresh_config
LOG = Path(@WORK@).parent / "state" / "envlog.jsonl"


def test_env_as_seen_by_the_test():
    # covers: @AC@
    seen = {name: os.environ.get(name) for name in os.environ["TQ_SEEN_NAMES"].split(",")}
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"root": str(ROOT), "env": seen}) + "\\n")
    assert refresh_config(True, False) == "skip"
'''


def _spec(*names: str) -> list[dict]:
    return [{"name": n, "must_catch": [fx.WV_DROP]} for n in names]


def _holds_both(*names: str) -> list[dict]:
    """Entries naming the fix undone too: it is not traced, so a false survivor shows as ``survived`` there."""
    return [{"name": n, "must_catch": [fx.WV_DROP, g1.WV_UNDONE]} for n in names]


def test_workspace_read_under_an_unheld_fix_undone_stops_the_gate_with_an_invalid_row(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    names = ("test_u1_retry_gate", "test_u2_reads_the_workspace_readme")
    box = fx.build_box(tmp_path, tests={"test_undone.py": _UNDONE}, spec=_spec(*names))
    fx.wb(box.work / "README.md", "sandbox, changed by the work\n")  # the fix undone alters it too
    _proc, verdict = fx.run(box)
    for name in names:
        assert [r["result"] for r in g1.rows(verdict, name, fx.WV_DROP)] == ["caught"], verdict["results"]
    assert verdict["gate_passed"] is False, f"a workspace read under the fix undone passed the gate: {verdict}"
    rows = g1.rows(verdict, names[1], g1.WV_UNDONE)
    assert [r["result"] for r in rows] == ["invalid"], verdict["results"]


def test_later_test_using_a_module_cached_from_the_workspace_is_invalid(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    names = ("test_a_imports_from_the_workspace", "test_b_uses_the_cached_module")
    box = fx.build_box(tmp_path, tests={"test_cached.py": _CACHED}, spec=_holds_both(*names))
    _proc, verdict = fx.run(box)
    for name in names:
        rows = fx.wrong_rows(verdict, name)
        assert rows and {r["result"] for r in rows} == {"invalid"}, (name, [(r["wrong_version"], r["result"]) for r in rows])
    assert verdict["gate_passed"] is False, verdict


@pytest.mark.parametrize("load", sorted(_LOADS))
def test_later_test_using_a_module_fixture_that_looked_at_the_workspace_is_not_survived(tmp_path: Path, load: str):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    names = ("test_a_first_user", "test_b_later_user")
    box = fx.build_box(tmp_path, tests={"test_fixture.py": _FIXTURE.replace("@LOAD@", _LOADS[load])}, spec=_holds_both(*names))
    _proc, verdict = fx.run(box)
    for name in names:
        rows = fx.wrong_rows(verdict, name)
        assert rows and {r["result"] for r in rows} == {"invalid"}, (name, [(r["wrong_version"], r["result"]) for r in rows])
    assert verdict["gate_passed"] is False, verdict


def _stuck_env(box: fx.Box, **extra: str) -> dict:
    return {"TQ_XXVII_STUCK_OUTSIDE": str(box.work), "TQ_XXVII_REFUSED": str(box.state / "refused.jsonl"), **extra}


def _refused(box: fx.Box) -> list[str]:
    return fx.noted_folders(box.state / "refused.jsonl")


def _assert_named(printed: dict, folders: list[str]) -> None:
    said = g1.norm(" ".join(g1.walk_strings(printed)).replace("\\\\", "/"))
    try:
        missing = [f for f in folders if g1.norm(f) not in said]
        assert folders and not missing, f"the copy that stayed, {missing}, is not named in {printed}"
    finally:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.parametrize("error", ["RuntimeError", "KeyboardInterrupt"])
def test_stuck_copy_is_named_when_the_runner_ends_by_an_error_or_interrupt(tmp_path: Path, error: str):
    # covers: TQ-500g-1-xxvii
    # angle: failure
    box = fx.build_box(tmp_path)
    raised = box.state / "raised.jsonl"
    _proc, verdict = fx.run(box, **_stuck_env(box, TQ_XXVII_RAISE=error, TQ_XXVII_RAISED=str(raised)))
    assert g1.jsonl(raised) == [error] and error in str(verdict["reason"]), verdict
    assert verdict["gate_passed"] is False, verdict
    _assert_named(verdict, _refused(box))


def test_stuck_copy_of_the_list_steps_load_check_is_named(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: failure
    box = fx.build_box(tmp_path)
    repl = [{"path": fx.TARGET, "old": "if refresh_due and retry_due:", "new": "if refresh_due:"}]
    gitfx.write_ac_yaml(box.ac_root, fx.AC_ID, [{
        "name": fx.T1, "must_catch": [fx.WV_DROP], "in_scope_files": [fx.TARGET, "fx_tests/test_refresh.py"],
        "declared_replacements": {fx.WV_DROP: repl}}])
    cmd = [sys.executable, str(WRITER), "list", "--work-key", "tq-9127-work", "--ac-ids", fx.AC_ID,
           "--ac-root", str(box.ac_root), "--test-root", str(box.work), "--base-ref", box.base_sha]
    proc = subprocess.run(cmd, cwd=box.work, capture_output=True, text=True, timeout=600,
                          env=fx.env(box, **_stuck_env(box)))
    out = g1.parse_json(proc)
    assert out["error"] is None and out["decisions"], out
    _assert_named(out, _refused(box))


@pytest.mark.parametrize("surface", ["recover", "next_run"])
def test_stuck_leftover_of_a_killed_run_is_named(tmp_path: Path, surface: str):
    # covers: TQ-500g-1-xxvii
    # angle: failure
    box = fx.build_box(tmp_path)
    g1.kill_tree(fx.start_blocked(box))
    leftover = os.path.realpath(Path(box.log()[-1]["root"]).parent)
    assert not fx.inside(leftover, box.work) and os.path.isdir(leftover), leftover
    box.mode("pass")
    extra = _stuck_env(box, TQ_XXVII_STUCK_ONLY=leftover)
    if surface == "recover":
        cmd = [sys.executable, str(g1.RUNNER), "recover", "--test-root", str(box.work)]
        proc = subprocess.run(cmd, cwd=box.work, capture_output=True, text=True, timeout=180, env=fx.env(box, **extra))
        printed = g1.parse_json(proc)
    else:
        _proc, printed = fx.run(box, **extra)
    assert _refused(box) and os.path.isdir(leftover), "the leftover copy's removal was never refused"
    _assert_named(printed, [leftover])


def _env_box(tmp_path: Path) -> fx.Box:
    return fx.build_box(tmp_path, tests={"test_env.py": _ENV_TEST}, spec=_spec("test_env_as_seen_by_the_test"))


def _seen_by_the_test(box: fx.Box, values: dict[str, str]) -> list[dict]:
    """Run the runner with *values* in its environment; return what each run of the test saw."""
    _proc, verdict = fx.run(box, TQ_SEEN_NAMES=",".join(values), **values)
    log = box.state / "envlog.jsonl"
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert records and not [r for r in records if fx.inside(r["root"], box.work)], verdict
    return records


def test_environment_paths_into_the_workspace_do_not_reach_the_test_process(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = _env_box(tmp_path)
    outside = str(box.root / "elsewhere")
    os.makedirs(outside)
    records = _seen_by_the_test(box, {
        "TQ_OUT_FILE": str(box.work / "not_yet" / "out.log"),
        "NODE_PATH": os.pathsep.join([str(box.work / "generated"), outside]),
        "TQ_PATH_LIST": os.pathsep.join([outside, str(box.work / "generated")])})
    leaked = {(key, entry) for r in records for key, value in r["env"].items() if value
              for entry in value.split(os.pathsep) if fx.inside(entry, box.work)}
    assert not leaked, f"variables still point at the workspace: {sorted(leaked)}"
    for record in records:
        for key in ("NODE_PATH", "TQ_PATH_LIST"):
            assert outside in (record["env"][key] or "").split(os.pathsep), f"{key} lost its outside entry: {record}"


def test_url_value_keeps_its_scheme_and_slashes_and_points_into_the_copy(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = _env_box(tmp_path)
    work = Path(os.path.realpath(box.work)).as_posix()
    untouched = {"TQ_OTHER_DB_URL": "sqlite:////var/tmp/elsewhere/db.sqlite",
                 "TQ_HTTP_URL": "https://user:pw@example.com:443//a//b?c=d:e"}
    records = _seen_by_the_test(box, {"DATABASE_URL": f"sqlite:///{work}/db.sqlite", **untouched})
    for record in records:
        seen = record["env"]
        wanted = f"sqlite:///{Path(record['root']).as_posix()}/db.sqlite"
        assert (seen["DATABASE_URL"] or "").replace("\\", "/") == wanted, f"wanted {wanted}, got {seen['DATABASE_URL']}"
        assert {name: seen[name] for name in untouched} == untouched, "a URL naming no workspace path was changed"


def test_missing_file_under_the_git_folder_does_not_reach_the_test_naming_the_workspace(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: boundary
    box = _env_box(tmp_path)
    audit = box.work / ".git" / "audit.log"
    assert not audit.exists()
    records = _seen_by_the_test(box, {"AUDIT_LOG": str(audit)})
    leaked = sorted({r["env"]["AUDIT_LOG"] for r in records
                     if r["env"]["AUDIT_LOG"] and fx.inside(r["env"]["AUDIT_LOG"], box.work)})
    assert not leaked, f"AUDIT_LOG still names the workspace: {leaked}"


def test_source_folder_named_venv_is_re_pointed_and_a_real_venv_is_not(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = _env_box(tmp_path)
    fx.wb(box.work / "tests" / "fixtures" / "venv" / "keep.txt", "a source folder, not a virtual environment\n")
    gitfx.run_git(["add", "tests/fixtures/venv/keep.txt"], cwd=box.work)
    gitfx.run_git(["commit", "-q", "-m", "a tracked folder named venv", "--", "tests/fixtures/venv/keep.txt"], cwd=box.work)
    left_out = str(box.work / ".venv" / "bin")  # .venv is not copied, so its paths stay
    records = _seen_by_the_test(box, {"OUT_DIR": str(box.work / "tests" / "fixtures" / "venv" / "out"),
                                      "TQ_VENV_BIN": left_out})
    for record in records:
        wanted = os.path.join(record["root"], "tests", "fixtures", "venv", "out")
        got = record["env"]["OUT_DIR"]
        assert got and os.path.normcase(got) == os.path.normcase(wanted), f"wanted {wanted}, got {got}"
        assert record["env"]["TQ_VENV_BIN"] == left_out, record["env"]
