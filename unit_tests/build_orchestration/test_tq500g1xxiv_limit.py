"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxiv_limit.py
GOAL: TQ-500g-1-xxiv: the finish step has ONE overall limit; when it is reached the gate answers
    'timed_out' naming the step and the test file, worded apart from a survivor or a weakened test,
    and it states the limit in its answer.
BUSINESS CONTEXT: The limit applied to each inner step separately could add up to four hours, and a
    waiting step had no number to derive its own limit from. Every test runs the production command.
"""

from __future__ import annotations

from pathlib import Path

import unit_tests.build_orchestration._tq500g1_fixtures as fx
import unit_tests.build_orchestration._tq500g1v_gate_fixtures as g
import unit_tests.build_orchestration._tq500g1x_fixtures as x
import unit_tests.build_orchestration._tq500g1xxiv_fixtures as f
import unit_tests.build_orchestration._tq500g3i_fixtures as sweepfx
import unit_tests.build_orchestration._tq500g3ii_fixtures as runsfx

HANG_IN_THIRD = f.TREE_SOURCE + '    if "wv-three" in source:\n        import time\n        time.sleep(300)\n'
ALL_THREE = (f.W1, f.W2, f.W3)
STEP_DELAY_HOOK = '''\
import os
import sys
import time

_argv = list(getattr(sys, "orig_argv", []))[1:]
_at = next((i for i, a in enumerate(_argv) if not a.startswith("-")), None)
if _at is not None:
    _name = os.path.basename(_argv[_at])
    _sub = {"consumer_sweep.py": "check", "wrong_version_writer.py": "write", "wrong_version_runner.py": "run"}
    if _argv[_at + 1:_at + 2] == [_sub.get(_name)]:
        with open(@LOG@, "a", encoding="utf-8") as _fh:
            _fh.write(_name + "\\n")
        with open(@DEADLINES@, "a", encoding="utf-8") as _fh:  # the deadline this step was handed
            _fh.write(os.environ.get("LEAFCUTTER_GATE_DEADLINE", "none") + " " + repr(time.time()) + "\\n")
        time.sleep(12)
'''


def _sweep_sandbox(root: Path, base: dict, work: dict) -> x.XSandbox:
    """A repo with no source requirement: only the sweep has anything to run."""
    repo = runsfx.scenario(root, work, base=base)
    return x.XSandbox(root, repo.root, repo.ac_root, False, "HEAD")


def _third_version_run(tmp_path: Path):
    """The covering test sleeps only under the third named wrong version; the limit is 30 s."""
    sb = f.build(tmp_path, versions=ALL_THREE, covering=f.covering_file(before=HANG_IN_THIRD))
    return f.run_finish(sb, f.reply(*ALL_THREE), limit=30)


def test_limit_reached_during_the_sweep_answers_timed_out_with_step_and_file(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    base = {"tests/test_slow.py": "import time\n\n\ndef test_slow_existing():\n    time.sleep(120)\n    assert 1\n"}
    sb = _sweep_sandbox(tmp_path, base, {"tests/test_slow.py": lambda t: t + "    assert 2\n"})
    repo = sweepfx.Repo(sb.work, sb.ac_root)
    sweepfx.recorded(repo, [sweepfx.entry("tests/test_slow.py", "test_slow_existing")])

    proc, out, elapsed = f.run_finish(sb, "", limit=6, ac_ids=None)

    assert elapsed <= 36, f"the gate answered after {elapsed:.0f}s with a 6 s limit"
    assert proc.returncode == 1 and out["gate_passed"] is False, (proc.returncode, out)
    assert out.get("outcome") == "timed_out" and out.get("limit_seconds") == 6, out
    assert "sweep" in out["timed_out"]["step"], out["timed_out"]
    assert f.posix_path(out["timed_out"]["test_file"]).endswith("test_slow.py"), out["timed_out"]


def test_limit_reached_in_third_wrong_version_names_it_and_its_file(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: criterion
    proc, out, elapsed = _third_version_run(tmp_path)

    assert elapsed <= 60, f"the gate answered after {elapsed:.0f}s with a 30 s limit"
    assert proc.returncode == 1 and out["gate_passed"] is False, (proc.returncode, out)
    assert out.get("outcome") == "timed_out", out
    timed_out = out["timed_out"]
    assert "wrong version" in timed_out["step"], timed_out
    assert (timed_out["number"], timed_out["of"], timed_out["wrong_version"]) == (3, 4, f.W3), timed_out
    assert f.posix_path(timed_out["test_file"]).endswith(x.TEST_FILE), timed_out


def test_timed_out_answer_lists_decided_rows_and_is_worded_apart(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    _proc, out, _elapsed = _third_version_run(tmp_path / "timed")

    assert out.get("outcome") == "timed_out", out
    rows = out["timed_out"]["rows"]
    decided = [(r["wrong_version"], r["result"]) for r in rows if r["wrong_version"] in (f.W1, f.W2)]
    assert decided == [(f.W1, "caught"), (f.W2, "caught")], rows
    verdict = out["verdict"] or {}
    assert not verdict.get("survivors"), verdict
    assert not [r for r in [*rows, *verdict.get("results", [])] if r["result"] == "survived"], (rows, verdict)
    # TQ-500g-1-xxviii requires this one fixed sentence, which says "weakened"; only that key is left out.
    assert out.get("statement") == "runs deliberately weakened copies of the code, to test the tests", out.get("statement")
    rest = {key: value for key, value in out.items() if key != "statement"}
    worded = [s for s in fx.walk_strings(rest) for word in ("survived", "weakened", "inconclusive") if word in s]
    assert worded == [], worded

    # Control: a real survivor is a refusal, not a time-out.
    weak = f.build(tmp_path / "weak", covering=f.covering_file(asserts=f.WEAK))
    _proc, survivor, _elapsed = f.run_finish(weak, f.reply(f.W1))
    assert survivor.get("outcome") == "refused" and survivor["timed_out"] is None, survivor
    assert survivor["verdict"]["survivors"], survivor["verdict"]
    # Control: a weakened test is a refusal, not a time-out.
    sb = _sweep_sandbox(tmp_path / "skipped", runsfx.BASE, {runsfx.REFRESH: runsfx.skip_a})
    sweepfx.recorded(sweepfx.Repo(sb.work, sb.ac_root), [runsfx.listed(runsfx.REFRESH, runsfx.A)])
    _proc, weakened, _elapsed = f.run_finish(sb, "", ac_ids=None)
    assert weakened.get("outcome") == "refused" and weakened["timed_out"] is None, weakened
    assert weakened["sweep"]["weakened"], weakened["sweep"]


def test_time_already_used_is_taken_from_every_later_step(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    sb = f.build(tmp_path)
    log, deadlines = tmp_path / "delayed.log", tmp_path / "deadlines.log"
    hook = STEP_DELAY_HOOK.replace("@LOG@", repr(str(log))).replace("@DEADLINES@", repr(str(deadlines)))
    env = f.hook_env(tmp_path / "hooks", hook)

    proc, out, elapsed = f.run_finish(sb, f.reply(f.W1), limit=20, env_extra=env)

    assert proc.returncode == 1 and out.get("outcome") == "timed_out" and out["gate_passed"] is False, out
    assert elapsed <= 50, f"the gate answered after {elapsed:.0f}s with a 20 s limit"
    assert "preparation" in out["timed_out"]["step"], out["timed_out"]
    assert log.read_text(encoding="utf-8").split() == ["consumer_sweep.py", "wrong_version_writer.py"]
    handed = [line.split() for line in deadlines.read_text(encoding="utf-8").splitlines()]  # (deadline, step start)
    assert len(handed) == 2 and len({deadline for deadline, _start in handed}) == 1, f"not one deadline: {handed}"
    assert float(handed[0][0]) <= float(handed[0][1]) + 20, f"the deadline is later than start + limit: {handed}"


def test_answer_states_the_overall_limit_default_and_given(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: discrimination
    for label, limit, stated in (("default", None, 3600), ("given", 77, 77)):
        sb = f.build(tmp_path / label)
        _proc, passing, _elapsed = f.run_finish(sb, f.reply(f.W1), limit=limit)
        assert passing.get("outcome") == "passed" and passing["timed_out"] is None, (label, passing)
        assert passing.get("limit_seconds") == stated, (label, passing.get("limit_seconds"))
        _proc, refused, _elapsed = f.run_finish(sb, "", limit=limit, work_key=f"xxiv-{label}-fresh")
        assert refused.get("outcome") == "refused" and refused["timed_out"] is None, (label, refused)
        assert refused["gate_passed"] is False and refused.get("limit_seconds") == stated, (label, refused)


def test_finish_cli_accepts_an_overall_limit_end_to_end(tmp_path: Path):
    # covers: TQ-500g-1-xxiv
    # angle: reachability
    sb = x.build(tmp_path)

    proc, out, _elapsed = f.run_finish(sb, g.reply_text(), limit=60)

    assert proc.returncode == 0 and out["gate_passed"] is True, (proc.returncode, out)
    assert out.get("outcome") == "passed" and out.get("limit_seconds") == 60 and out["timed_out"] is None, out
