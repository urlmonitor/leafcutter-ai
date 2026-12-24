"""
MODULE: unit_tests/ac_store/test_acd_600c_2_i.py
GOAL: RED tests for ACD-600c-2-i -- one roll-up run reads the store and the test
    tree once and runs each linked test once, however many parents it considers.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_2_helpers as h  # noqa: E402
from _acd_600c_2_helpers import DEEP, FIN, GOAL, LOW, MID, OTHER  # noqa: E402

THREE_PARENTS = [LOW, MID, GOAL]


def test_one_run_reads_every_unrelated_record_and_test_file_once(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: reachability
    store, _log = h.deep_family(tmp_path)

    answer, reads = h.audited_climb(store, DEEP)

    assert h.ids(answer["closed"]) == THREE_PARENTS, answer
    assert reads["record_opens"] == 1, reads
    assert reads["test_opens"] == 1, reads
    assert reads["baseline"]["store"] > 0 and reads["baseline"]["tests"] > 0, reads
    assert reads["listings"]["store"] <= reads["baseline"]["store"], reads
    assert reads["listings"]["tests"] <= reads["baseline"]["tests"], reads


def test_each_linked_test_executes_at_most_once_in_the_run(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: criterion
    store, log = h.deep_family(tmp_path)

    answer = h.climb(store, DEEP)

    assert h.ids(answer["closed"]) == THREE_PARENTS, answer
    assert Counter(h.executed(log)) == Counter(h.LEAVES)


_TIMEOUT_DRIVER = """\
import json
import os
from _proof_run import ProofRun
from done_proof import verify_done_eligible

ac_root, test_root = Path(sys.argv[2]), Path(sys.argv[3])
run = ProofRun(ac_root=ac_root, test_root=test_root)
var = "LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS"
verdicts = []
for seconds in ("1", "120"):
    os.environ[var] = seconds
    verdict = verify_done_eligible("BO-9500a", ac_root=ac_root, test_root=test_root, proof_run=run)
    verdicts.append({"eligible": verdict["eligible"], "reason": verdict.get("reason")})
print(json.dumps(verdicts))
"""


def test_a_test_run_that_did_not_finish_is_not_kept_as_a_result(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: failure
    store = h.project(tmp_path)
    store.record(MID, level="L1", work_status="todo", covered_by=[LOW])
    store.record(LOW)
    tag = "# " + "covers: " + LOW
    (store.test_root / "test_slow.py").write_text(
        f"import time\n\n\ndef test_slow():\n    {tag}\n    time.sleep(4)\n", encoding="utf-8"
    )

    unfinished, finished = h.drive(store, _TIMEOUT_DRIVER, store.ac_root, store.test_root)

    assert unfinished["eligible"] is False and unfinished["reason"], unfinished
    assert finished["eligible"] is True, finished


_VERDICT_DRIVER = """\
from _proof_run import ProofRun
from done_proof import verify_done_eligible
from mark_ac_done import mark_ac_done

bad_ac, bad_tests, good_ac, good_tests = (Path(a) for a in sys.argv[2:6])


def snapshot():
    return {str(p): p.read_bytes() for r in (bad_ac, good_ac) for p in sorted(r.rglob("*.yaml"))}


def write(run, ac_root, test_root):
    try:
        return mark_ac_done("BO-9500a", ac_root, test_root=test_root, proof_run=run)
    except (TypeError, NameError, AttributeError):
        raise
    except Exception as exc:
        return "raised " + type(exc).__name__


def ask(run, ac_root, test_root):
    try:
        verdict = verify_done_eligible(
            "BO-9500a", ac_root=ac_root, test_root=test_root, proof_run=run
        )
    except (TypeError, NameError, AttributeError):
        raise
    except Exception as exc:
        return "raised " + type(exc).__name__
    return verdict["eligible"]


out = {"type_errors": []}
for name in ("verdicts", "results", "statuses", "covered_ids"):
    try:
        ProofRun(ac_root=bad_ac, test_root=bad_tests, **{name: {}})
    except TypeError:
        out["type_errors"].append(name)

before = snapshot()
filled = ProofRun(ac_root=bad_ac, test_root=bad_tests)
out["matching_fail_write"] = write(filled, bad_ac, bad_tests)
out["matching_fail_ask"] = ask(filled, bad_ac, bad_tests)
out["filled_fail_write"] = write(filled, bad_ac, bad_tests)


def crossed():
    return ProofRun(ac_root=bad_ac, test_root=good_tests)


# Only the AC root differs from the object; the call would otherwise pass.
out["other_ac_root"] = [ask(crossed(), good_ac, good_tests), write(crossed(), good_ac, good_tests)]
# Only the test root differs; the object's tests would all pass.
out["other_test_root"] = [ask(crossed(), bad_ac, bad_tests), write(crossed(), bad_ac, bad_tests)]
out["unchanged"] = snapshot() == before
good = ProofRun(ac_root=good_ac, test_root=good_tests)
out["control"] = write(good, good_ac, good_tests)
print(json.dumps(out))
"""


def _one_parent(root: Path, *, passing: bool) -> h.base.Store:
    store = h.project(root)
    store.record(MID, level="L1", work_status="todo", covered_by=[LOW])
    store.record(LOW)
    store.cover(LOW, passing=passing)
    return store


def test_shared_reading_cannot_be_used_to_pass_in_a_verdict(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: discrimination
    bad = _one_parent(tmp_path / "bad", passing=False)
    good = _one_parent(tmp_path / "good", passing=True)

    out = h.drive(
        bad, _VERDICT_DRIVER, bad.ac_root, bad.test_root, good.ac_root, good.test_root
    )

    assert out["type_errors"] == ["verdicts", "results", "statuses", "covered_ids"], out
    assert out["matching_fail_write"] == 3, out
    assert out["matching_fail_ask"] is False, out
    assert out["filled_fail_write"] == 3, out
    for case in ("other_ac_root", "other_test_root"):
        asked, written = out[case]
        assert asked is False or str(asked).startswith("raised"), (case, out)
        assert written != 0, (case, out)
    assert out["unchanged"] is True, out
    assert out["control"] == 0, out
    assert good.read(MID)["work_status"] == "done"
    assert bad.read(MID)["work_status"] == "todo"


def test_a_parent_closed_earlier_in_the_run_is_seen_as_done_by_the_next_level(
    tmp_path: Path,
) -> None:
    # covers: ACD-600c-2-i
    # angle: criterion
    store, _log = h.deep_family(tmp_path)

    answer = h.climb(store, DEEP)

    assert h.ids(answer["closed"]) == THREE_PARENTS, answer
    assert answer["not_closed"] == [], answer
    assert [store.read(i)["work_status"] for i in THREE_PARENTS] == ["done"] * 3


_REOPEN_DRIVER = """\
import yaml
from _proof_run import ProofRun
from parent_rollup import close_parent, judge_parent

ac_root, test_root, child = Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
parent = next(ac_root.rglob("BO-9500a.yaml"))
run = ProofRun(ac_root=ac_root, test_root=test_root)
first = judge_parent("BO-9500a", ac_root=ac_root, test_root=test_root, proof_run=run)
data = yaml.safe_load(child.read_text(encoding="utf-8"))
data["work_status"] = "todo"
child.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
before = parent.read_bytes()
second = close_parent("BO-9500a", ac_root=ac_root, test_root=test_root, proof_run=run)
print(json.dumps({"first": first, "second": second, "same": parent.read_bytes() == before}))
"""


def test_a_child_reopened_after_the_shared_reading_keeps_the_parent_open(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: discrimination
    store = h.project(tmp_path)
    store.finished(parent_work_status="todo")

    out = h.drive(store, _REOPEN_DRIVER, store.ac_root, store.test_root, store.path(FIN))

    assert out["first"]["outcome"] == "would_close", out
    assert out["second"]["outcome"] == "not_closed", out
    assert [c["id"] for c in out["second"]["children"]] == [FIN], out
    assert out["same"] is True, out
    assert store.read(MID)["work_status"] == "todo"


def test_a_second_family_does_not_add_a_store_scan_or_a_test_tree_scan(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: criterion
    one_store, one_log = h.deep_family(tmp_path / "one", second=True)
    two_store, two_log = h.deep_family(tmp_path / "two", second=True)

    one, one_reads = h.audited_climb(one_store, DEEP)
    two, two_reads = h.audited_climb(two_store, f"{DEEP},{OTHER}a")

    assert h.ids(one["closed"]) == THREE_PARENTS, one
    assert sorted(h.ids(two["closed"])) == sorted([*THREE_PARENTS, OTHER]), two
    assert (two_reads["record_opens"], two_reads["test_opens"]) == (1, 1), two_reads
    assert two_reads["listings"] == one_reads["listings"], (one_reads, two_reads)
    assert max(Counter(h.executed(one_log)).values()) == 1
    assert Counter(h.executed(two_log)) == Counter([*h.LEAVES, f"{OTHER}a", f"{OTHER}b"])


def _error_run(store: h.base.Store, ac_root: Path, test_root: Path) -> tuple[int, str]:
    argv = [
        sys.executable, h.base.COMMAND, "--ac-root", ac_root, "--test-root", test_root,
        "--from", LOW,
    ]
    proc = h.base.run(argv, store.root)
    return proc.returncode, proc.stdout


def test_a_missing_root_or_empty_store_is_a_named_error_and_an_unreadable_child_is_named(
    tmp_path: Path,
) -> None:
    # covers: ACD-600c-2-i
    # angle: failure
    store = _one_parent(tmp_path / "ok", passing=True)
    empty = h.project(tmp_path / "empty")
    cases = {
        "no ac root": (tmp_path / "nowhere", store.test_root),
        "no test root": (store.ac_root, tmp_path / "nowhere"),
        "empty store": (empty.ac_root, store.test_root),
    }
    for label, (ac_root, test_root) in cases.items():
        code, stdout = _error_run(store, ac_root, test_root)
        assert code == 1, (label, code, stdout)
        assert json.loads(stdout)["error"], (label, stdout)

    broken = h.project(tmp_path / "broken")
    broken.record(MID, level="L1", work_status="todo", covered_by=[LOW, FIN])
    broken.record(LOW)
    broken.cover(LOW)
    broken.path(FIN).write_text("id: [unclosed\n", encoding="utf-8")
    before = broken.path(MID).read_bytes()

    answer = h.climb(broken, LOW)

    assert h.ids(answer["not_closed"]) == [MID], answer
    entry = answer["not_closed"][0]
    assert entry["reason_code"] == "record_unreadable", entry
    assert f"{FIN}.yaml" in entry["reason"], entry
    assert broken.path(MID).read_bytes() == before


def test_the_deployed_command_loads_the_proof_run_module(tmp_path: Path, monkeypatch) -> None:
    # covers: ACD-600c-2-i
    # angle: deployed
    monkeypatch.delenv("PYTHONPATH", raising=False)
    target = tmp_path / "deployed"
    store, _log = h.deep_family(tmp_path)
    build = (
        "import sys; from pathlib import Path; sys.path.insert(0, '.'); "
        "from build_phases_ac_store import build_ac_store; "
        "build_ac_store(Path(sys.argv[1]), {}, False, False)"
    )
    built = h.base.run([sys.executable, "-c", build, target], h.base.REPO_ROOT / "scripts")
    assert built.returncode == 0, f"build_ac_store failed: {built.stderr}"
    command = target / "scripts" / "ac_store" / "close_finished_parents.py"
    assert command.is_file(), "close_finished_parents.py was not deployed"

    answer = h.climb(store, DEEP, command=command)

    assert h.ids(answer["closed"]) == THREE_PARENTS, answer
    assert (command.parent / "_proof_run.py").is_file(), "_proof_run.py not deployed"
