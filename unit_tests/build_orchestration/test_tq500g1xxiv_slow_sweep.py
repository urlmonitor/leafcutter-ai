"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxiv_slow_sweep.py
GOAL: TQ-500g-1-xxiv: a sweep run and a run on the code as written that take longer than the
    per-file test budget are judged on their result, not cut off (kept apart: it is slow).
BUSINESS CONTEXT: A 423-second test file once read as inconclusive against a 330-second limit. The
    clock is scaled: a sitecustomize.py makes done_proof's per-file budget 2 seconds in every child
    process, and the real test files sleep 6 seconds.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import unit_tests.build_orchestration._tq500g1_fixtures as fx
import unit_tests.build_orchestration._tq500g1xxiv_fixtures as f
import unit_tests.build_orchestration._tq500g3i_fixtures as sweepfx

SHORT_BUDGET_HOOK = '''\
import importlib.util
import sys


class _Finder:
    def find_spec(self, name, path=None, target=None):
        if name != "done_proof":
            return None
        sys.meta_path.remove(self)
        try:
            spec = importlib.util.find_spec(name)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None:
            return None
        original = spec.loader.exec_module

        def exec_module(module):
            original(module)
            module._resolve_pytest_timeout_seconds = lambda test_files: 2.0

        spec.loader.exec_module = exec_module
        return spec


sys.meta_path.insert(0, _Finder())
'''
SLOW_REL = "tests/test_slow.py"
SLOW_BASE = "import time\n\n\ndef test_slow_existing():\n    time.sleep(6)\n    assert 1 + 1 == 2\n"


def test_slow_sweep_and_baseline_runs_are_judged_on_their_result(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    covering = f.covering_file(before="    import time\n    time.sleep(6)\n")
    sb = f.build(tmp_path, covering=covering, base_extra={SLOW_REL: SLOW_BASE})
    f.write(sb.work / SLOW_REL, SLOW_BASE.replace("assert 1 + 1 == 2", "assert 1 + 1 == 2\n    assert 2 * 2 == 4"))
    cmd_repo = sweepfx.Repo(sb.work, sb.ac_root)
    _proc, listed = sweepfx._run(  # noqa: SLF001 -- record against the base commit, not HEAD
        [sys.executable, str(sweepfx.SWEEP), "record", "--work-key", "xxiv-slow", "--test-root", str(sb.work),
         "--base-ref", sb.base_sha], cmd_repo,
        json.dumps({"entries": [sweepfx.entry(SLOW_REL, "test_slow_existing")]}), "record")
    assert listed["recorded"] is True, listed

    proc, out, _elapsed = f.run_finish(sb, f.reply(f.W1), limit=120,
                                       env_extra=f.hook_env(tmp_path / "hooks", SHORT_BUDGET_HOOK))

    assert out.get("outcome") == "passed" and out["gate_passed"] is True and proc.returncode == 0, out
    assert out["sweep"]["passed"] is True and out["sweep"]["inconclusive"] == [], out["sweep"]
    assert out["sweep"]["applicable"] is True, "the sweep re-ran nothing, so no slow run was judged"
    runs = [(r["wrong_version"], r["result"]) for r in out["verdict"]["results"] if r["wrong_version"]]
    assert runs == [(f.W1, "caught"), (fx.WV_UNDONE, "caught")], out["verdict"]["results"]
