"""
MODULE: unit_tests/ac_store/test_acd_600c_2_review.py
GOAL: Regression tests for faults the review of the ACD-600c-2 / -2-i build found:
    report-only and closing must agree, the run-wide proof must change no verdict
    and run no extra test, no linked test file may run twice, an unreadable child
    must hold its parent open, and a failed climb must still say what it closed.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_2_helpers as h  # noqa: E402
from _acd_600c_2_helpers import DEEP, FIN, GOAL, LOW, MID, OTHER  # noqa: E402


def _verdicts(answer: dict, closing_key: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Which parents close, and which stay open with which reason_code."""
    stays = [(e["id"], e["reason_code"]) for e in answer["not_closed"]]
    return h.ids(answer[closing_key]), stays


@pytest.mark.parametrize(
    ("passing", "expected"),
    [
        pytest.param(False, ([], [(MID, "writer_refused")]), id="failing_own_test"),
        pytest.param(True, ([MID, GOAL], []), id="passing_own_test_control"),
    ],
)
def test_report_only_and_closing_agree_on_a_parent_with_its_own_test(
    tmp_path: Path, passing: bool, expected: tuple
) -> None:
    # covers: ACD-600c-2
    # angle: discrimination
    store = h.family(tmp_path)
    store.cover(MID, passing=passing)
    before = h.files_of(store)

    report = h.climb(store, FIN, "--report-only")
    assert h.files_of(store) == before
    closing = h.climb(store, FIN)

    assert _verdicts(closing, "closed") == expected, closing
    assert _verdicts(report, "would_close") == _verdicts(closing, "closed"), report


def test_a_manual_link_does_not_run_an_already_run_file_again(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: discrimination
    store, log = h.deep_family(tmp_path)
    # The goal's selection gains a _MANUAL link; the other files ran for the lower parents.
    sib_test = store.test_root / "test_sib.py"
    sib_test.write_text(
        sib_test.read_text(encoding="utf-8").replace("():\n", "_MANUAL():\n"), encoding="utf-8"
    )

    answer = h.climb(store, DEEP)

    assert h.ids(answer["closed"]) == [LOW, MID, GOAL], answer
    assert Counter(h.executed(log)) == Counter(h.LEAVES)


_WRITER_DRIVER = """\
from _proof_run import ProofRun
from mark_ac_done import mark_ac_done

ac_root, test_root = Path(sys.argv[2]), Path(sys.argv[3])
extra = {}
if sys.argv[4] == "with":
    extra["proof_run"] = ProofRun(ac_root=ac_root, test_root=test_root)
print(json.dumps(mark_ac_done("BO-9500a", ac_root, test_root=test_root, **extra)))
"""


@pytest.mark.parametrize("tagged", [LOW, MID], ids=["child", "parent"])
def test_a_module_level_covers_tag_gets_the_same_verdict_with_the_run_wide_proof(
    tmp_path: Path, tagged: str
) -> None:
    # covers: ACD-600c-2
    # angle: discrimination
    results = {}
    for form in ("without", "with"):
        store = h.project(tmp_path / form)
        # An L2 parent needs a test of its own, so its tag matters too.
        store.record(MID, work_status="todo", covered_by=[LOW])
        store.record(LOW)
        if tagged != LOW:
            store.cover(LOW)
        tag = "# " + "covers: " + tagged
        (store.test_root / "test_module_tag.py").write_text(
            f"{tag}\n\n\ndef test_module_tag():\n    assert True\n", encoding="utf-8"
        )

        code = h.drive(store, _WRITER_DRIVER, store.ac_root, store.test_root, form)

        results[form] = (code, store.read(MID)["work_status"])

    assert results["with"] == results["without"], results


_VITEST_DRIVER = """\
import done_proof
from parent_rollup import roll_up

calls = []


def failing_vitest(test_files, *, project_dir):
    calls.extend(Path(f).name for f in test_files)
    return {str(f): "FAILED" for f in test_files}


done_proof.run_vitest_and_parse = failing_vitest
ac_root, test_root = Path(sys.argv[2]), Path(sys.argv[3])
answer = roll_up(sys.argv[4].split(","), ac_root=ac_root, test_root=test_root)
print(json.dumps({"calls": calls, "answer": answer}))
"""


def test_a_failing_typescript_file_runs_once_however_many_parents_link_it(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: discrimination
    store = h.project(tmp_path)
    kids = [LOW, OTHER + "a"]
    for parent, kid in zip((MID, OTHER), kids):
        store.record(parent, level="L1", work_status="todo", covered_by=[kid])
        store.record(kid)
    tags = "".join("// " + "covers: " + kid + "\n" for kid in kids)
    (store.test_root / "shared.test.ts").write_text(tags, encoding="utf-8")

    out = h.drive(store, _VITEST_DRIVER, store.ac_root, store.test_root, ",".join(kids))

    stays = sorted((e["id"], e["reason_code"]) for e in out["answer"]["not_closed"])
    assert stays == [(MID, "child_without_proof"), (OTHER, "child_without_proof")], out
    assert Counter(out["calls"]) == Counter(["shared.test.ts"]), out["calls"]


@pytest.mark.parametrize(
    "start",
    [["--parent", MID], ["--from", LOW], ["--from", LOW, "--report-only"]],
    ids=["parent", "from", "report_only"],
)
def test_an_undecodable_child_named_only_by_parent_keeps_the_parent_open(
    tmp_path: Path, start: list[str]
) -> None:
    # covers: ACD-600c-2-i
    # angle: failure
    store = h.project(tmp_path)
    store.record(MID, level="L1", work_status="todo", covered_by=[LOW])
    store.record(LOW)
    store.cover(LOW)
    child = store.record("BO-7700", work_status="todo", parent=MID)
    data = store.read("BO-7700") | {"title": "caf\u00e9"}
    child.write_bytes(yaml.safe_dump(data, sort_keys=False, allow_unicode=True).encode("cp1252"))
    before = store.path(MID).read_bytes()
    argv = [sys.executable, h.base.COMMAND, "--ac-root", store.ac_root,
            "--test-root", store.test_root, *start]

    answer = h.base.answer_of(h.base.run(argv, store.root))

    assert store.path(MID).read_bytes() == before, answer
    assert answer["closed"] == [] and answer["would_close"] == [], answer
    assert _verdicts(answer, "closed")[1] == [(MID, "record_unreadable")], answer
    assert "BO-7700.yaml" in answer["not_closed"][0]["reason"], answer


def test_an_exception_on_the_second_parent_keeps_the_first_in_closed(tmp_path: Path) -> None:
    # covers: ACD-600c-2
    # angle: failure
    store = h.family(tmp_path)
    # The writer, asked once per parent by id, blows up on the second one.
    body = (
        f"if ac_id == {GOAL!r}:\n        raise RuntimeError('boom')\n"
        "    return _real(*args, **kwargs)"
    )
    driver = store.root / "raising_writer.py"
    driver.write_text(h.base._RECORDER.replace("__BODY__", body), encoding="utf-8")
    argv = [sys.executable, driver, h.base.AC_STORE_SRC, h.base.COMMAND,
            store.root / "writer_calls.jsonl", *h.command_args(store, FIN)]

    proc = h.base.run(argv, store.root)

    answer = json.loads(proc.stdout)
    assert store.read(MID)["work_status"] == "done", proc.stderr
    assert proc.returncode == 1 and answer["error"], answer
    assert h.ids(answer["closed"]) == [MID], answer


_SELECTION_DRIVER = """\
from _proof_run import ProofRun
from done_proof import verify_done_eligible

ac_root, test_root, log = (Path(a) for a in sys.argv[2:5])
out = {}
for form in ("without", "with"):
    log.write_text("", encoding="utf-8")
    extra = {}
    if form == "with":
        extra["proof_run"] = ProofRun(ac_root=ac_root, test_root=test_root)
    verdict = verify_done_eligible("BO-9500a-1", ac_root=ac_root, test_root=test_root, **extra)
    out[form] = {"ran": log.read_text(encoding="utf-8").split(), "eligible": verdict["eligible"]}
print(json.dumps(out))
"""


def test_the_run_wide_proof_runs_no_test_the_plain_proof_would_not_run(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: discrimination
    store = h.project(tmp_path)
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\nmarkers =\n    manual: run by hand only\naddopts = -m \"not manual\"\n",
        encoding="utf-8",
    )
    store.record(LOW)
    store.record(FIN)
    log = tmp_path / "ran.log"

    def source(name: str, ac_id: str | None = None, mark: str = "") -> str:
        tag = "    # " + "covers: " + ac_id + "\n" if ac_id else ""
        return (
            f"{mark}def {name}():\n{tag}"
            f"    with open({str(log)!r}, 'a', encoding='utf-8') as fh:\n"
            f"        fh.write('{name}\\n')\n\n\n"
        )

    (store.test_root / "test_a.py").write_text(source("test_pay_MANUAL", LOW), encoding="utf-8")
    (store.test_root / "test_b.py").write_text(
        "import pytest\n\n\n"
        + source("test_other", LOW)
        + source("test_deploy", FIN)
        + source("test_deploy_to_live_MANUAL", mark="@pytest.mark.manual\n"),
        encoding="utf-8",
    )

    out = h.drive(store, _SELECTION_DRIVER, store.ac_root, store.test_root, log)

    assert sorted(out["without"]["ran"]) == ["test_other", "test_pay_MANUAL"], out
    assert out["without"]["eligible"] is True and out["with"]["eligible"] is True, out
    assert not Counter(out["with"]["ran"]) - Counter(out["without"]["ran"]), out


def test_both_forms_agree_on_a_parent_with_two_work_status_lines(tmp_path: Path) -> None:
    # covers: ACD-600c-2
    # angle: discrimination
    store = h.family(tmp_path)
    with store.path(MID).open("a", encoding="utf-8") as fh:
        fh.write("work_status: todo\n")

    report = h.climb(store, FIN, "--report-only")
    closing = h.climb(store, FIN)

    assert _verdicts(report, "would_close") == _verdicts(closing, "closed"), (report, closing)


_HANDED_IN_DRIVER = """\
from _proof_run import ProofRun
from parent_rollup import judge_parent, roll_up

ac_root, test_root = Path(sys.argv[2]), Path(sys.argv[3])
run = ProofRun(ac_root=ac_root, test_root=test_root)
first = judge_parent("BO-9500a-1", ac_root=ac_root, test_root=test_root, proof_run=run)
built = []
real = ProofRun.__init__


def counting(self, *args, **kwargs):
    built.append(1)
    real(self, *args, **kwargs)


ProofRun.__init__ = counting
answer = roll_up(["BO-9500a-1-i"], ac_root=ac_root, test_root=test_root, proof_run=run)
print(json.dumps({"first": first["outcome"], "built": len(built), "answer": answer}))
"""


def test_roll_up_uses_a_handed_in_proof_run_and_builds_no_second_one(tmp_path: Path) -> None:
    # covers: ACD-600c-2-i
    # angle: criterion
    store, log = h.deep_family(tmp_path)

    out = h.drive(store, _HANDED_IN_DRIVER, store.ac_root, store.test_root)

    assert out["first"] == "would_close" and out["built"] == 0, out
    assert h.ids(out["answer"]["closed"]) == [LOW, MID, GOAL], out
    # The tests judge_parent ran through the object are not started again.
    assert Counter(h.executed(log)) == Counter(h.LEAVES)


_PLAIN_DRIVER = """\
from done_proof import verify_done_eligible

roots = {"ac_root": Path(sys.argv[2]), "test_root": Path(sys.argv[3])}
print(json.dumps([verify_done_eligible(i, **roots)["eligible"] for i in sys.argv[4:]]))
"""


@pytest.mark.parametrize(
    ("opting", "plain"),
    [("BO-7100", "BO-7200"), ("BO-7200", "BO-7100")],
    ids=["manual_parent_judged_first", "plain_parent_judged_first"],
)
def test_one_parents_manual_opt_in_does_not_prove_another_parent(
    tmp_path: Path, opting: str, plain: str
) -> None:
    # covers: ACD-600c-2-i
    # angle: discrimination
    store = h.project(tmp_path)
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\nmarkers =\n    manual: run by hand only\naddopts = -m \"not manual\"\n",
        encoding="utf-8",
    )
    for parent in (opting, plain):
        store.record(parent, level="L1", work_status="todo", covered_by=[parent + "a", parent + "b"])
        store.record(parent + "a")
        store.record(parent + "b")
    tag = "    # " + "covers: "
    # One manual-marked test without the _MANUAL suffix, linked under both parents.
    (store.test_root / "test_live.py").write_text(
        "import pytest\n\n\n@pytest.mark.manual\ndef test_live():\n"
        f"{tag}{opting}a\n{tag}{plain}a\n    pass\n",
        encoding="utf-8",
    )
    for name, kid in (("test_by_hand_MANUAL", opting + "b"), ("test_ordinary", plain + "b")):
        (store.test_root / f"test_{kid[3:]}.py").write_text(
            f"def {name}():\n{tag}{kid}\n    pass\n", encoding="utf-8"
        )
    assert h.drive(
        store, _PLAIN_DRIVER, store.ac_root, store.test_root, opting, plain
    ) == [True, False]
    before = store.path(plain).read_bytes()
    kids = ",".join(p + k for p in (opting, plain) for k in "ab")

    report = h.climb(store, kids, "--report-only")
    closing = h.climb(store, kids)

    for answer, key in ((report, "would_close"), (closing, "closed")):
        assert h.ids(answer[key]) == [opting], answer
        assert h.ids(answer["not_closed"]) == [plain], answer
    assert store.path(plain).read_bytes() == before


@pytest.mark.parametrize("start", [["--parent", MID], ["--from", LOW]], ids=["parent", "from"])
def test_a_todo_child_in_a_file_with_bare_cr_line_endings_keeps_the_parent_open(
    tmp_path: Path, start: list[str]
) -> None:
    # covers: ACD-600c-2-i
    # angle: boundary
    store = h.project(tmp_path)
    store.record(MID, level="L1", work_status="todo", covered_by=[LOW])
    store.record(LOW)
    store.cover(LOW)
    child = store.record("BO-7700", work_status="todo", parent=MID)
    child.write_bytes(child.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r"))
    before = store.path(MID).read_bytes()
    argv = [sys.executable, h.base.COMMAND, "--ac-root", store.ac_root,
            "--test-root", store.test_root, *start]

    answer = h.base.answer_of(h.base.run(argv, store.root))

    assert store.path(MID).read_bytes() == before, answer
    assert _verdicts(answer, "closed") == ([], [(MID, "open_child")]), answer
