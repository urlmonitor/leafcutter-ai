"""
MODULE: unit_tests/ac_store/test_tq_100b_4_ii_literal_position.py
GOAL: RED stubs for TQ-100b-4-ii -- the covers marker inside a string literal or
    embedded in larger docstring text yields no tag record; the outcome flips on
    position alone. Verdict contract: see _tq_100b_4_verdict_support.py.
"""

from __future__ import annotations

import ast
import io
import shutil
import sys
import tempfile
import tokenize
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _tq_100b_4_verdict_support as vs  # noqa: E402
import _tq_100b_support as sup  # noqa: E402

M = vs.MARK
_LITERAL_ID = "ACS-999z-9"
_GENUINE_FILES = [
    "ac_store/test_done_proof_js.py", "ac_store/test_done_proof_composite.py",
    "ac_store/test_bo2500a_done_proof.py", "commit_guardian/test_bo2500b_done_proof_hook.py",
    "build_orchestration/test_bo2400a_fast_lane.py",
]

_STRING_FILE = (
    "def test_fixture_text():\n"
    f"    {M}QQ-802\n"
    f"    src = \"{M}{_LITERAL_ID} \"\n"
    "    assert src\n"
)
_DOCSTRING_FILE = (
    "def test_docstring_fixture():\n"
    f"    {M}QQ-802\n"
    f"    \"\"\"Fixture input for a tagging test:\n    {M}{_LITERAL_ID}\n    \"\"\"\n"
    "    assert True\n"
)
_POSITION_FILE = f"{M}{_LITERAL_ID}\ndef test_in_position():\n    assert True\n"


def _literal_lines(path: Path) -> set[int]:
    """Lines whose covers marker sits inside a string literal that is not a
    docstring led by the marker (so it can never be a tag)."""
    text = path.read_text(encoding="utf-8")
    led = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            doc = ast.get_docstring(node, clean=True)
            if doc and doc.lstrip().startswith(M):
                led.add(node.body[0].lineno)
    lines = set()
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.STRING and tok.start[0] not in led:
            for i, row in enumerate(tok.string.split("\n")):
                if M.strip() in row:
                    lines.add(tok.start[0] + i)
    return lines


class TestLiteralPosition(unittest.TestCase):
    def _assert_no_literal_tag(self, source: str):
        with tempfile.TemporaryDirectory() as tmp:
            verdict = vs.run_verdict(vs.write_tree(Path(tmp), {"test_lit.py": source}))
        self.assertNotIn(_LITERAL_ID, vs.dangling_ids(verdict))
        self.assertNotIn(_LITERAL_ID, vs.malformed_values(verdict))
        # the genuine tag in the same file is still read
        self.assertEqual(["QQ-802"], vs.dangling_ids(verdict))

    def test_id_shaped_covers_text_inside_a_string_literal_yields_no_record(self):
        # covers: TQ-100b-4-ii
        # angle: criterion
        """Marker + id-shaped value inside a string literal, then (second case)
        embedded in a docstring: no record, no dangling, no malformed."""
        self._assert_no_literal_tag(_STRING_FILE)
        self._assert_no_literal_tag(_DOCSTRING_FILE)

    def test_real_tags_in_the_committed_tag_mechanism_files_survive_the_position_rule(self):
        # covers: TQ-100b-4-ii
        # angle: real_artifact
        """Over the committed tree and over verbatim copies of its real files with
        one literal-position id appended: every file keeps genuine tags, none is
        recorded on a literal line, and the appended literal is not recorded."""
        records = sup.run_scan(sup.SOURCE_AC_STORE, sup.UNIT_TESTS, mode="records")
        for rel in _GENUINE_FILES:
            path = sup.UNIT_TESTS / rel
            mine = [(loc, i) for loc, i in records if loc.rsplit(":", 1)[0].replace("\\", "/").endswith(rel)]
            self.assertTrue(mine, f"{rel} lost all its genuine tags")
            literal = _literal_lines(path)
            self.assertEqual([], [m for m in mine if int(m[0].rsplit(":", 1)[1]) in literal], rel)
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "real_copy"
            tree.mkdir()
            for rel in _GENUINE_FILES:
                shutil.copy2(sup.UNIT_TESTS / rel, tree / rel.replace("/", "__"))
            with open(tree / "ac_store__test_done_proof_js.py", "a", encoding="utf-8") as fh:
                fh.write("\n\ndef test_appended_literal():\n"
                         f"    text = '{M}{_LITERAL_ID} '\n    assert text\n")
            got = sup.run_scan(sup.SOURCE_AC_STORE, tree)
        self.assertNotIn(_LITERAL_ID, got["unresolved"])
        self.assertGreater(got["records"], 0)

    def test_moving_the_text_into_tag_position_flips_it_to_a_dangling_reference(self):
        # covers: TQ-100b-4-ii
        # angle: reachability
        """Same entry point, two real trees differing only in position."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a").mkdir()
            (Path(tmp) / "b").mkdir()
            literal = vs.run_verdict(vs.write_tree(Path(tmp) / "a", {"test_x.py": _STRING_FILE}))
            moved = vs.run_verdict(vs.write_tree(Path(tmp) / "b", {"test_x.py": _POSITION_FILE}))
        self.assertNotIn(_LITERAL_ID, vs.dangling_ids(literal))
        self.assertIn(_LITERAL_ID, vs.dangling_ids(moved))
        self.assertNotIn(_LITERAL_ID, vs.malformed_values(moved))

    def test_docstring_leading_marker_versus_embedded_fixture_text_disambiguation(self):
        # covers: TQ-100b-4-ii
        # angle: boundary
        """A docstring led by the marker IS a tag; the marker embedded in larger
        docstring text is NOT; an unparseable file is reported unscannable."""
        files = {
            "test_led.py": f'def test_led():\n    """{M}QQ-803\n    """\n    assert True\n',
            "test_embedded.py": f'def test_embedded():\n    """Fixture:\n    {M}QQ-804\n    """\n    assert True\n',
            "test_broken.py": "def test_broken(:\n    pass\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            verdict = vs.run_verdict(vs.write_tree(Path(tmp), files))
        self.assertEqual(["QQ-803"], vs.dangling_ids(verdict))
        self.assertEqual(["test_broken.py"], [Path(p).name for p in verdict["unscannable_files"]])


if __name__ == "__main__":
    unittest.main()
