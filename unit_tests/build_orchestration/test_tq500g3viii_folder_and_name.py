"""
MODULE: unit_tests/build_orchestration/test_tq500g3viii_folder_and_name.py
GOAL: RED tests for TQ-500g-3-viii: a Python file named "test_*" or "*_test.py" is a test file only
    where its folder fits too, so a production module such as scripts/ac_store/test_enforcement.py
    is not taken for an existing test.
BUSINESS CONTEXT: The sweep check stopped on an edit to that production module, and no status of
    the sweep list is true for an edit to production code.
ARCHITECTURE: The first test runs the real consumer_sweep.py check on a real git repo (base commit
    in HEAD, the work uncommitted); the second reads is_test_path over a table of paths.
"""

from __future__ import annotations

from pathlib import Path

import unit_tests.build_orchestration._tq500g1_review_fixtures as rv
import unit_tests.build_orchestration._tq500g3i_fixtures as fx

MODULE = "scripts/ac_store/test_enforcement.py"
UNIT_TEST = "unit_tests/ac_store/test_retry.py"
INTEGRATION_TEST = "integration_tests/test_export.py"

# path -> (content at the base commit, content after the work)
WORK = {
    MODULE: ("def enforce():\n    return 1\n", "def enforce():\n    return 2\n"),
    UNIT_TEST: ("def test_retry_limit():\n    assert 3 == 3\n",
                "def test_retry_limit():\n    assert 3 == 3\n    assert 4 - 1 == 3\n"),
    INTEGRATION_TEST: ("def test_export_csv():\n    assert 'a,b' == 'a,b'\n",
                       "def test_export_csv():\n    assert 'a,b' == 'a,b'\n    assert 'x' != 'y'\n"),
}


def test_the_sweep_names_edits_in_test_folders_and_not_a_production_module_named_test(tmp_path: Path):
    # covers: TQ-500g-3-viii
    # angle: criterion
    # must_catch: a test_ name alone makes a Python file a test file
    root = tmp_path / "repo"
    fx.gitfx.init_repo(root)
    fx.write(root / ".gitignore", "__pycache__/\n")
    for rel, (base, _) in WORK.items():
        fx.write(root / rel, base)
    fx.gitfx.commit_all(root, "base")
    for rel, (_, changed) in WORK.items():
        fx.write(root / rel, changed)
    proc, out = fx.check(fx.Repo(root, tmp_path / "ac_store"))
    fx.assert_check_shape(proc, out)
    assert fx.pairs(out["unlisted"]) == {
        (UNIT_TEST, "test_retry_limit"), (INTEGRATION_TEST, "test_export_csv")}, out["unlisted"]
    assert out["passed"] is False and out["reason"] == "sweep list missing", out


# (repo-relative path, given test root, is a test file)
PATHS = [
    # test-named Python files outside every test folder
    (MODULE, None, False),
    ("Scripts/AC_Store/TEST_Enforcement.PY", None, False),
    ("src/pkg/test_app.py", None, False),
    ("src/pkg/app_test.py", None, False),
    ("src/latest/test_app.py", None, False),
    (MODULE, "unit_tests", False),
    # test-named Python files in a test folder
    ("tests/test_app.py", None, True),
    ("unit_tests/ac_store/test_retry.py", None, True),
    ("src/pkg/test/app_test.py", None, True),
    (INTEGRATION_TEST, None, True),
    ("Integration_Tests/Test_Export.py", None, True),
    # at the top of the project
    ("test_app.py", None, True),
    ("TEST_App.py", None, True),
    # no test name, in a test folder
    ("tests/helpers.py", None, True),
    ("unit_tests/ac_store/_fixtures.py", None, True),
    ("Unit_Tests/helpers.py", None, True),
    ("src/__tests__/setup.js", None, True),
    # conftest.py
    ("conftest.py", None, True),
    ("src/pkg/conftest.py", None, True),
    # TypeScript tests beside their component
    ("src/ui/Widget.test.ts", None, True),
    ("src/ui/Widget.test.tsx", None, True),
    ("src/ui/Widget.spec.ts", None, True),
    ("src/ui/Widget.Spec.TSX", None, True),
    # under the given test root
    ("src/pkg/test_app.py", "src/pkg", True),
    ("src/pkg/helpers.py", "SRC/Pkg/", True),
    # ordinary production files
    ("src/app.py", None, False),
    ("src/ui/Widget.tsx", None, False),
]


def test_which_paths_count_as_test_files():
    # covers: TQ-500g-3-viii
    # angle: boundary
    # must_catch: a test_ name alone makes a Python file a test file
    wrong = [(rel, root, expected) for rel, root, expected in PATHS
             if rv.scope_mod.is_test_path(rel, root) is not expected]
    assert wrong == [], f"(path, test root, expected) answered wrongly: {wrong}"
