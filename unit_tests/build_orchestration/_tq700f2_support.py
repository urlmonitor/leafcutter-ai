"""
MODULE: unit_tests/build_orchestration/_tq700f2_support.py
GOAL: Shared fixtures for the TQ-700f-2 family tests (green gate judging the
      test-run step's answer).
BUSINESS CONTEXT: The green gate (verify_green_and_coverage) must take every
      covering-test result from the shared step's one JSON answer, tell "no
      covering test" from "covering test failed", never count xfailed / xpassed
      / skipped / not-run as passing, and cite the run_id it judged.
ARCHITECTURE: Test-support only (no tests collected). Real git clones, real
      covering test files, AC records written through yaml.safe_dump (via the
      existing fast-lane helper), the real step and the real gate. The in-process
      spy passes through to the real subprocess; nothing about outcomes is mocked.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path
from unittest.mock import patch

from unit_tests.build_orchestration._fast_lane_test_support import _write_approved_ac
from unit_tests.build_orchestration._tq700f1_support import (
    _BO_DIR,
    _parse_json,
    deployed_scripts,
    make_clone,
)

__all__ = ["deployed_scripts", "make_clone"]


def covering(name: str, ac: str, body: str = "assert 1 == 1", *, decorator: str = "") -> str:
    """Source of one covering test function for AC *ac* (tag via f-string)."""
    inner = textwrap.indent(textwrap.dedent(body).strip("\n"), "    ")
    return f"\n{decorator}\ndef {name}():\n    # covers: {ac}\n{inner}\n"


def module_source(*functions: str) -> str:
    """One test module made of the given function sources."""
    return "import pytest\n" + "\n".join(functions)


FAIL = "assert 1 == 2, 'fails'"


def batch_clone(tmp_path: Path) -> tuple[Path, Path, list[str]]:
    """The AC's batch: FX-100a-1 (t1 pass, t2 xfail, t4 skip), FX-100a-2 (no test), FX-100a-3 (t3 fails)."""
    work = make_clone(tmp_path, {
        "tests/test_fx_one.py": module_source(
            covering("test_t1", "FX-100a-1"),
            covering("test_t2", "FX-100a-1", FAIL, decorator="@pytest.mark.xfail"),
            covering("test_t4", "FX-100a-1", decorator="@pytest.mark.skip(reason='later')"),
        ),
        "tests/test_fx_three.py": module_source(covering("test_t3", "FX-100a-3", FAIL)),
    })
    ac_root = tmp_path / "acs"
    for ac in ("FX-100a-1", "FX-100a-2", "FX-100a-3"):
        _write_approved_ac(ac_root, ac)
    return work, ac_root, ["FX-100a-1", "FX-100a-2", "FX-100a-3"]


def all_passing_clone(tmp_path: Path) -> tuple[Path, Path, list[str]]:
    """Every AC has a covering test and every covering test passes."""
    work = make_clone(tmp_path, {
        "tests/test_fx_ok.py": module_source(
            covering("test_t1", "FX-100a-1"),
            covering("test_t2", "FX-100a-2"),
        ),
    })
    ac_root = tmp_path / "acs"
    for ac in ("FX-100a-1", "FX-100a-2"):
        _write_approved_ac(ac_root, ac)
    return work, ac_root, ["FX-100a-1", "FX-100a-2"]


def run_green_cli(scripts: Path, work: Path, ac_root: Path, ac_ids: list[str],
                  extra: list[str] | None = None) -> tuple[int, dict, str]:
    """Run ``fast_lane.py verify_green_and_coverage`` as a subprocess; return (rc, verdict, stderr)."""
    result = subprocess.run(
        [sys.executable, str(scripts / "build_orchestration" / "fast_lane.py"),
         "verify_green_and_coverage", "--ac-ids", ",".join(ac_ids),
         "--test-root", str(work), "--ac-root", str(ac_root), *(extra or [])],
        capture_output=True, text=True, timeout=300, env=dict(os.environ),
    )
    verdict = _parse_json(result.stdout)
    assert verdict is not None, f"gate printed no JSON verdict: {result.stdout!r} / {result.stderr!r}"
    return result.returncode, verdict, result.stderr


def spy_green_gate(work: Path, ac_root: Path, ac_ids: list[str]) -> tuple[dict, list[dict]]:
    """Run the source green gate in-process; record each call of the step (pass-through)."""
    if str(_BO_DIR) not in sys.path:
        sys.path.insert(0, str(_BO_DIR))
    import _fl_coverage

    real_run = subprocess.run
    calls: list[dict] = []

    def spy(*args, **kwargs):
        argv = args[0] if args else kwargs.get("args")
        result = real_run(*args, **kwargs)
        if isinstance(argv, (list, tuple)) and any("run_tests.py" in str(a) for a in argv):
            calls.append({"argv": [str(a) for a in argv], "answer": _parse_json(result.stdout)})
        return result

    with patch("subprocess.run", new=spy):
        verdict = _fl_coverage.verify_green_and_coverage(ac_ids=ac_ids, test_root=work, ac_root=ac_root)
    return verdict, calls


def failing_names(verdict: dict) -> list[str]:
    """Trailing test names of the verdict's failing list (``failing`` or ``failing_tests``; str or dict entries)."""
    entries = verdict.get("failing", verdict.get("failing_tests")) or []
    return sorted(str(e["nodeid"] if isinstance(e, dict) else e).rsplit("::", 1)[-1] for e in entries)


def named_entries(verdict: dict) -> list[dict]:
    """Every dict entry the verdict names a test with (failing, failing_tests, not_run), for outcome/reason lookup."""
    out: list[dict] = []
    for key in ("failing", "failing_tests", "not_run"):
        out.extend(e for e in verdict.get(key) or [] if isinstance(e, dict))
    return out


def judged_answer(calls: list[dict]) -> dict:
    """The one step answer the gate judged; fail when the gate never asked the step."""
    answers = [c["answer"] for c in calls if c["answer"] is not None]
    assert len(answers) == 1, (
        f"the green gate must ask the shared step exactly once and read its JSON answer; "
        f"saw {len(calls)} step call(s), {len(answers)} parsable answer(s)"
    )
    return answers[0]


def baseline_clone(tmp_path: Path, *, renamed: bool) -> tuple[Path, Path, list[str]]:
    """Red baseline t1 and t2; after the work t2 is renamed to t2_new (``renamed``) or kept."""
    second = "test_t2_new" if renamed else "test_t2"
    work = make_clone(tmp_path, {
        "tests/test_fx.py": module_source(covering("test_t1", "FX-100a-1"), covering(second, "FX-100a-1")),
    })
    ac_root = tmp_path / "acs"
    _write_approved_ac(ac_root, "FX-100a-1")
    baseline = ["tests/test_fx.py::test_t1", "tests/test_fx.py::test_t2"]
    return work, ac_root, baseline


def baseline_args(nodeids: list[str]) -> list[str]:
    """The CLI option naming the red-baseline tests by exact nodeid (comma-separated, like --ac-ids)."""
    return ["--red-baseline-nodeids", ",".join(nodeids)]


