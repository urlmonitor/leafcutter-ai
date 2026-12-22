"""TQ-700b-3: test ids read the same in both runs wherever each run was made, and name their file.

Every test drives the DEPLOYED step from the shared reference layout (TQ-600a) as a subprocess.
The two runs of one request are made in two different checkouts of the same project, as the AC
says (a base checkout and a workspace). A checkout has no pytest.ini of its own here, so pytest's
own rootdir is NOT the checkout: the step must still report ids relative to the checkout.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700b1_support as S  # noqa: E402
import _tq700g1_support as G  # noqa: E402

FX = (
    "import pytest\n\n\n"
    "def test_one():\n    assert True\n\n\n"
    '@pytest.mark.parametrize("x", [1, 2], ids=["a-1", "b 2"])\n'
    "def test_p(x):\n    assert True\n"
)
EXPECTED = ["tests/test_fx.py::test_one", "tests/test_fx.py::test_p[a-1]",
            "tests/test_fx.py::test_p[b 2]"]


def _checkout(root: Path) -> Path:
    """A checkout of the project: tests/test_fx.py and no ini file (pytest's rootdir is not it)."""
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "test_fx.py").write_text(FX, encoding="utf-8")
    return root


def _run(layout: Path, root: Path) -> dict:
    """One run answer printed by the real deployed step for tests/test_fx.py in *root*."""
    return S.real_answer(layout, root, "--paths", "tests/test_fx.py")


@pytest.mark.shared_layout_reader
def test_nodeids_in_both_answers_are_rootdir_relative_with_no_absolute_prefix(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-3
    # angle: criterion
    """Both answers (base checkout, workspace) hold exactly the rootdir-relative ids."""
    for name in ("base-checkout", "wt"):
        root = _checkout(tmp_path / name)
        answer = _run(shared_reference_layout, root)
        ids = sorted(t["nodeid"] for t in answer["tests"])
        assert ids == sorted(EXPECTED), (name, ids)
        assert not [i for i in ids if i.startswith("/") or str(root) in i], (name, ids)


@pytest.mark.shared_layout_reader
def test_runs_made_from_different_directories_match_each_test_to_its_counterpart(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-3
    # angle: discrimination
    """Wrong versions caught: ids matched in absolute form, and the fix reverted.

    The answers are derived from one real answer (never typed from scratch), with ids as a
    location-bound run would print them: base under /base-checkout, current under /wt. Controls:
    a test only the current run has stays absent_at_base; one that breaks now is newly_failing,
    so a normalisation that collapses everything into one category cannot pass.
    """
    base_root, cur_root = tmp_path / "base-checkout", tmp_path / "wt"
    template = S.real_template(shared_reference_layout, tmp_path)

    def run_at(root: Path, outcomes: dict[str, str]) -> dict:
        entries = []
        for name, outcome in outcomes.items():
            node = f"{root}/tests/test_fx.py::{name}"
            e = S.entry(node, outcome)
            e["file"] = f"{root}/tests/test_fx.py"
            entries.append(e)
        answer = S.derive(template, entries)
        answer["rootdir"] = answer["code_root"] = str(root)
        return answer

    base = run_at(base_root, {"test_one": "passed", "test_p[a-1]": "passed",
                              "test_p[b 2]": "passed"})
    current = run_at(cur_root, {"test_one": "passed", "test_p[a-1]": "passed",
                                "test_p[b 2]": "failed", "test_new": "passed"})
    base, current = G.json.loads(S.dumps(base)), G.json.loads(S.dumps(current))  # as printed
    comparison = S.load_compare().compare_runs(base, current)

    assert comparison["comparable"] is True, (comparison["reason"], comparison["differing"])
    got = {t["nodeid"]: t["category"] for t in comparison["tests"]}
    assert got == {
        "tests/test_fx.py::test_one": "unchanged_passing",
        "tests/test_fx.py::test_p[a-1]": "unchanged_passing",
        "tests/test_fx.py::test_p[b 2]": "newly_failing",
        "tests/test_fx.py::test_new": "absent_at_base",
    }, got
    assert [t["category"] for t in comparison["tests"]].count("absent_at_base") == 1


@pytest.mark.shared_layout_reader
def test_each_per_test_entry_names_its_file_relative_to_rootdir(shared_reference_layout, tmp_path):
    # covers: TQ-700b-3
    # angle: criterion
    """Every per-test entry of the run answer, and of the sorted comparison, names its file."""
    root = _checkout(tmp_path / "wt")
    answer = _run(shared_reference_layout, root)
    assert len(answer["tests"]) == 3
    assert {t["file"] for t in answer["tests"]} == {"tests/test_fx.py"}
    for t in answer["tests"]:
        assert t["nodeid"].split("::")[0] == t["file"], t
