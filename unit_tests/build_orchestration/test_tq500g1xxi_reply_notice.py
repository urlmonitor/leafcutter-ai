"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxi_reply_notice.py
GOAL: RED tests for TQ-500g-1-xxi: the gate reads the one JSON object in test-breaker's reply when
    a platform line stands before it, keeps that line as ``writer.preparer_notice``, and still
    refuses a reply with no object, a cut-off object or two objects.
BUSINESS CONTEXT: Every test runs the real ``wrong_version_gate.py finish ... --reply -`` command on
    the real TQ-9101 sandbox (real git repo, real AC store, real writer and runner). The reply forms
    A to G are those of the requirement's criteria.
ARCHITECTURE: Reuses the TQ-500g-1-v/-x sandbox helpers. Each gate run that reaches the runner gets
    its own fresh sandbox, so a pin from one run never serves the next.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import unit_tests.build_orchestration._tq500g1ix_fixtures as ix
import unit_tests.build_orchestration._tq500g1v_gate_fixtures as g
import unit_tests.build_orchestration._tq500g1x_fixtures as x

WARNING = ("SECURITY WARNING: This subagent performed actions that may violate security policy. "
           "Reason: [Security Test Removal].")
UNREADABLE = "the preparer's reply could not be read"
BLOCKER = "refresh_config.py cannot be read"
FAILED_SHAPE = json.dumps({"status": "failed", "blocker_summary": BLOCKER})
MARKER = '    # {"retry": true}\n'


def _sandbox(root: Path) -> x.XSandbox:
    root.mkdir(parents=True, exist_ok=True)
    return x.build(root)


def _prefixed(body: str, line: str = WARNING) -> str:
    """The platform line, an empty line, then *body*."""
    return f"{line}\n\n{body}"


def _entries_with_n1(new: str) -> list[dict]:
    """The full reply entries with the N1 replacement's new text set to *new*."""
    return [ix.prep(x.N1, ("refresh_config.py", x.COND, new)), *g.full_entries()[1:]]


def _cut_off_reply() -> str:
    """The reply cut directly after its first complete replacement object."""
    text = g.reply_text()
    first = json.dumps(g.full_entries()[0]["replacements"][0])
    return text[: text.index(first) + len(first)]


def _second_object() -> str:
    """A complete reply for the same work key with another N1 replacement."""
    return g.reply_text(_entries_with_n1("if retry_due"))


def _finish(sb: x.XSandbox, reply: str) -> tuple:
    proc, out = g.run_finish(sb, reply)
    g.assert_shape(proc, out)
    return proc, out


def _rows(out: dict) -> list[tuple]:
    return [(r["test"], r["wrong_version"], r["result"], r["alteration_id"]) for r in out["verdict"]["results"]]


def _assert_refused_at_write(sb: x.XSandbox, proc, out: dict) -> str:
    """The write step stopped: nothing written, no manifest; return the error sentence."""
    assert proc.returncode == 1 and out["gate_passed"] is False, (proc.returncode, out)
    assert out["stopped_at"] == "write" and out["verdict"] is None, out
    assert out["writer"]["written"] is False and out["writer"]["manifest_path"] is None, out["writer"]
    assert not sb.manifest_path.exists(), "a manifest stands at the current path"
    return out["writer"]["error"]


def test_finish_with_warning_line_prepares_and_judges_like_the_bare_reply(tmp_path: Path):
    # covers: TQ-500g-1-xxi
    # angle: discrimination
    # must_catch: revert the fix
    bare_proc, bare = _finish(_sandbox(tmp_path / "b"), g.reply_text())
    assert bare_proc.returncode == 0 and bare["gate_passed"] is True, bare
    proc, out = _finish(_sandbox(tmp_path / "a"), _prefixed(g.reply_text()))
    assert proc.returncode == 0 and bare_proc.returncode == 0, (proc.returncode, out["writer"])
    assert out["writer"]["entries"] == bare["writer"]["entries"], out["writer"]
    assert _rows(out) == _rows(bare), (_rows(out), _rows(bare))
    assert out["gate_passed"] is True and bare["gate_passed"] is True, out


def test_warning_line_is_kept_word_for_word_as_preparer_notice(tmp_path: Path):
    # covers: TQ-500g-1-xxi
    # angle: discrimination
    # must_catch: revert the fix
    # must_catch: parse_reply drops the text before the object and hands no notice on (_wvw_reply.py)
    _, out = _finish(_sandbox(tmp_path / "a"), _prefixed(g.reply_text()) + "\n")
    assert out["writer"].get("preparer_notice") == WARNING, out["writer"]
    _, bare = _finish(_sandbox(tmp_path / "b"), g.reply_text())
    assert "preparer_notice" in bare["writer"], sorted(bare["writer"])
    assert bare["writer"]["preparer_notice"] is None, bare["writer"]


def test_notice_neither_passes_nor_fails_the_work(tmp_path: Path):
    # covers: TQ-500g-1-xxi
    # angle: discrimination
    # must_catch: the write step reports written false whenever the preparer notice is not null (_wvw_write.py)
    line = "NOTE: a safety check failed and the request was declined."
    proc, out = _finish(_sandbox(tmp_path / "sound"), _prefixed(g.reply_text(), line))
    assert proc.returncode == 0 and out["gate_passed"] is True, out
    assert out["writer"]["written"] is True and out["writer"]["preparer_notice"] == line, out["writer"]
    _, bare = _finish(_sandbox(tmp_path / "bare"), g.reply_text())
    assert _rows(out) == _rows(bare), (_rows(out), _rows(bare))
    # N1 altered harmlessly (operands swapped): no test can notice it, so it survives.
    survivor = g.reply_text(_entries_with_n1("if retry_due and refresh_due"))
    proc2, out2 = _finish(_sandbox(tmp_path / "survivor"), _prefixed(survivor, line))
    assert proc2.returncode == 1 and out2["gate_passed"] is False, out2
    assert out2["writer"]["written"] is True and out2["writer"]["preparer_notice"] == line, out2["writer"]
    assert out2["verdict"]["reason"] == "survivor", out2["verdict"]


def test_warning_without_object_is_refused_and_shows_the_warning(tmp_path: Path):
    # covers: TQ-500g-1-xxi
    # angle: discrimination
    # must_catch: the refusal answer of the write step carries preparer_notice null (_wvw_write.py)
    sb = _sandbox(tmp_path)
    proc, out = _finish(sb, WARNING + "\n")
    error = _assert_refused_at_write(sb, proc, out)
    assert error.startswith(UNREADABLE), error
    assert out["writer"].get("preparer_notice") == WARNING, out["writer"]


def test_two_whole_objects_are_refused_as_two_answers(tmp_path: Path):
    # covers: TQ-500g-1-xxi
    # angle: discrimination
    # must_catch: revert the fix
    # must_catch: when two whole objects stand in the reply, parse_reply returns the last one instead of refusing (_wvw_reply.py)
    sb = _sandbox(tmp_path)
    proc, out = _finish(sb, g.reply_text() + "\n" + _second_object())
    error = _assert_refused_at_write(sb, proc, out)
    assert "two answers were found" in error, error


def test_cut_off_object_is_refused_and_its_inner_replacement_is_not_the_answer(tmp_path: Path):
    # covers: TQ-500g-1-xxi
    # angle: criterion
    sb = _sandbox(tmp_path)
    before = x.snapshot(sb)
    proc, out = _finish(sb, _prefixed(_cut_off_reply()))
    error = _assert_refused_at_write(sb, proc, out)
    assert error.startswith(UNREADABLE), error
    assert "preparer_notice" in out["writer"], sorted(out["writer"])
    assert x.snapshot(sb) == before, "the workspace changed although the reply was refused"


def test_braces_inside_a_replacement_old_text_are_not_a_second_object(tmp_path: Path):
    # covers: TQ-500g-1-xxi
    # angle: discrimination
    # must_catch: parse_reply looks for a second object from the character after the first object's opening brace instead of after its end (_wvw_reply.py)
    sb = _sandbox(tmp_path)
    source = sb.work / "refresh_config.py"
    text = source.read_bytes().decode("utf-8")
    guard = f"    {x.COND}:\n"
    assert guard in text
    source.write_bytes(text.replace(guard, MARKER + guard, 1).encode("utf-8"))
    n1 = ix.prep(x.N1, ("refresh_config.py", f"{MARKER}    {x.COND}", f"{MARKER}    {x.COND_ALT}"))
    reply = g.reply_text([n1, *g.full_entries()[1:]])
    # Plain text after the object makes the reader look for a second one: the inner braces must not count.
    proc, out = _finish(sb, reply + "\nDone.")
    error = _assert_refused_at_write(sb, proc, out)
    assert error.startswith(UNREADABLE) and "two answers were found" not in error, error
    proc, out = _finish(sb, reply)
    assert proc.returncode == 0 and out["gate_passed"] is True, out
    status = {e["name"]: e["status"] for e in out["writer"]["entries"]}
    assert status == {n: "prepared" for n in (x.N1, x.N3, x.N2, x.N9)}, status
    assert "preparer_notice" in out["writer"] and out["writer"]["preparer_notice"] is None, out["writer"]


def test_failed_shape_after_warning_is_the_preparers_own_failure(tmp_path: Path):
    # covers: TQ-500g-1-xxi
    # angle: criterion
    sb = _sandbox(tmp_path)
    proc, out = _finish(sb, _prefixed(FAILED_SHAPE))
    error = _assert_refused_at_write(sb, proc, out)
    assert error.startswith("the preparer reported failure:") and BLOCKER in error, error
    assert UNREADABLE not in error, error
    assert out["writer"].get("preparer_notice") == WARNING, out["writer"]


@pytest.mark.parametrize("form", ["C_no_object", "D_two_objects", "E_cut_off", "G_failed_shape", "list_cut_off", "list_closed"])
def test_refused_replies_run_no_wrong_version(tmp_path: Path, form: str):
    # covers: TQ-500g-1-xxi
    # angle: criterion
    replies = {
        "C_no_object": WARNING + "\n",
        "D_two_objects": g.reply_text() + "\n" + _second_object(),
        "E_cut_off": _prefixed(_cut_off_reply()),
        "G_failed_shape": _prefixed(FAILED_SHAPE),
        "list_cut_off": _prefixed("[" + g.reply_text()),
        "list_closed": "[" + g.reply_text() + "]",
    }
    sb = _sandbox(tmp_path)
    before = x.snapshot(sb)
    proc, out = _finish(sb, replies[form])
    _assert_refused_at_write(sb, proc, out)
    assert "preparer_notice" in out["writer"], sorted(out["writer"])
    assert not (sb.git_dir / "leafcutter" / "wrong-version-runs").exists(), "the runner ran after a refused reply"
    assert x.snapshot(sb) == before, "the workspace changed although the reply was refused"


def test_finish_cli_reads_a_prefixed_reply_end_to_end(tmp_path: Path):
    # covers: TQ-500g-1-xxi
    # angle: reachability
    sb = _sandbox(tmp_path)
    proc, out = _finish(sb, _prefixed(g.reply_text()))  # parses stdout as exactly one JSON object
    assert proc.returncode == 0 and out["gate_passed"] is True, (proc.returncode, out)
    assert sb.manifest_path.is_file(), "no manifest was written"
    assert out["writer"]["manifest_path"] and Path(out["writer"]["manifest_path"]).samefile(sb.manifest_path)
    assert out["verdict"]["results"], "the runner ran no wrong version on the prepared manifest"
