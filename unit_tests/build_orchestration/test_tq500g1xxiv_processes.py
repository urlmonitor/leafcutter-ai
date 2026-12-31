"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxiv_processes.py
GOAL: TQ-500g-1-xxiv: a hanging run (pytest or vitest) is cut alone, reported not_run, the later
    wrong versions still run, and no test process the gate started is left running.
BUSINESS CONTEXT: Stopping only the direct child leaves a grandchild whose parent already ended
    (and on Windows the launcher's child). Every process here writes its own pid, and the next run
    of the tests looks whether those pids still live.
ARCHITECTURE: Production command line on real repos. Node is not needed: the vitest runner is the
    Python stand-in of the TQ-500g-1-xix tests; on Windows a sitecustomize.py prefixes the
    interpreter to the Popen of the extensionless ``.bin/vitest``.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import unit_tests.build_orchestration._tq500g1_fixtures as fx
import unit_tests.build_orchestration._tq500g1x_fixtures as x
import unit_tests.build_orchestration._tq500g1xxiv_fixtures as f
import unit_tests.build_orchestration.test_tq500g1xix_vitest_wrong_versions as vitestfx

PER_RUN = {"LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS": "5"}
LIMIT_IN_DETAIL = re.compile(r"(?<![\d.])5(\.0)?\s?s")
GRANDCHILD = "import os,sys,time; open(sys.argv[1],'a').write(str(os.getpid())+chr(10)); time.sleep(120)"
CHILD = '''\
import os
import subprocess
import sys
import time

pids = sys.argv[1]
with open(pids, "a") as fh:
    fh.write(str(os.getpid()) + "\\n")
quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
sessions = [False] if sys.platform == "win32" else [False, True]
for new_session in sessions:
    subprocess.Popen([sys.executable, "-c", @GRANDCHILD@, pids], start_new_session=new_session, **quiet)
end = time.time() + 4
while time.time() < end and len(open(pids).read().split()) < 1 + len(sessions):
    time.sleep(0.05)
'''
SPAWN_THEN_HANG = f.TREE_SOURCE + '''\
    state = @STATE@
    sys.path.append(state)
    from alive_probe import alive
    pids = Path(state) / "pids.txt"
    if "wv-one" in source:
        import subprocess
        import time
        subprocess.run([sys.executable, str(Path(state) / "child.py"), str(pids)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(300)
    if "wv-two" in source:
        import json
        with open(Path(state) / "probe.jsonl", "a") as fh:
            fh.write(json.dumps({p: alive(int(p)) for p in pids.read_text().split()}) + "\\n")
'''
VITEST_HANG = '''\
    sys.path.append(@STATE@)
    from alive_probe import alive
    pids = Path(@STATE@) / "pids.txt"
    if value == 7:
        import os, subprocess, time
        quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], **quiet)
        with open(pids, "a") as fh:
            fh.write(f"{os.getpid()}\\n{grandchild.pid}\\n")
        time.sleep(300)
    if pids.exists():
        with open(Path(@STATE@) / "probe.jsonl", "a") as fh:
            fh.write(json.dumps({p: alive(int(p)) for p in pids.read_text().split()}) + "\\n")
'''
WINDOWS_VITEST_HOOK = '''\
import os
import subprocess
import sys

_original = subprocess.Popen.__init__


def _is_vitest(arg):
    return str(arg).replace("\\\\", "/").endswith("/node_modules/.bin/vitest")


def _init(self, args, *rest, **kw):
    if os.name == "nt" and isinstance(args, (list, tuple)) and args:
        if _is_vitest(args[0]):  # started directly, without the guard
            args = [sys.executable, *args]
        elif list(args[1:3]) == ["-I", "-S"] and len(args) > 4 and _is_vitest(args[4]):
            args = [*args[:4], sys.executable, *args[4:]]  # the guard does not load this hook
    _original(self, args, *rest, **kw)


subprocess.Popen.__init__ = _init
'''


def _rows(verdict: dict, name: str) -> list[dict]:
    return [r for r in verdict["results"] if r["wrong_version"] == name]


def _assert_cut_row(verdict: dict, name: str) -> None:
    cut = _rows(verdict, name)
    assert cut and all(r["result"] == "not_run" for r in cut), verdict["results"]
    assert all(LIMIT_IN_DETAIL.search(r["detail"]) for r in cut), [r["detail"] for r in cut]


def test_no_test_process_outlives_a_cut_run_or_the_answer(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    state = tmp_path / "state"
    f.probe_module(state)
    f.write(state / "child.py", CHILD.replace("@GRANDCHILD@", repr(GRANDCHILD)))
    covering = f.covering_file(before=SPAWN_THEN_HANG.replace("@STATE@", repr(str(state))))
    sb = f.build(tmp_path, versions=(f.W1, f.W2), covering=covering)
    expected = 2 if sys.platform == "win32" else 3  # the child, its grandchild, and a new-session one on POSIX
    try:
        _proc, out, _elapsed = f.run_finish(sb, f.reply(f.W1, f.W2), env_extra=PER_RUN)
        after = {p: f.alive(p) for p in f.recorded_pids(state / "pids.txt")}

        assert out["gate_passed"] is False, out
        _assert_cut_row(out["verdict"], f.W1)
        assert len(after) == expected, f"the fixture started {sorted(after)}, expected {expected} processes"
        seen = f.jsonl(state / "probe.jsonl")
        assert len(seen) == 1 and len(seen[0]) == expected, seen
        assert not any(seen[0].values()), f"still running during the next wrong version: {seen[0]}"
        assert not any(after.values()), f"still running after the gate answered: {after}"
        assert out.get("outcome") == "refused", out
    finally:
        f.stop_recorded(f.recorded_pids(state / "pids.txt"))


def test_hanging_run_is_not_run_and_the_later_wrong_versions_still_run(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    hang = f.TREE_SOURCE + '    if "wv-one" in source:\n        import time\n        time.sleep(300)\n'
    versions = (f.W1, f.W2, f.W3)
    sb = f.build(tmp_path, versions=versions, covering=f.covering_file(before=hang))

    _proc, out, _elapsed = f.run_finish(sb, f.reply(*versions), limit=120, env_extra=PER_RUN)

    assert out["gate_passed"] is False, out
    _assert_cut_row(out["verdict"], f.W1)
    for name in (f.W2, f.W3, fx.WV_UNDONE):
        assert [r["result"] for r in _rows(out["verdict"], name)] == ["caught"], (name, out["verdict"]["results"])
    assert out.get("outcome") == "refused" and out["timed_out"] is None, out


def test_hanging_vitest_run_is_cut_at_the_limit_not_run_and_leaves_no_process(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    name = "the widget exports seven"
    state = tmp_path / "state"
    f.probe_module(state)
    work, base = vitestfx._build(tmp_path, [{"name": vitestfx.CAUGHT, "must_catch": [name]}])  # noqa: SLF001
    script = work / "site" / "node_modules" / ".bin" / "vitest"
    source = vitestfx._FAKE_VITEST.replace(  # noqa: SLF001
        "@ARGV_LOG@", repr(str(vitestfx._argv_log(work))))  # noqa: SLF001
    marker = "    value = int(found.group(1))\n"
    assert marker in source, "the stand-in changed; the hang cannot be inserted"
    script.write_bytes(source.replace(marker, marker + VITEST_HANG.replace("@STATE@", repr(str(state)))).encode("utf-8"))
    script.chmod(0o755)
    windows_launcher = script.with_name("vitest_standin.py")
    if windows_launcher.exists():  # the xix launcher form: this test starts the extensionless script itself
        windows_launcher.unlink()
    sb = x.XSandbox(tmp_path, work, work / "docs" / "acceptance-criteria", False, base)
    reply = json.dumps({"work_key": "xxiv-vitest", "anomalies": [], "entries": [
        {"name": name, "status": "prepared", "reason": None,
         "replacements": [{"path": vitestfx.WIDGET_REL, "old": "value = 2", "new": "value = 7"}]}]})
    env = dict(PER_RUN, **f.hook_env(tmp_path / "hooks", WINDOWS_VITEST_HOOK))
    try:
        _proc, out, _elapsed = f.run_finish(sb, reply, limit=90, env_extra=env, work_key="xxiv-vitest",
                                            ac_ids=vitestfx.AC_ID)
        after = {p: f.alive(p) for p in f.recorded_pids(state / "pids.txt")}

        assert out["gate_passed"] is False, out
        _assert_cut_row(out["verdict"], name)
        undone = [r["result"] for r in _rows(out["verdict"], fx.WV_UNDONE)]
        assert undone == ["caught"], out["verdict"]["results"]
        assert len(after) == 2, f"the stand-in started {sorted(after)}, expected it and its grandchild"
        seen = f.jsonl(state / "probe.jsonl")
        assert seen and not any(v for probe in seen for v in probe.values()), seen
        assert not any(after.values()), f"still running after the gate answered: {after}"
        assert out.get("outcome") == "refused", out
    finally:
        f.stop_recorded(f.recorded_pids(state / "pids.txt"))
