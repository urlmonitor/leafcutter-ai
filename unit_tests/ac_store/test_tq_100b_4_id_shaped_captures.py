"""
MODULE: unit_tests/ac_store/test_tq_100b_4_id_shaped_captures.py
GOAL: RED stubs for TQ-100b-4 -- the canonical coverage-tag reader must list only
    acceptance-criterion-id-shaped values among its unresolved captures.

NOTE ON THE AC's NUMBERS: the AC quotes 80 / 16 / 680 / 600 / 2,328 measured on an
    older tree. The committed tree has grown, so the stale cap cannot be met by a
    pure shape filter. The test pins the AC's intent exactly instead, live: the
    reader and the pre-narrowing grammar scan the same tree, and every tag line
    keeps its id-shaped capture, drops any other capture, and gains nothing else
    (a comma-separated line is read from its first id on). A frozen snapshot of
    the tree would break whenever a tagged test is added.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _tq_100b_support as sup  # noqa: E402

_ARTIFACTS = [
    '"', "'", "{ac_id}", "{self.child_a_id}", "{nonexistent_id}", "<AC-ID>", "<id>",
    "<deprecated-id>", "the", "tag", "tags", "config", "a", "fail-open", "Finding",
]
# FIN-001 is not here: every "covers: FIN-001" in unit_tests/ is fixture text inside
# a string literal, which TQ-100b-4-ii says is not a tag.
# The id-shaped controls this file once kept (ACD-1200a-1, ACS-100i-4, AC-N, ADR-015)
# were fixed or turned into "refs:" by TQ-100c-3; the committed tree has no unresolved tag.
_NAMED_FILES = [
    "ac_store/test_done_proof_js.py", "ac_store/test_done_proof_composite.py",
    "ac_store/test_bo2500a_done_proof.py", "ac_store/test_pytest_ac_enforcement.py",
    "commit_guardian/test_bo2500b_done_proof_hook.py", "commit_guardian/test_check_test_ac_tags.py",
    "commit_guardian/test_done_proof_excludes_fixtures.py", "build_orchestration/test_bo2400a_fast_lane.py",
]


@pytest.fixture(scope="module", autouse=True)
def _warm_ac_status_maps():
    """Build the two AC-status maps (source reader, deployed reader) concurrently.

    Each map is a ~40 s walk of the AC store; run_scan memoises it per reader copy
    (see _tq_100b_support), so doing both up front in parallel -- the deployed one
    includes producing the shared deployed layout -- leaves every test a quick scan.
    """
    from concurrent.futures import ThreadPoolExecutor

    def warm_source():
        with tempfile.TemporaryDirectory() as tmp:
            sup.run_scan(sup.SOURCE_AC_STORE, sup.make_probe_tree(Path(tmp)))

    def warm_deployed():
        with tempfile.TemporaryDirectory() as tmp:
            sup.run_scan(sup.deployed_scripts_dir() / "ac_store", sup.make_probe_tree(Path(tmp)))

    with ThreadPoolExecutor(max_workers=2) as pool:
        for fut in [pool.submit(warm_source), pool.submit(warm_deployed)]:
            fut.result()
    yield


class TestIdShapedCaptures(unittest.TestCase):
    def test_unresolved_covers_captures_over_committed_tree_are_all_id_shaped(self):
        # covers: TQ-100b-4
        # angle: real_artifact
        """Run the project's own scanner over the committed unit_tests tree; every
        unresolved capture must be id-shaped, the named artifacts absent, and the
        tree free of unresolved tags since TQ-100c-3."""
        for rel in _NAMED_FILES:
            self.assertTrue((sup.UNIT_TESTS / rel).is_file(), rel)
        got = sup.run_scan(sup.SOURCE_AC_STORE, sup.UNIT_TESTS)
        unresolved = got["unresolved"]
        self.assertEqual([], [v for v in unresolved if not sup.ID_SHAPE.fullmatch(v)])
        self.assertEqual([], [v for v in _ARTIFACTS if v in unresolved])
        self.assertEqual([], unresolved)

    def test_resolved_tag_set_is_unchanged_by_the_narrowing(self):
        # covers: TQ-100b-4
        # angle: criterion
        """Against the pre-narrowing grammar over the same tree: every id-shaped
        capture is read unchanged (so every resolved id keeps its record count),
        only non-id-shaped captures are dropped, and no tag line is added."""
        mismatches, dropped = sup.narrowing_mismatches(sup.SOURCE_AC_STORE, sup.UNIT_TESTS)
        self.assertEqual([], mismatches)
        self.assertGreater(dropped, 0)

    def test_done_proof_verdict_lists_only_id_shaped_dangling_tags_via_its_entry_point(self):
        # covers: TQ-100b-4
        # angle: reachability
        """verify_done_eligible, the call the done-proof gate runs, executed in a fresh
        subprocess over the real tree: its emitted dangling list holds only id-shaped
        values, and is not empty (control: the verdict still reports)."""
        got = sup.run_scan(sup.SOURCE_AC_STORE, sup.UNIT_TESTS, mode="verdict")
        dangling = got["dangling"]
        self.assertEqual([], [v for v in dangling if not sup.ID_SHAPE.fullmatch(v)])
        self.assertEqual([], [v for v in _ARTIFACTS if v in dangling])
        self.assertTrue(dangling)

    @pytest.mark.shared_layout_reader
    @pytest.mark.usefixtures("shared_reference_layout")
    def test_deployed_done_proof_copy_applies_the_narrowing(self):
        # covers: TQ-100b-4
        # angle: deployed
        """The DEPLOYED done_proof (real build.py deploy, fresh subprocess) gives the
        same narrowed unresolved list as the source tree, and narrows the same way."""
        deployed = sup.deployed_scripts_dir() / "ac_store"
        self.assertEqual(sup.run_scan(sup.SOURCE_AC_STORE, sup.UNIT_TESTS)["unresolved"],
                         sup.run_scan(deployed, sup.UNIT_TESTS)["unresolved"])
        mismatches, dropped = sup.narrowing_mismatches(deployed, sup.UNIT_TESTS)
        self.assertEqual([], mismatches)
        self.assertGreater(dropped, 0)


# --- multi-id tag lines (review finding on TQ-100b-4) -----------------------
# The repository really carries tag lines that name several ids separated by
# commas (for example in unit_tests/build_orchestration/test_bo_400e_3_iv_close.py
# and unit_tests/ac_driven_dev/test_designer_prompt/test_acd_2500c_1.py). The
# strict id-shape grammar must not drop such a line: at least its first id must
# be recognised by every one of the four readers.
_MULTI_FIRST, _MULTI_SECOND = "QQ-801", "QQ-802"
# Spelled in two pieces so this file never carries a literal tag line itself.
_MULTI_TAG_LINE = "# cov" + "ers: " + _MULTI_FIRST + ", " + _MULTI_SECOND

_READERS_DRIVER = textwrap.dedent(
    """\
    import importlib.util, json, shutil, sys, tempfile
    from pathlib import Path
    guardian_dir, tree = Path(sys.argv[1]), Path(sys.argv[2])
    test_file = tree / "test_multi.py"
    line = [l for l in test_file.read_text(encoding="utf-8").splitlines() if "covers:" in l][0]

    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    out = {}
    tags = load("check_test_ac_tags", guardian_dir / "check_test_ac_tags.py")
    out["R2_violations"] = [v.function if hasattr(v, "function") else str(v) for v in tags.check_file(test_file)]
    cov = load("check_ac_coverage", guardian_dir / "check_ac_coverage.py")
    out["R3_ids"] = sorted(cov.collect_covered_ids(tree))
    with tempfile.TemporaryDirectory() as lone:
        # the guardian dir copied WITHOUT a sibling ac_store: the import-fallback path
        shutil.copytree(guardian_dir, Path(lone) / "commit_guardian", ignore=shutil.ignore_patterns("__pycache__"))
        sys.path.insert(0, str(Path(lone) / "commit_guardian"))
        fb = load("check_done_proof_alone", Path(lone) / "commit_guardian" / "check_done_proof.py")
        m = fb.COVERS_TAG_RE.search(line)
        out["R1f_first"] = m.group(1) if m else None
    print(json.dumps(out))
    """
)


def _multi_id_tree(root: Path) -> Path:
    tree = root / "multi_tests"
    tree.mkdir()
    (tree / "test_multi.py").write_text(
        "def test_multi():\n    " + _MULTI_TAG_LINE + "\n    assert True\n", encoding="utf-8"
    )
    return tree


def _run_readers(tree: Path) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        driver = Path(tmp) / "_readers_driver.py"
        driver.write_text(_READERS_DRIVER, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(driver), str(sup.SOURCE_GUARDIAN_TEMPLATES), str(tree)],
            capture_output=True, text=True, timeout=600, cwd=str(sup.REPO_ROOT),
        )
    if proc.returncode != 0:
        raise AssertionError(f"readers driver failed rc={proc.returncode}: {proc.stderr[-1500:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


class TestMultiIdTagLines(unittest.TestCase):
    def test_comma_separated_tag_line_is_recognised_by_all_four_readers(self):
        # covers: TQ-100b-4
        # angle: discrimination
        # must_catch: id-shape grammar anchored so a comma after the first id rejects the whole line
        """A real test file whose one tag line lists two ids with a comma: the
        done-proof scanner (R1), the import-fallback copy (R1f), the tag-presence
        hook reader (R2) and the coverage reader (R3) each recognise the line."""
        with tempfile.TemporaryDirectory() as tmp:
            tree = _multi_id_tree(Path(tmp))
            scan = sup.run_scan(sup.SOURCE_AC_STORE, tree)
            readers = _run_readers(tree)
        self.assertIn(_MULTI_FIRST, scan["unresolved"], "R1 dropped the multi-id tag line")
        self.assertEqual(_MULTI_FIRST, readers["R1f_first"], "R1f dropped the multi-id tag line")
        self.assertEqual([], readers["R2_violations"], "R2 treats the multi-id tagged test as untagged")
        self.assertIn(_MULTI_FIRST, readers["R3_ids"], "R3 dropped the multi-id tag line")

    def test_every_id_on_a_comma_separated_tag_line_counts_for_done_proof_and_coverage(self):
        # covers: TQ-100b-4
        # angle: boundary
        """Each id named on the line (the second one too, the control for the
        first-id-only wrong version) is reported by R1 and by R3."""
        with tempfile.TemporaryDirectory() as tmp:
            tree = _multi_id_tree(Path(tmp))
            scan = sup.run_scan(sup.SOURCE_AC_STORE, tree)
            readers = _run_readers(tree)
        self.assertEqual([_MULTI_FIRST, _MULTI_SECOND], sorted(scan["unresolved"]))
        self.assertEqual([_MULTI_FIRST, _MULTI_SECOND], readers["R3_ids"])


if __name__ == "__main__":
    unittest.main()
