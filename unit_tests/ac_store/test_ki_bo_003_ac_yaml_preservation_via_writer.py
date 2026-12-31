"""
MODULE: unit_tests/ac_store/test_ki_bo_003_ac_yaml_preservation_via_writer.py
GOAL: unit_tests/build_orchestration/test_ki_bo_003_ac_yaml_preservation.py (KI-BO-003)
    pointed at the AC-record writer, as ACS-1800a-2's notes define it: the subject call
    ``_update_ac_work_status(path, value)`` becomes ``ac_record.set_field(id,
    "work_status", value)``; every test, fixture and assertion of the original is kept
    (same classes, same test names, same 14 tests).

Allowed adaptations used here (ACS-1800a-2 notes):
  (3) the writer's answer is read where the original read the old function's
      exceptions: the two-column-0-keys case, which raised ValueError, is the answer
      ``refused_duplicate_key`` (the notes say the refusal keeps the starting copy's
      rule but is delivered as an answer, not an exception).
  The docstring-honesty test reads the docstring of ``ac_record.set_field`` (the
  subject that replaced ``_update_ac_work_status``) and runs the same one-line-diff
  check through it.
Placement: the writer finds a record by id in docs/acceptance-criteria under the
working directory, so each fixture (the original's own real bytes) is written into a
temporary store and the working directory is moved into it for the test.
"""

from __future__ import annotations

import difflib
import inspect
import os
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "ac_store"))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling _via_writer_done_proof helper

import ac_record  # noqa: E402
from _via_writer_done_proof import make_proof_tree  # noqa: E402

_AC_STORE_DIR = (
    _REPO_ROOT / "docs" / "acceptance-criteria" / "build-orchestration" / "BO-2400-fast-lane-build"
)
_AC_FIXTURE_SOURCE = _AC_STORE_DIR / "BO-2400a-3-i.yaml"
_AC_FIXTURE_SOURCE_WITH_COMMENT = _AC_STORE_DIR / "BO-2400a.yaml"
_PRIMARY_ID = "BO-2400a-3-i"
_COMMENT_ID = "BO-2400a"


class _StoreCase(unittest.TestCase):
    """Base: a temporary store, the working directory inside it, and a writer call."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.tmp_path = self.root / "docs" / "acceptance-criteria" / "build-orchestration"
        self.tmp_path.mkdir(parents=True)
        # ACS-1800e: writing done needs a passing tagged test in a git work tree holding the store
        make_proof_tree(self.root, [_PRIMARY_ID, _COMMENT_ID, "ACD-1400"])
        previous = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)

    def write(self, name: str, data: bytes) -> Path:
        """Write *data* into the temporary store as *name*; return its path."""
        path = self.tmp_path / name
        path.write_bytes(data)
        return path

    def update(self, ac_id: str, value: str) -> dict:
        """Change work_status through the writer and require that it landed."""
        answer = ac_record.set_field(ac_id, "work_status", value)
        self.assertEqual(answer["outcome"], "landed", answer)
        return answer


def _diff_lines(before: str, after: str) -> list[str]:
    """Return only the +/- changed lines of a unified diff between before/after."""
    before_lines = before.splitlines()
    after_lines = after.splitlines()
    return [
        line
        for line in difflib.unified_diff(before_lines, after_lines, lineterm="")
        if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    ]


def _extract_block(text: str, key: str) -> str:
    """Extract a `key: |` block scalar (header line + indented/blank body lines)."""
    lines = text.splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if line.startswith(f"{key}: |"))
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if line.strip() == "" or line.startswith(" ") or line.startswith("\t"):
            block.append(line)
        else:
            break
    return "".join(block)


def _extract_list_block(text: str, key: str) -> str:
    """Extract a `key:` block-style list (header line + indented/dash body lines)."""
    lines = text.splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if line.startswith(f"{key}:"))
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if line.strip() == "" or line.startswith(" ") or line.startswith("-"):
            block.append(line)
        else:
            break
    return "".join(block)


class TestUpdateAcWorkStatusPreservesFormatting(_StoreCase):
    """KI-BO-003: the writer must change ONLY the work_status line's value."""

    def setUp(self) -> None:
        super().setUp()
        self.fixture_path = self.write("BO-2400a-3-i.yaml", _AC_FIXTURE_SOURCE.read_bytes())

    def test_work_status_value_is_updated(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: criterion
        """After the call, work_status parses to the new value on disk."""
        self.update(_PRIMARY_ID, "todo")

        data = yaml.safe_load(self.fixture_path.read_text(encoding="utf-8"))
        self.assertEqual(
            data["work_status"],
            "todo",
            "work_status must be updated to the new value on disk.",
        )

    def test_diff_is_exactly_one_changed_line(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: criterion
        """Before/after content differs on EXACTLY the work_status line (a literal one-line diff)."""
        before = self.fixture_path.read_text(encoding="utf-8")

        self.update(_PRIMARY_ID, "todo")

        after = self.fixture_path.read_text(encoding="utf-8")
        diff = _diff_lines(before, after)

        self.assertEqual(
            len(diff),
            2,
            "Changing only work_status must produce exactly one removed line "
            "and one added line (a unified diff of a single changed line) -- "
            "not a full-document reformat (KI-BO-003). "
            f"Got a {len(diff)}-line diff:\n" + "\n".join(diff),
        )
        self.assertTrue(
            all("work_status" in line for line in diff),
            "The only changed line(s) must be the work_status line -- every "
            "other byte of the file must be unchanged (KI-BO-003). "
            "Diff:\n" + "\n".join(diff),
        )

    def test_authored_key_order_preserved(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: criterion
        """Top-level key order in the file must match the authored order."""
        before_text = self.fixture_path.read_text(encoding="utf-8")
        before_keys = list(yaml.safe_load(before_text).keys())

        self.update(_PRIMARY_ID, "in_progress")

        after_text = self.fixture_path.read_text(encoding="utf-8")
        after_keys = list(yaml.safe_load(after_text).keys())

        self.assertEqual(
            after_keys,
            before_keys,
            "Top-level key order must be unchanged after a work_status-only "
            "update (KI-BO-003 -- yaml.safe_dump alphabetises keys). "
            f"Before: {before_keys}\nAfter: {after_keys}",
        )

    def test_block_scalars_survive_byte_identically(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: criterion
        """The `criteria: |` and `notes: |` block scalars must be byte-identical after the update."""
        before_text = self.fixture_path.read_text(encoding="utf-8")

        before_criteria = _extract_block(before_text, "criteria")
        before_notes = _extract_block(before_text, "notes")
        self.assertTrue(before_criteria, "Fixture must have a criteria: | block to test against.")
        self.assertTrue(before_notes, "Fixture must have a notes: | block to test against.")

        self.update(_PRIMARY_ID, "in_progress")

        after_text = self.fixture_path.read_text(encoding="utf-8")
        after_criteria = _extract_block(after_text, "criteria")
        after_notes = _extract_block(after_text, "notes")

        self.assertEqual(
            after_criteria,
            before_criteria,
            "The criteria: | block scalar must survive byte-identically "
            "(KI-BO-003 -- yaml.safe_dump reflows block scalars into "
            "folded/quoted strings).\n"
            f"Before:\n{before_criteria}\nAfter:\n{after_criteria}",
        )
        self.assertEqual(
            after_notes,
            before_notes,
            "The notes: | block scalar must survive byte-identically "
            f"(KI-BO-003).\nBefore:\n{before_notes}\nAfter:\n{after_notes}",
        )

    def test_amended_by_list_survives_byte_identically(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: criterion
        """The amended_by list must be byte-identical after the update."""
        before_text = self.fixture_path.read_text(encoding="utf-8")
        before_data = yaml.safe_load(before_text)
        self.assertTrue(
            before_data.get("amended_by"),
            "Fixture must have a non-empty amended_by list to test against.",
        )
        before_block = _extract_list_block(before_text, "amended_by")

        self.update(_PRIMARY_ID, "in_progress")

        after_text = self.fixture_path.read_text(encoding="utf-8")
        after_block = _extract_list_block(after_text, "amended_by")

        self.assertEqual(
            after_block,
            before_block,
            "The amended_by list block must survive byte-identically "
            f"(KI-BO-003).\nBefore:\n{before_block}\nAfter:\n{after_block}",
        )

    def test_round_trip_twice_still_one_line_diff(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: criterion
        """Two sequential updates (todo -> in_progress -> done) still leave a one-line diff."""
        original = self.fixture_path.read_text(encoding="utf-8")
        todo_baseline = original.replace("work_status: done", "work_status: todo", 1)
        self.assertNotEqual(
            todo_baseline,
            original,
            "Test setup sanity check: expected to find 'work_status: done' "
            "in the fixture to rewrite to the todo baseline.",
        )
        self.fixture_path.write_text(todo_baseline, encoding="utf-8")

        self.update(_PRIMARY_ID, "in_progress")
        self.update(_PRIMARY_ID, "done")

        final = self.fixture_path.read_text(encoding="utf-8")
        diff = _diff_lines(todo_baseline, final)

        self.assertEqual(
            len(diff),
            2,
            "Two sequential work_status updates (claim then mark-done) must "
            "still produce exactly a one-line diff relative to the original "
            "todo state (KI-BO-003). "
            f"Got a {len(diff)}-line diff:\n" + "\n".join(diff),
        )
        final_data = yaml.safe_load(final)
        self.assertEqual(
            final_data["work_status"],
            "done",
            "After claim then mark-done, work_status must be done on disk.",
        )


class TestUpdateAcWorkStatusPreservesComments(_StoreCase):
    """KI-BO-003: comments in the YAML must survive the update."""

    def setUp(self) -> None:
        super().setUp()
        self.fixture_path = self.write("BO-2400a.yaml", _AC_FIXTURE_SOURCE_WITH_COMMENT.read_bytes())

    def test_inline_comment_survives(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: criterion
        """The inline trailing comment on child_limit_override survives verbatim."""
        before_text = self.fixture_path.read_text(encoding="utf-8")
        comment_lines_before = [
            line for line in before_text.splitlines() if "child_limit_override" in line
        ]
        self.assertEqual(
            len(comment_lines_before),
            1,
            "Fixture must have exactly one child_limit_override line with an "
            "inline comment to test against.",
        )
        self.assertIn(
            "#",
            comment_lines_before[0],
            "Fixture's child_limit_override line must carry an inline comment.",
        )

        self.update(_COMMENT_ID, "in_progress")

        after_text = self.fixture_path.read_text(encoding="utf-8")
        comment_lines_after = [
            line for line in after_text.splitlines() if "child_limit_override" in line
        ]

        self.assertEqual(
            comment_lines_after,
            comment_lines_before,
            "The child_limit_override line, including its inline comment, "
            "must be byte-identical after a work_status-only update "
            "(KI-BO-003 -- yaml.safe_dump drops comments). "
            f"Before: {comment_lines_before!r}\nAfter: {comment_lines_after!r}",
        )


class TestUpdateAcWorkStatusHandlesEdgeCaseFormatting(_StoreCase):
    """KI-BO-003 (robustness clause): unusual spacing / a quoted value still update correctly."""

    def setUp(self) -> None:
        super().setUp()
        self._real_bytes = _AC_FIXTURE_SOURCE.read_bytes().decode("utf-8")

    def _write_variant(self, name: str, replacement_line: str) -> Path:
        content = self._real_bytes.replace("work_status: done", replacement_line, 1)
        self.assertNotEqual(
            content,
            self._real_bytes,
            "Test setup sanity check: expected to find 'work_status: done' "
            "in the real fixture to rewrite for this edge case.",
        )
        path = self.tmp_path / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_unusual_spacing_around_colon_still_updates_correctly(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: boundary
        """A work_status line with extra spaces after the colon is still found and updated."""
        path = self._write_variant("unusual_spacing.yaml", "work_status:    done")
        before = path.read_text(encoding="utf-8")

        self.update(_PRIMARY_ID, "todo")

        after = path.read_text(encoding="utf-8")
        data = yaml.safe_load(after)
        self.assertEqual(
            data["work_status"],
            "todo",
            "work_status must be updated correctly even with unusual-but-valid "
            "spacing around the colon (KI-BO-003 robustness clause).",
        )
        diff = _diff_lines(before, after)
        self.assertEqual(
            len(diff),
            2,
            "Only the work_status line may change, even when its original "
            "spacing was unusual (KI-BO-003). "
            f"Got a {len(diff)}-line diff:\n" + "\n".join(diff),
        )

    def test_quoted_work_status_value_still_updates_correctly(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: boundary
        """A work_status line whose value is quoted is still found and updated."""
        path = self._write_variant("quoted_value.yaml", 'work_status: "done"')
        before = path.read_text(encoding="utf-8")

        self.update(_PRIMARY_ID, "todo")

        after = path.read_text(encoding="utf-8")
        data = yaml.safe_load(after)
        self.assertEqual(
            data["work_status"],
            "todo",
            "work_status must be updated correctly even when the original "
            "value was quoted (KI-BO-003 robustness clause).",
        )
        diff = _diff_lines(before, after)
        self.assertEqual(
            len(diff),
            2,
            "Only the work_status line may change, even when its original "
            "value was quoted (KI-BO-003). "
            f"Got a {len(diff)}-line diff:\n" + "\n".join(diff),
        )


class TestWorkStatusKeyAbsent(_StoreCase):
    """A record with no work_status key must gain one; two keys remain a refusal."""

    def _fixture_without_work_status(self) -> Path:
        """A REAL store AC that genuinely has no work_status key."""
        source = _REPO_ROOT / "docs" / "acceptance-criteria" / "ac-driven-dev" / "ACD-1400.yaml"
        self.assertTrue(
            source.exists(),
            f"Fixture must be a real store AC; {source} is missing.",
        )
        text = source.read_text(encoding="utf-8")
        self.assertNotIn(
            "\nwork_status:",
            "\n" + text,
            "Fixture must genuinely lack a column-0 work_status key — if this "
            "AC gained one, pick another from the 143 that have none.",
        )
        return self.write(source.name, source.read_bytes())

    def test_absent_work_status_is_added_not_raised(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: boundary
        """The key is created, and the call does not raise."""
        fixture = self._fixture_without_work_status()

        self.update("ACD-1400", "in_progress")

        data = yaml.safe_load(fixture.read_text(encoding="utf-8"))
        self.assertEqual(
            data.get("work_status"),
            "in_progress",
            "An AC lacking work_status must gain it. Raising instead would "
            "crash the fast lane on the 143 real store records that have no "
            "such key (e.g. ACD-1400).",
        )

    def test_adding_the_key_changes_exactly_one_line(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: boundary
        """Creating the key is still a minimal, formatting-preserving edit."""
        fixture = self._fixture_without_work_status()
        before = fixture.read_text(encoding="utf-8")

        self.update("ACD-1400", "done")

        after = fixture.read_text(encoding="utf-8")
        diff = _diff_lines(before, after)
        self.assertEqual(
            len(diff),
            1,
            "Adding an absent work_status must be a single added line, with "
            f"nothing else reformatted. Got a {len(diff)}-line diff:\n"
            + "\n".join(diff),
        )

    def test_every_other_byte_survives_when_the_key_is_added(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: boundary
        """The rest of the real record is untouched by the insertion."""
        fixture = self._fixture_without_work_status()
        before = fixture.read_text(encoding="utf-8")

        self.update("ACD-1400", "todo")

        after = fixture.read_text(encoding="utf-8")
        for line in before.splitlines():
            self.assertIn(
                line,
                after.splitlines(),
                "Every pre-existing line must survive the insertion "
                f"byte-identically. Lost: {line!r}",
            )

    def test_ambiguous_multiple_matches_still_raise(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: failure
        """Two column-0 work_status lines remain a hard error (here: the answer refused_duplicate_key)."""
        fixture = self.write(
            "two_keys.yaml",
            b"id: X-1\nwork_status: todo\ntitle: t\nwork_status: done\n",
        )
        before = fixture.read_bytes()

        answer = ac_record.set_field("X-1", "work_status", "in_progress")

        self.assertEqual(answer["outcome"], "refused_duplicate_key", answer)
        self.assertEqual(fixture.read_bytes(), before)


class TestDocstringHonesty(_StoreCase):
    """The preservation claim in the subject's docstring must match what is guaranteed."""

    def test_docstring_claims_the_tested_preservation_guarantee(self) -> None:
        # refs: KI-BO-003
        # covers: BO-2400e-4
        # angle: criterion
        """The writer's docstring names byte/format/comment/order preservation AND the claim is true."""
        doc = inspect.getdoc(ac_record.set_field) or ""
        self.assertTrue(
            doc,
            "ac_record.set_field must have a docstring describing its "
            "preservation guarantee.",
        )

        preservation_keywords = ("byte", "format", "comment", "order")
        self.assertTrue(
            any(keyword in doc.lower() for keyword in preservation_keywords),
            "The docstring's preservation claim must name what is actually "
            "guaranteed -- formatting / byte-identity / comments / key order "
            "-- not just 'every other field is preserved unchanged' (true of "
            "VALUES, false of FORMATTING; KI-BO-003). "
            f"Got docstring:\n{doc}",
        )

        fixture = self.write("docstring_check.yaml", _AC_FIXTURE_SOURCE.read_bytes())
        before = fixture.read_text(encoding="utf-8")

        self.update(_PRIMARY_ID, "todo")

        after = fixture.read_text(encoding="utf-8")
        diff = _diff_lines(before, after)
        self.assertEqual(
            len(diff),
            2,
            "The docstring's preservation claim must be backed by actual "
            "byte-level preservation (a one-line diff), not merely reworded "
            f"language (KI-BO-003). Got a {len(diff)}-line diff:\n"
            + "\n".join(diff),
        )


if __name__ == "__main__":
    unittest.main()
