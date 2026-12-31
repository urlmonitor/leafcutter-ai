"""
MODULE: unit_tests/ac_store/test_acd_600c_5_i.py
GOAL: RED tests for ACD-600c-5-i -- a parent the check could not judge is named,
    and a run that judged nothing never reads like a run that found nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_5_helpers as f  # noqa: E402

h = f.h

HURT = "BO-9500a"
BROKEN_CHILD = "BO-9500a-2"
CLOSABLE = "BO-9600a"
STRAY = "BO-9900a-1"  # no record BO-9900a: it belongs to no known parent
# What each case's error must say on stdout (any one of them).
ERRORS = {
    "broken_yaml": ("quoted scalar", "end of stream"),
    "not_utf8": ("decode",),
    "impossible_date": ("month must be in 1..12",),
}


def _break(path: Path, case: str) -> None:
    """Damage real yaml.safe_dump output: its quoted title, or its created date."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if case == "impossible_date":
        data.pop("created", None)
        text = yaml.safe_dump(data, sort_keys=False) + "created: 2026-13-45\n"
        path.write_bytes(text.encode("utf-8"))
        return
    data["title"] = "Quoted: value"
    raw = yaml.safe_dump(data, sort_keys=False).encode("utf-8")
    cut = raw.index(b"'Quoted") + len(b"'Quoted")
    path.write_bytes(raw[:cut] if case == "broken_yaml" else raw[:cut] + b"\xff" + raw[cut:])


def _store(root: Path, case: str):
    """BO-9500a with one unreadable listed child, closable BO-9600a, one stray broken record."""
    store = h.project(root)
    for parent in (HURT, CLOSABLE):
        kids = [parent + "-1", parent + "-2"]
        store.record(parent, level="L1", work_status="todo", covered_by=kids)
        for kid in kids:
            store.record(kid)
            store.cover(kid)
    store.record(STRAY)
    _break(store.path(BROKEN_CHILD), case)
    _break(store.path(STRAY), case)
    return store


def test_one_unreadable_record_does_not_hide_another_closable_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # covers: ACD-600c-5-i
    # angle: reachability
    for case in ERRORS:
        store = _store(tmp_path / case, case)
        argv = f.args_for(store.ac_root, store.test_root)
        for code, out, err in f.both_ways(store.root, argv, monkeypatch, capsys):
            assert code == 0, f"{case}: exit {code}: {out!r} {err!r}"
            lines = [ln for ln in f.lines_of(out, CLOSABLE) if f"{CLOSABLE}.yaml" in ln]
            assert lines, f"{case}: {out!r}"
            assert not any("not judged" in ln.lower() for ln in lines), f"{case}: {out!r}"
            assert f"test-component/{STRAY}.yaml" in out, f"{case}: {out!r}"


_CLOSE_DRIVER = """\
from parent_rollup import close_parent

entry = close_parent("BO-9500a", ac_root=Path(sys.argv[2]), test_root=Path(sys.argv[3]))
print(json.dumps(entry))
"""


def test_parent_with_an_unreadable_child_is_named_as_not_judged_with_the_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # covers: ACD-600c-5-i
    # angle: criterion
    for case, errors in ERRORS.items():
        store = _store(tmp_path / case, case)
        argv = f.args_for(store.ac_root, store.test_root)
        for _code, out, err in f.both_ways(store.root, argv, monkeypatch, capsys):
            lines = f.lines_of(out, HURT)
            assert lines, f"{case}: {out!r} {err!r}"
            assert all("not judged" in ln.lower() for ln in lines), f"{case}: {out!r}"
            assert f"test-component/{BROKEN_CHILD}.yaml" in out, f"{case}: {out!r}"
            assert any(text in out for text in errors), f"{case}: {out!r}"
            assert f.judged_counts(out) == [1], f"{case}: {out!r}"
            assert f.not_judged_counts(out) and f.not_judged_counts(out)[0] >= 1, f"{case}: {out!r}"

        before = store.path(HURT).read_bytes()
        entry = h.drive(store, _CLOSE_DRIVER, store.ac_root, store.test_root)
        assert entry["outcome"] == "not_closed", f"{case}: {entry}"
        assert entry["reason_code"] == "record_unreadable", f"{case}: {entry}"
        assert store.path(HURT).read_bytes() == before, case


def _failed_runs(root: Path) -> dict[str, tuple[Path, list[str], str]]:
    """``{case: (cwd, argv, the missing or empty directory's name)}`` for the three failures."""
    store = h.project(root / "failing")
    store.record(HURT, level="L1", work_status="todo", covered_by=[HURT + "-1"])
    store.record(HURT + "-1", work_status="todo")
    empty = store.root / "empty_store"
    empty.mkdir()
    return {
        "no_test_tree": (
            store.root,
            f.args_for(store.ac_root, store.root / "no_such_tests"),
            "no_such_tests",
        ),
        "no_store": (
            store.root,
            f.args_for(store.root / "no_such_store", store.test_root),
            "no_such_store",
        ),
        "empty_store": (store.root, f.args_for(empty, store.test_root), "empty_store"),
    }


def _control(root: Path):
    """A readable store without a closable parent."""
    store = h.project(root / "control")
    store.record(CLOSABLE, level="L1", work_status="todo", covered_by=[CLOSABLE + "-1"])
    store.record(CLOSABLE + "-1", work_status="todo")
    return store


def test_missing_test_tree_says_nothing_could_be_judged_and_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # covers: ACD-600c-5-i
    # angle: failure
    cwd, argv, name = _failed_runs(tmp_path)["no_test_tree"]

    for _code, out, err in f.both_ways(cwd, argv, monkeypatch, capsys):
        assert name in out and name in err, f"{out!r} {err!r}"
        said = out.lower()
        assert any(
            text in said
            for text in ("could not judge", "no parent could be judged", "cannot judge")
        ), out
        assert "Traceback" not in out + err, f"{out!r} {err!r}"


def test_a_test_file_that_is_not_utf8_is_named_as_the_cause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # covers: ACD-600c-5-i
    # angle: failure
    store = h.project(tmp_path / "bad_test_file")
    store.record(CLOSABLE, level="L1", work_status="todo", covered_by=[CLOSABLE + "-1"])
    store.record(CLOSABLE + "-1")
    store.cover(CLOSABLE + "-1")
    (store.test_root / "test_not_utf8.py").write_bytes(b"# caf\xe9\n")
    argv = f.args_for(store.ac_root, store.test_root)

    for code, out, err in f.both_ways(store.root, argv, monkeypatch, capsys):
        assert code == 1, f"{out!r} {err!r}"
        assert "test_not_utf8.py" in out, f"{out!r} {err!r}"
        assert not f.NONE_CLOSABLE.search(out), out


def test_no_all_clear_is_printed_when_nothing_could_be_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # covers: ACD-600c-5-i
    # angle: discrimination
    control = _control(tmp_path)
    control_argv = f.args_for(control.ac_root, control.test_root)
    for _code, out, err in f.both_ways(control.root, control_argv, monkeypatch, capsys):
        assert f.NONE_CLOSABLE.search(out), f"control: {out!r} {err!r}"

    for case, (cwd, argv, name) in _failed_runs(tmp_path).items():
        for _code, out, err in f.both_ways(cwd, argv, monkeypatch, capsys):
            assert name in out, f"{case}: the cause is not on stdout: {out!r} {err!r}"
            assert not f.NONE_CLOSABLE.search(out), f"{case}: false all-clear: {out!r}"


def test_failed_run_has_its_own_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # covers: ACD-600c-5-i
    # angle: failure
    for case, (cwd, argv, _name) in _failed_runs(tmp_path).items():
        codes = [r[0] for r in f.both_ways(cwd, argv, monkeypatch, capsys)]
        assert codes == [1, 1], f"{case}: {codes}"

    control = _control(tmp_path)
    argv = f.args_for(control.ac_root, control.test_root)
    assert [r[0] for r in f.both_ways(control.root, argv, monkeypatch, capsys)] == [0, 0]

    wrong = list(f.both_ways(control.root, [*argv, "--no-such-option"], monkeypatch, capsys))
    assert [r[0] for r in wrong] == [2, 2], wrong
    assert all("usage" in r[2].lower() for r in wrong), wrong
