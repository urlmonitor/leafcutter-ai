"""TQ-700g-2-ii: the function behind each test is named as defined in the source file.

Runs the DEPLOYED step (shared reference layout) on a file with an async test, a decorated test
whose decorator keeps its name, one whose decorator does not, and a method on class TestK.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g2_support as G  # noqa: E402

SOURCE_NAMES = ("test_async", "test_wrapped", "test_renamed", "test_m", "test_param_colons")
WRAPPER_NAMES = ("zz_inner_wrapper", "inner_preserved", "inner")


def _answer(layout: Path, tmp_path: Path) -> dict:
    root = G.project(tmp_path, "test_functions.py", G.FUNCTIONS)
    answer, _ = G.run(layout, root, "tests/test_functions.py")
    return answer


def _function_of(entry: dict) -> str:
    """The bare function name: the method name when the entry names its class as ``TestK::m``."""
    return entry["function"].replace(".", "::").split("::")[-1]


@pytest.mark.shared_layout_reader
def test_function_names_the_source_defined_function_for_async_decorated_and_class_tests(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-2-ii
    # angle: boundary
    """One entry per source test, each naming the function as defined; test_m sits in TestK."""
    tests = G.tests_of(_answer(shared_reference_layout, tmp_path))
    assert sorted(_function_of(t) for t in tests) == sorted(SOURCE_NAMES), tests
    method = [t for t in tests if _function_of(t) == "test_m"][0]
    assert "TestK" in method["nodeid"] or "TestK" in method["function"], method


@pytest.mark.shared_layout_reader
def test_no_entry_function_is_the_decorators_inner_wrapper_name(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-2-ii
    # angle: discrimination
    """A name-losing decorator's inner name never leaks; the function resolves from the source's
    syntax tree, so the covers tag on the test_renamed body still links to the entry."""
    tests = G.tests_of(_answer(shared_reference_layout, tmp_path))
    for entry in tests:
        assert entry["function"] not in WRAPPER_NAMES, entry
        assert not any(name in entry["function"] for name in WRAPPER_NAMES), entry
        assert entry["function"] not in entry["nodeid"].split("::")[0], entry
        # Not recovered from the node id text: the "a::b" case id would cut it to "b]".
        assert _function_of(entry) in SOURCE_NAMES, entry
    renamed = [t for t in tests if _function_of(t) == "test_renamed"]
    assert len(renamed) == 1, tests
    # The covers tag sits in the source body; a runtime wrapper object has no such source.
    assert "TQ-700g-2-ii" in G.cover_ids(renamed[0]), renamed[0]


@pytest.mark.shared_layout_reader
def test_step_cli_names_decorated_and_async_tests_correctly(shared_reference_layout, tmp_path):
    # covers: TQ-700g-2-ii
    # angle: reachability
    """The deployed step, run as a subprocess, prints the source-defined function names."""
    root = G.project(tmp_path, "test_functions.py", G.FUNCTIONS)
    answer, _ = G.run(shared_reference_layout, root, "tests/test_functions.py")
    assert sorted(_function_of(t) for t in G.tests_of(answer)) == sorted(SOURCE_NAMES)
