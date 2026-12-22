"""TQ-700b-3: the DEPLOYED step prints the same rootdir-relative ids from any start directory.

Runs ``run_tests.py`` from the shared reference layout as a subprocess started in two different
working directories, over two checkouts of one project, and reads each printed answer.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700g1_support as G  # noqa: E402

FX = (
    "import pytest\n\n\n"
    "def test_one():\n    assert True\n\n\n"
    '@pytest.mark.parametrize("x", [1, 2], ids=["a-1", "b 2"])\n'
    "def test_p(x):\n    assert True\n"
)
EXPECTED = ["tests/test_fx.py::test_one", "tests/test_fx.py::test_p[a-1]",
            "tests/test_fx.py::test_p[b 2]"]


def _answer_from(layout: Path, root: Path, start_dir: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, str(G.step_script(layout)), "--test-root", str(root),
         "--paths", "tests/test_fx.py"],
        capture_output=True, text=True, timeout=180, check=False, cwd=str(start_dir))
    return G.one_object(proc)


@pytest.mark.shared_layout_reader
def test_deployed_step_prints_rootdir_relative_ids_from_any_start_directory(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-3
    # angle: reachability
    """Same ids, no absolute prefix, whether the step is started in the checkout or elsewhere,
    and the printed ids are what a comparison of the two answers consumes."""
    base, wt = tmp_path / "base-checkout", tmp_path / "wt"
    for root in (base, wt):
        (root / "tests").mkdir(parents=True)
        (root / "tests" / "test_fx.py").write_text(FX, encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    first = _answer_from(shared_reference_layout, base, base)
    second = _answer_from(shared_reference_layout, wt, elsewhere)
    for answer in (first, second):
        assert sorted(t["nodeid"] for t in answer["tests"]) == sorted(EXPECTED), answer["tests"]
        assert {t["file"] for t in answer["tests"]} == {"tests/test_fx.py"}
    assert sorted(t["nodeid"] for t in first["tests"]) == sorted(t["nodeid"] for t in second["tests"])

    # consumed in control flow: the comparison matches every test across the two locations
    sys.path.insert(0, str(G.REPO_ROOT / "scripts" / "ac_store"))
    from _rt_compare import compare_runs

    comparison = compare_runs(first, second)
    assert comparison["comparable"] is True, (comparison["reason"], comparison["differing"])
    assert [t["category"] for t in comparison["tests"]] == ["unchanged_passing"] * 3
