"""
MODULE: unit_tests/ac_store/test_acd_600c_1_review.py
GOAL: Regression tests for two review findings on the ACD-600c-1 roll-up: it must
    not promise a close the writer refuses for an unlisted child list, and a
    crash must leave the parent unchanged and still be answered.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_1_helpers as h  # noqa: E402
from _acd_600c_1_helpers import K1, K2, P, Store  # noqa: E402

_CRASH_DRIVER = """\
import os, runpy, sys
from pathlib import Path

src, command, record, kind, log = sys.argv[1:6]
sys.argv = [command, *sys.argv[6:]]
sys.path.insert(0, src)
import mark_ac_done

_replace = os.replace


def _logged_replace(source, target):
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(str(target) + "\\n")
    _replace(source, target)


def _crash(*args, **kwargs):
    path = Path(record)
    path.write_bytes(path.read_bytes().replace(b"work_status: todo", b"work_status: " + b"done"))
    print("WRITER-STDERR-MARKER", file=sys.stderr)
    if kind == "unicode":
        b"\\xff".decode("utf-8")
    if kind == "os":
        raise OSError("disk gone")
    raise RuntimeError("proof blew up")


os.replace = _logged_replace
mark_ac_done.mark_ac_done = _crash
runpy.run_path(command, run_name="__main__")
"""


def _unlisted(store: Store, covered_by: list[str]) -> None:
    """L1 parent whose only live child is done, proven and not listed."""
    store.record(P, level="L1", work_status="todo", covered_by=covered_by)
    store.record(K1)
    store.cover(K1)


@pytest.mark.parametrize("listing", ["empty", "test_path", "deprecated_only"])
def test_a_parent_the_writer_refuses_for_its_listing_is_not_promised(
    tmp_path: Path, listing: str
) -> None:
    # covers: ACD-600c-1-i
    # angle: discrimination
    store = Store(tmp_path)
    covered_by = {"empty": [], "test_path": ["tests/test_old.py"], "deprecated_only": [K2]}
    _unlisted(store, covered_by[listing])
    if listing == "deprecated_only":
        store.record(K2, status="deprecated")
    before = store.path(P).read_bytes()

    answer, calls = h.recorded_rollup(store)

    entry = h.not_closed(answer)
    assert entry["reason_code"] == "children_not_listed", entry
    assert K1 in entry["reason"], entry
    assert entry["children"] == [{"id": K1, "work_status": "done", "listed": False}]
    assert calls == []
    assert store.path(P).read_bytes() == before


@pytest.mark.parametrize("case", ["partly_listed", "own_test", "waived"])
def test_a_parent_the_writer_accepts_is_still_closed(tmp_path: Path, case: str) -> None:
    # covers: ACD-600c-1-i
    # angle: boundary
    store = Store(tmp_path)
    _unlisted(store, [])
    if case == "partly_listed":
        store.record(K2)
        store.cover(K2)
        store.record(P, level="L1", work_status="todo", covered_by=[K2])
    elif case == "own_test":
        store.cover(P)
    else:
        store.record(
            P, level="L1", work_status="todo", test_required=False,
            test_rationale="Grouping record with nothing of its own to run.",
        )

    answer = h.rollup(store)

    h.closed(answer)
    assert store.read(P)["work_status"] == "done"


def _crashed(store: Store, kind: str):
    driver = store.root / "crash_driver.py"
    driver.write_text(_CRASH_DRIVER, encoding="utf-8")
    log = store.root / "replaced.log"
    log.write_text("", encoding="utf-8")
    proc = h.run(
        [sys.executable, driver, h.AC_STORE_SRC, h.COMMAND, store.path(P), kind, log,
         *h.rollup_args(store, P)],
        store.root,
    )
    return proc, log.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("kind", ["unicode", "runtime", "os"])
def test_a_crashing_writer_leaves_the_parent_and_still_answers(tmp_path: Path, kind: str) -> None:
    # covers: ACD-600c-1
    # angle: discrimination
    store = Store(tmp_path)
    store.finished(parent_work_status="todo")
    before = store.path(P).read_bytes()

    proc, replaced = _crashed(store, kind)

    assert store.path(P).read_bytes() == before
    assert proc.returncode == 1, f"exit {proc.returncode}: {proc.stderr}"
    answer = json.loads(proc.stdout)
    assert answer["error"] and answer["closed"] == [], answer
    assert "WRITER-STDERR-MARKER" in proc.stderr
    assert [Path(p).name for p in replaced] == [f"{P}.yaml"], "restore is not atomic"
    assert sorted(p.name for p in store.path(P).parent.iterdir()) == sorted(store.snapshot())


def test_a_proof_that_cannot_decode_a_test_file_still_answers(tmp_path: Path) -> None:
    # covers: ACD-600c-1
    # angle: real_artifact
    store = Store(tmp_path)
    store.finished(parent_work_status="todo")
    (store.test_root / "test_latin1.py").write_bytes(b"# caf\xe9\n")
    before = store.path(P).read_bytes()

    proc = h.run([sys.executable, h.COMMAND, *h.rollup_args(store, P)], tmp_path)

    assert proc.returncode == 1, f"exit {proc.returncode}: {proc.stderr}"
    answer = json.loads(proc.stdout)
    assert "UnicodeDecodeError" in answer["error"], answer
    assert store.path(P).read_bytes() == before
