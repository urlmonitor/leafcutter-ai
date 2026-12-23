"""
MODULE: unit_tests/ac_store/test_acs_1800e_4.py
GOAL: Tests for ACS-1800e-4 - a composite with an unfinished child is refused done, and
    marking a child done never marks (or touches) its parent.
    Fixture: frozen byte copies of the LIVE composite ACS-1100a-4 and its children
    ACS-1100a-4-i and ACS-1100a-4-ii (tests/fixtures/ac_record_writer/*.yaml.frozen, LF and
    CRLF by byte conversion) in a real ``git init`` repository.  ACS-1100a-4-i is made done by
    a byte-level edit of its frozen ``work_status`` line (the only edit) and given a passing
    tagged test; ACS-1100a-4-ii stays todo; nothing is tagged for the parent itself (the
    oracle's direct-tag exemption would otherwise judge the parent by its own test).  The
    real command is run as a subprocess; the oracle is the real one, nothing is mocked.
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800e_support import loaded_work_status, run_cmd, store_snapshot  # noqa: E402
from _ac_record_support import FIXTURE_DIR, variant  # noqa: E402

ENDINGS = ("lf", "crlf")
PARENT, CHILD_I, CHILD_II = "ACS-1100a-4", "ACS-1100a-4-i", "ACS-1100a-4-ii"
_STORE_DIR = "ac-store/ACS-1100-honest-coverage-answers"


@dataclass
class Family:
    root: Path
    store: Path

    def path(self, ac_id: str) -> Path:
        return self.store / _STORE_DIR / f"{ac_id}.yaml"

    def bytes_of(self, ac_id: str) -> bytes:
        return self.path(ac_id).read_bytes()

    def tag_test(self, ac_id: str, name: str) -> None:
        """A passing test tagged ``# covers: <ac_id>`` (the child's own tag, never the parent's)."""
        (self.root / "unit_tests" / f"test_{name}.py").write_text(
            f"def test_{name}():\n    # covers: {ac_id}\n    assert True\n", encoding="utf-8")


def _set_status(ac_id: str, args: list[str]) -> list[str]:
    return ["set-field", "--id", ac_id, "--field", "work_status", "--value-json", *args]


def _done_args(ac_id: str) -> list[str]:
    return _set_status(ac_id, ['"done"'])


def make_family(tmp_path: Path, ending: str) -> Family:
    """Real git repo holding the three frozen live records; -i done and proven, -ii todo, parent untagged."""
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True, timeout=60)
    store = root / "docs" / "acceptance-criteria"
    (store / _STORE_DIR).mkdir(parents=True)
    (root / "unit_tests").mkdir()
    family = Family(root, store)
    for ac_id in (PARENT, CHILD_I, CHILD_II):
        frozen_lf = (FIXTURE_DIR / f"{ac_id}.yaml.frozen").read_bytes()
        if ac_id == CHILD_I:
            assert frozen_lf.count(b"work_status: todo") == 1
            frozen_lf = frozen_lf.replace(b"work_status: todo", b"work_status: done")
        family.path(ac_id).write_bytes(variant(frozen_lf, ending))
    family.tag_test(CHILD_I, "acs_1100a_4_i_proof")
    assert loaded_work_status(family.bytes_of(PARENT)) == "todo"
    assert loaded_work_status(family.bytes_of(CHILD_I)) == "done"
    assert loaded_work_status(family.bytes_of(CHILD_II)) == "todo"
    return family


@pytest.mark.parametrize("ending", ENDINGS)
def test_composite_with_an_unfinished_child_is_refused_naming_that_child(tmp_path, ending):
    # covers: ACS-1800e-4
    # angle: reachability
    """AC-1: done on ACS-1100a-4 with -ii todo is refused_done_proof and the verdict names exactly -ii."""
    family = make_family(tmp_path, ending)
    proc, answer = run_cmd(family.root, _done_args(PARENT))
    assert answer["outcome"] == "refused_done_proof", (proc.returncode, answer)
    assert proc.returncode != 0, "a refusal must exit non-zero"
    verdict = answer.get("verdict")
    assert isinstance(verdict, dict), f"the refusal carries no verdict: {answer}"
    assert verdict.get("eligible") is False
    assert verdict.get("unfinished_children") == [CHILD_II], verdict
    assert CHILD_II in answer.get("reason", ""), f"the reason must name the unfinished child: {answer}"
    assert CHILD_I not in verdict["unfinished_children"], "the proven child must not be named as unfinished"


@pytest.mark.parametrize("ending", ENDINGS)
def test_parent_file_is_byte_identical_after_the_refusal(tmp_path, ending):
    # covers: ACS-1800e-4
    # angle: real_artifact
    """AC-1: ACS-1100a-4 bytes (and the whole store) equal before and after the refused request."""
    family = make_family(tmp_path, ending)
    before_parent = family.bytes_of(PARENT)
    before_store = store_snapshot(family.store)
    _, answer = run_cmd(family.root, _done_args(PARENT))
    assert answer["outcome"] == "refused_done_proof", answer
    assert family.bytes_of(PARENT) == before_parent
    assert store_snapshot(family.store) == before_store, "the refusal must leave no stray file or change in the store"


@pytest.mark.parametrize("ending", ENDINGS)
def test_proven_child_done_lands_for_the_child(tmp_path, ending):
    # covers: ACS-1800e-4
    # angle: criterion
    """AC-2: -ii set done with a passing test tagged for it lands, and its own file loads done."""
    family = make_family(tmp_path, ending)
    family.tag_test(CHILD_II, "acs_1100a_4_ii_proof")
    proc, answer = run_cmd(family.root, _done_args(CHILD_II))
    assert answer["outcome"] == "landed", (proc.returncode, answer)
    assert proc.returncode == 0
    assert loaded_work_status(family.bytes_of(CHILD_II)) == "done"
    assert CHILD_II in str(answer), f"the answer must be about {CHILD_II}: {answer}"


@pytest.mark.parametrize("ending", ENDINGS)
def test_marking_a_child_done_never_touches_the_parent_file(tmp_path, ending):
    # covers: ACS-1800e-4
    # angle: discrimination
    """AC-2: after -ii landed, ACS-1100a-4 bytes equal the original and still load work_status todo."""
    family = make_family(tmp_path, ending)
    original_parent = family.bytes_of(PARENT)
    family.tag_test(CHILD_II, "acs_1100a_4_ii_proof")
    _, answer = run_cmd(family.root, _done_args(CHILD_II))
    assert answer["outcome"] == "landed", answer
    assert loaded_work_status(family.bytes_of(CHILD_II)) == "done", "control: the child really changed"
    assert family.bytes_of(PARENT) == original_parent, "marking a child done rewrote its parent"
    assert loaded_work_status(family.bytes_of(PARENT)) == "todo"
    assert not list(family.store.rglob("*.lock")) and not list(family.store.rglob("*.tmp")), "stray lock/temp file"


@pytest.mark.parametrize("ending", ENDINGS)
def test_composite_lands_once_both_children_are_done_and_proven(tmp_path, ending):
    # covers: ACS-1800e-4
    # angle: criterion
    """AC-3: with both children done and proven, done on ACS-1100a-4 is landed (pairing control of the refusal)."""
    family = make_family(tmp_path, ending)
    _, refused = run_cmd(family.root, _done_args(PARENT))
    assert refused["outcome"] == "refused_done_proof", refused
    family.tag_test(CHILD_II, "acs_1100a_4_ii_proof")
    _, child = run_cmd(family.root, _done_args(CHILD_II))
    assert child["outcome"] == "landed", child
    proc, answer = run_cmd(family.root, _done_args(PARENT))
    assert answer["outcome"] == "landed", (proc.returncode, answer)
    assert loaded_work_status(family.bytes_of(PARENT)) == "done"


@pytest.mark.parametrize("ending", ENDINGS)
def test_composite_is_refused_while_a_tagged_child_is_still_todo(tmp_path, ending):
    # covers: ACS-1800e-4
    # angle: discrimination
    """A child with a passing covers tag but work_status todo is still unfinished: done on the parent is
    refused naming that child, as the commit hook's composite rule would refuse it (ACD-400a)."""
    family = make_family(tmp_path, ending)
    family.tag_test(CHILD_II, "acs_1100a_4_ii_proof")
    before = family.bytes_of(PARENT)
    proc, answer = run_cmd(family.root, _done_args(PARENT))
    assert answer["outcome"] == "refused_done_proof", (proc.returncode, answer)
    assert answer["verdict"]["unfinished_children"] == [CHILD_II], answer
    assert CHILD_II in answer["reason"], answer
    assert family.bytes_of(PARENT) == before


@pytest.mark.parametrize("ending", ENDINGS)
def test_retiring_a_record_without_authority_is_refused_so_done_stays_unproven(tmp_path, ending):
    # covers: ACS-1800e-3
    # angle: discrimination
    """status and superseded_by retire a record, and a retired record passes the done proof with no test.
    Both are refused without a requirement-defining role's authority, so done on the untagged child stays
    refused and its file is unchanged."""
    family = make_family(tmp_path, ending)
    before = family.bytes_of(CHILD_II)
    for field, value in (("superseded_by", f'["{CHILD_I}"]'), ("status", '"superseded_by"')):
        _, answer = run_cmd(family.root, ["set-field", "--id", CHILD_II, "--field", field, "--value-json", value])
        assert answer["outcome"] == "refused_no_authority", (field, answer)
        assert field in answer["reason"], (field, answer)
    _, answer = run_cmd(family.root, _done_args(CHILD_II))
    assert answer["outcome"] == "refused_done_proof", answer
    assert family.bytes_of(CHILD_II) == before
