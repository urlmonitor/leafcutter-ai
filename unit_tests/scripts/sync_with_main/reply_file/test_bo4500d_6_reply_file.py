"""
MODULE: unit_tests/scripts/sync_with_main/reply_file/test_bo4500d_6_reply_file.py
GOAL: BO-4500d-6 - the published answer reader (sync_with_main_answer.py) gains a --reply-file PATH input,
    so a JS route (which cannot pipe) hands it the step's unchanged output through a file. With no
    argument it still reads stdin exactly as before (test_bo4500d_1_ii_answer_reader.py stays unedited).
BUSINESS CONTEXT: The shell-runner runs one command line and declines a compound one (ADR-070), so the
    step's stdout reaches the reader through a file. A missing, empty or unreadable file, a second
    argument or an unknown option must stop, never continue, and never print a usage error with empty
    stdout.
ARCHITECTURE: Lives in its own sub-folder because unit_tests/scripts/sync_with_main/ is at the folder
    density limit; it reuses the parent folder's _sync_step_support.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import _sync_step_support as S  # noqa: E402


def _run_file(argv: list[str], cwd=None, stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(S.READER), *argv], input=stdin, env=S.base_env(),
                          cwd=str(cwd) if cwd else None, capture_output=True, text=True, check=False, timeout=60)


def _one_decision(proc: subprocess.CompletedProcess) -> dict:
    assert proc.returncode == 0, (proc.returncode, proc.stderr[-300:])
    assert proc.stdout.strip(), f"empty stdout (usage error?): {proc.stderr[-300:]}"
    parsed = json.loads(proc.stdout)
    assert isinstance(parsed, dict) and "decision" in parsed, parsed
    return parsed


def _assert_unrecognised_stop(proc: subprocess.CompletedProcess) -> None:
    got = _one_decision(proc)
    assert got["decision"] == "stop", got
    assert isinstance(got["reason"], str) and got["reason"].startswith("unrecognised answer"), got


def test_reader_reads_the_reply_file_exactly_as_it_reads_stdin(tmp_path):
    # covers: BO-4500d-6
    # angle: criterion
    """Six real answers: --reply-file gives the decision stdin gives; the bad-input shapes each stop."""
    runs = S.six_runs(tmp_path / "worlds")
    for name, run in runs.items():
        text = run.out
        f = tmp_path / f"{name}.json"
        f.write_text(text, encoding="utf-8")
        via_file = _one_decision(_run_file(["--reply-file", str(f)], cwd=tmp_path))
        assert via_file == S.decision(text), name
    good = tmp_path / "good.json"
    good.write_text(runs["merged"].out, encoding="utf-8")
    _assert_unrecognised_stop(_run_file(["--reply-file", str(tmp_path / "absent.json")]))
    empty = tmp_path / "empty.json"
    empty.write_text("", encoding="utf-8")
    _assert_unrecognised_stop(_run_file(["--reply-file", str(empty)]))
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        locked = tmp_path / "locked.json"
        locked.write_text(runs["merged"].out, encoding="utf-8")
        locked.chmod(0)
        _assert_unrecognised_stop(_run_file(["--reply-file", str(locked)]))
        locked.chmod(0o600)
    _assert_unrecognised_stop(_run_file(["--reply-file", str(good), "extra"]))
    _assert_unrecognised_stop(_run_file(["--reply-file", str(good), "--other"]))
    _assert_unrecognised_stop(_run_file(["--bogus-option"]))
    assert _one_decision(_run_file([], stdin=""))["reason"] == S.decision("")["reason"], "no argument: stdin as before"
    assert "empty reply" in str(_one_decision(_run_file([], stdin=""))["reason"])


def test_reader_reply_file_option_is_reachable_through_its_cli_in_a_consumer_layout(tmp_path):
    # covers: BO-4500d-6
    # angle: reachability
    """A consumer-style install; the real step writes its answer to a file through sh -c; the installed
    reader, run as a subprocess from an unrelated cwd, answers continue with merge_sha equal to HEAD."""
    w = S.sc_merged(tmp_path / "w")
    step = S.make_layout(tmp_path / "layout")
    reply, log = tmp_path / "reply.json", tmp_path / "step.log"
    sh = subprocess.run(["sh", "-c", f'python3 "{step}" --workspace "{w.ws}" > "{reply}" 2>> "{log}"'],
                        env=S.base_env(), capture_output=True, text=True, check=False, timeout=180)
    assert reply.is_file(), sh.stderr
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    proc = subprocess.run([sys.executable, str(step.parent / "sync_with_main_answer.py"), "--reply-file", str(reply)],
                          cwd=str(elsewhere), env=S.base_env(), capture_output=True, text=True, check=False, timeout=60)
    got = _one_decision(proc)
    assert got["decision"] == "continue", got
    assert got["payload"]["merge_sha"] == w.head(), got
    assert json.loads(proc.stdout) == got and proc.stdout.strip().count("\n") == 0
