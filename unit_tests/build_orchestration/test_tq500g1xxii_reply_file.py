"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxii_reply_file.py
GOAL: Tests for TQ-500g-1-xxii: the gate's ``finish`` step takes test-breaker's reply as a
    file as well as on standard input, and ``list --work-key`` names a fresh, empty reply
    file for each round (key ``reply_file``).
BUSINESS CONTEXT: The reply is too long to pass safely inside a command. A file read in the
    wrong way would be worse than none: a missing file taken as "nothing owed", or an
    earlier round's reply judged against the present code.
ARCHITECTURE: Both CLIs run as subprocesses on the real TQ-500g-1-x sandbox, built under a
    folder whose name holds a space, with no ignore rule for .leafcutter. Replies are
    written with json.dumps; nothing the tools print is typed by hand.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1ix_fixtures as ix
import unit_tests.build_orchestration._tq500g1v_gate_fixtures as g
import unit_tests.build_orchestration._tq500g1x_fixtures as x

KEY_A = ix.WORK_KEY
KEY_B = ix.WORK_KEY + "-second"


def _sandbox(tmp_path: Path, *, nothing_owed: bool = False) -> x.XSandbox:
    """The real sandbox under 'My Projects', blind to any ignore file of the developer's machine."""
    root = tmp_path / "My Projects"
    root.mkdir()
    sb = x.build(root)
    gitfx.run_git(["config", "core.excludesFile", str(root / "no-global-ignores")], cwd=sb.work)
    if nothing_owed:
        gitfx.write_ac_yaml(sb.ac_root, ix.AC_ID, [{"name": x.E1, "angle": "discrimination"}])
        assert x.listed(sb) == {}, "the sandbox must owe no named wrong version"
    return sb


def _list(sb: x.XSandbox, work_key: str) -> dict:
    """Run ``list --work-key`` for real; require success and return its one JSON object."""
    cmd = [sys.executable, str(ix.WRITER), "list", "--work-key", work_key, "--ac-ids", ix.AC_ID,
           "--ac-root", str(sb.ac_root), "--test-root", str(sb.work), "--base-ref", sb.base_sha]
    proc = subprocess.run(cmd, cwd=sb.work, capture_output=True, text=True, timeout=600, env=x.env())
    out = ix.parse_one_json(proc, "list")
    assert proc.returncode == 0 and out["error"] is None, (proc.returncode, out, proc.stderr[-300:])
    return out


def _reply_file(sb: x.XSandbox, work_key: str) -> Path:
    """The reply file the list step names for this round."""
    out = _list(sb, work_key)
    assert isinstance(out.get("reply_file"), str) and out["reply_file"], f"list names no reply_file: {sorted(out)}"
    return Path(out["reply_file"])


def _finish_file(sb: x.XSandbox, reply: str, work_key: str = KEY_A):
    """Run ``finish --reply <reply>`` (a path); return ``(proc, the one JSON object)``."""
    cmd = g.finish_cmd(sb, work_key=work_key)
    cmd[cmd.index("--reply") + 1] = reply
    proc = subprocess.run(cmd, cwd=sb.work, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=600, env=x.env())
    return proc, ix.parse_one_json(proc, "gate")


def _rows(out: dict) -> list[tuple]:
    """The verdict rows as comparable tuples."""
    assert isinstance(out["verdict"], dict), out
    rows = [(r["test"], r["wrong_version"], r["result"], r["alteration_id"]) for r in out["verdict"]["results"]]
    return sorted(rows, key=repr)


def test_list_names_an_empty_reply_file_outside_the_change_status(tmp_path: Path):
    # covers: TQ-500g-1-xxii
    # angle: discrimination
    # must_catch: the list step creates the round folder without writing the '*' .gitignore
    sb = _sandbox(tmp_path)
    status = ["status", "--porcelain", "--untracked-files=all"]
    before = gitfx.run_git(status, cwd=sb.work)
    out = _list(sb, KEY_A)
    named = out.get("reply_file")
    assert isinstance(named, str) and named, f"list names no reply_file: {sorted(out)}"
    assert Path(named).is_absolute() and "\\" not in named, named
    assert Path(named).is_file() and Path(named).read_bytes() == b"", named
    Path(named).write_text(g.reply_text(), encoding="utf-8")
    assert gitfx.run_git(status, cwd=sb.work) == before, "the reply file shows in the change status"
    added = gitfx.run_git(["add", "-A", "--dry-run"], cwd=sb.work)
    assert Path(named).name not in added and ".leafcutter" not in added, added


def test_reply_file_gives_the_same_verdict_and_rows_as_stdin(tmp_path: Path):
    # covers: TQ-500g-1-xxii
    # angle: criterion
    sb = _sandbox(tmp_path)
    path = _reply_file(sb, KEY_A)
    data = g.reply_text(work_key=KEY_A).encode("utf-8")
    path.write_bytes(data)
    proc, from_file = _finish_file(sb, path.as_posix(), KEY_A)
    g.assert_shape(proc, from_file)
    _list(sb, KEY_B)
    proc2, from_stdin = g.run_finish(sb, g.reply_text(work_key=KEY_B), work_key=KEY_B)
    g.assert_shape(proc2, from_stdin)
    assert from_stdin["gate_passed"] is True, from_stdin
    assert from_file["gate_passed"] == from_stdin["gate_passed"], (from_file, from_stdin)
    assert _rows(from_file) == _rows(from_stdin) and _rows(from_file), (_rows(from_file), _rows(from_stdin))
    assert path.read_bytes() == data, "finish changed, moved or emptied the reply file"


def test_stdin_reply_is_used_and_the_round_file_is_ignored(tmp_path: Path):
    # covers: TQ-500g-1-xxii
    # angle: seam
    sb = _sandbox(tmp_path)
    path = _reply_file(sb, KEY_A)
    refusing = json.dumps({"status": "failed", "blocker_summary": "ROUNDFILEMARK", "anomalies": []})
    path.write_text(refusing, encoding="utf-8")
    proc, out = g.run_finish(sb, g.reply_text())
    g.assert_shape(proc, out)
    assert out["gate_passed"] is True and out["stopped_at"] is None, out
    assert "ROUNDFILEMARK" not in proc.stdout, "the round file was read although --reply - was given"


def test_missing_reply_path_is_refused_by_name_even_when_nothing_is_owed(tmp_path: Path):
    # covers: TQ-500g-1-xxii
    # angle: discrimination
    # must_catch: finish reads a --reply path that does not exist as an empty reply
    sb = _sandbox(tmp_path, nothing_owed=True)
    control_proc, control = g.run_finish(sb, "")
    assert control["gate_passed"] is True and control_proc.returncode == 0, control
    missing = sb.root / "no such reply.json"
    folder = sb.root / "a reply folder"
    folder.mkdir()
    for target in (missing, folder):
        proc, out = _finish_file(sb, target.as_posix())
        g.assert_shape(proc, out)
        assert proc.returncode == 1 and out["gate_passed"] is False, (target.name, proc.returncode, out)
        assert out["verdict"] is None, (target.name, out)
        assert target.name in proc.stdout + proc.stderr, (target.name, proc.stdout, proc.stderr[-600:])
    assert not missing.exists(), "finish created the missing reply file"


def test_empty_reply_file_with_names_owed_is_refused_like_empty_stdin(tmp_path: Path):
    # covers: TQ-500g-1-xxii
    # angle: criterion
    sb = _sandbox(tmp_path)
    path = _reply_file(sb, KEY_A)
    proc, from_file = _finish_file(sb, path.as_posix(), KEY_A)
    g.assert_shape(proc, from_file)
    _list(sb, KEY_B)
    proc2, from_stdin = g.run_finish(sb, "", work_key=KEY_B)
    g.assert_shape(proc2, from_stdin)
    for p, out in ((proc, from_file), (proc2, from_stdin)):
        assert p.returncode == 1 and out["stopped_at"] == "write" and out["verdict"] is None, out
    assert from_file["writer"]["error"] == from_stdin["writer"]["error"], (from_file["writer"], from_stdin["writer"])
    assert "the reply is empty" in from_file["writer"]["error"], from_file["writer"]


def test_earlier_rounds_reply_is_not_read_in_a_later_round(tmp_path: Path):
    # covers: TQ-500g-1-xxii
    # angle: discrimination
    # must_catch: list --work-key hands out the same round folder again and leaves its reply.json as it was
    sb = _sandbox(tmp_path)
    first = _reply_file(sb, KEY_A)
    data = g.reply_text().encode("utf-8")
    first.write_bytes(data)
    second = _reply_file(sb, KEY_A)
    assert second != first, f"both rounds were handed {first}"
    assert first.read_bytes() == data, "the earlier round's reply was changed or removed"
    assert second.read_bytes() == b"", "the new round's file is not empty"
    proc, out = _finish_file(sb, second.as_posix())
    g.assert_shape(proc, out)
    assert proc.returncode == 1 and out["stopped_at"] == "write" and out["verdict"] is None, out
    assert "the reply is empty" in out["writer"]["error"], out["writer"]


def test_empty_round_file_with_nothing_owed_passes_like_empty_stdin(tmp_path: Path):
    # covers: TQ-500g-1-xxii
    # angle: boundary
    sb = _sandbox(tmp_path, nothing_owed=True)
    path = _reply_file(sb, KEY_A)
    proc, from_file = _finish_file(sb, path.as_posix(), KEY_A)
    g.assert_shape(proc, from_file)
    assert proc.returncode == 0 and from_file["stopped_at"] is None, from_file
    _list(sb, KEY_B)
    proc2, from_stdin = g.run_finish(sb, "", work_key=KEY_B)
    g.assert_shape(proc2, from_stdin)
    assert from_stdin["gate_passed"] is True, from_stdin
    assert _rows(from_file) == _rows(from_stdin) and _rows(from_file), (_rows(from_file), _rows(from_stdin))


def test_list_then_finish_on_the_named_file_end_to_end(tmp_path: Path):
    # covers: TQ-500g-1-xxii
    # angle: reachability
    sb = _sandbox(tmp_path)
    path = _reply_file(sb, KEY_A)
    path.write_text(g.reply_text(), encoding="utf-8")
    proc, out = _finish_file(sb, str(path))
    g.assert_shape(proc, out)
    assert proc.returncode == 0 and out["gate_passed"] is True and out["stopped_at"] is None, out
    status = {e["name"]: e["status"] for e in out["writer"]["entries"]}
    assert status == {n: "prepared" for n in (x.N1, x.N3, x.N2, x.N9)}, status
