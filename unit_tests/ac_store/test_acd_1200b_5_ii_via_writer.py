"""
MODULE: unit_tests/ac_store/test_acd_1200b_5_ii_via_writer.py
GOAL: test_acd_1200b_5_ii.py (KI-ACS-017: a multi-line amended_by scalar with blank
    lines must survive a promotion, and an unparseable result must never be reported as
    success) pointed at the AC-record writer, as ACS-1800a-2's notes define it: the
    subject call ``_promote_leaf(path)`` (readiness reviewed -> approved plus one
    appended amended_by entry) becomes ``ac_record.set_field(id, "readiness",
    "approved")`` plus ``ac_record.add_item(id, "amended_by", <entry>)``. Same class,
    same test names, same 5 tests, no assertion deleted, loosened or skipped.

ACS-1800d: readiness -> approved is a protected change (person-approval grant), so every
promotion here carries a signed grant; the tests still prove what they always proved.

Allowed adaptations used here (ACS-1800a-2 notes):
  (1) a fault seam where the test injects a fault: the original replaced
      ``approve_acs._build_amended_by_block`` with a builder returning invalid YAML;
      here ``ac_record._text_replace_field`` (the writer's text builder for a field
      change) returns invalid YAML, so the writer's own candidate check is what is
      driven.
  (3) the writer's answer is read where the original read the return status and the
      printed "promoted <id>" line: ``outcome == "landed"`` is the success, any
      ``refused_*`` outcome is the failure, and the answer's own ``outcome``,
      ``reason`` and ``id`` are the report (the refusal answer must name the record).
The fixture is the original's own: the real GE-123a-4 record read verbatim from disk
with readiness flipped to reviewed, placed in a temporary store the writer finds by id.
"""

from __future__ import annotations

import io
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "ac_store"))

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ac_record  # noqa: E402
from _ac_record_1800d_support import authority_module, make_grant  # noqa: E402
from _ac_record_support import load  # noqa: E402

_AC_ID = "GE-123a-4"
_REAL_MULTILINE_FIXTURE_SOURCE = (
    _REPO_ROOT
    / "docs"
    / "acceptance-criteria"
    / "guardrail-engine"
    / "GE-123-suppression-narrows-never-disables"
    / "GE-123a-4.yaml"
)
_APPROVAL_ENTRY = {"action": "approved", "agent": "approve_acs", "date": "2026-12-22"}


def _load_real_multiline_leaf_text() -> str:
    """Return the real GE-123a-4.yaml bytes with readiness flipped to reviewed."""
    raw = _REAL_MULTILINE_FIXTURE_SOURCE.read_text(encoding="utf-8")
    assert "readiness: approved" in raw, (
        "expected the real GE-123a-4.yaml record to carry readiness: approved; "
        "the source record's shape may have changed — re-derive this fixture "
        "from the current on-disk record rather than adjusting this assertion"
    )
    return raw.replace("readiness: approved", "readiness: reviewed", 1)


def _write_real_multiline_leaf(root: Path, ac_id: str = _AC_ID) -> Path:
    """Materialize the real multi-line-history fixture in a store under *root*."""
    subdir = root / "docs" / "acceptance-criteria" / "guardrail-engine" / "GE-123-suppression-narrows-never-disables"
    subdir.mkdir(parents=True, exist_ok=True)
    path = subdir / f"{ac_id}.yaml"
    path.write_text(_load_real_multiline_leaf_text(), encoding="utf-8")
    return path


def _unparseable_replace_field(text, mapping, field, value):  # noqa: ANN001, ARG001
    """Stand-in for the writer's text builder that returns invalid YAML (the fault)."""
    return "readiness: [this: is not, valid\n"


def _person_approval(root: Path, leaf_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    """A signed person-approval grant for the leaf (ACS-1800d-3: readiness -> approved needs one).

    The writer's key seam is pointed at a temporary key file; the grant is signed with the
    writer's own sign_grant, bound to this record's id and current content.
    """
    key = os.urandom(32)
    key_file = root / "test-answer.key"
    key_file.write_bytes(key)
    monkeypatch.setattr(authority_module(), "answer_key_path", lambda: key_file)
    record = load(leaf_path.read_bytes())
    return make_grant(key, record, kind="person_approval", record_id=_AC_ID, field="readiness",
                      role="person", channel="terminal", value="approved")


def _promote(ac_id: str = _AC_ID, evidence: dict | None = None) -> dict:
    """The adapted subject: promote readiness (with the person's approval grant) and append the approval entry."""
    answer = ac_record.set_field(ac_id, "readiness", "approved", evidence=evidence)
    if answer["outcome"] != "landed":
        return answer
    return ac_record.add_item(ac_id, "amended_by", dict(_APPROVAL_ENTRY))


class TestApproveAcsMultilineAmendedBy:
    """Regression coverage for KI-ACS-017 (ACD-1200b-5-ii), through the writer."""

    def test_multiline_amended_by_record_survives_promotion_and_reparses(self, tmp_path, monkeypatch) -> None:
        # covers: ACD-1200b-5-ii
        # angle: real_artifact
        """A reviewed leaf whose amended_by holds a multi-line, blank-line-containing entry still parses after promotion."""
        leaf_path = _write_real_multiline_leaf(tmp_path)
        monkeypatch.chdir(tmp_path)

        result = _promote(evidence=_person_approval(tmp_path, leaf_path, monkeypatch))

        written = leaf_path.read_text(encoding="utf-8")
        try:
            data_after = yaml.safe_load(written)
        except yaml.YAMLError as exc:
            pytest.fail(
                "promotion produced unparseable YAML (KI-ACS-017 "
                f"regression): {exc}\n--- first 2000 chars written ---\n"
                f"{written[:2000]}"
            )

        assert result["outcome"] == "landed", f"the promotion must land on success, got {result}"
        assert isinstance(data_after, dict)
        assert data_after["readiness"] == "approved"

    def test_promotion_appends_one_entry_and_preserves_prior_multiline_text(self, tmp_path, monkeypatch) -> None:
        # covers: ACD-1200b-5-ii
        # angle: criterion
        """amended_by holds every prior entry (full text, blank lines included) plus exactly one new approval entry."""
        leaf_path = _write_real_multiline_leaf(tmp_path)
        monkeypatch.chdir(tmp_path)

        data_before = yaml.safe_load(leaf_path.read_text(encoding="utf-8"))
        prior_entries = data_before["amended_by"]
        assert len(prior_entries) == 1, (
            "sanity check on the real fixture's shape: GE-123a-4 is expected "
            f"to carry exactly one prior amended_by entry, found {len(prior_entries)}"
        )
        # YAML single-quoted-scalar line folding turns each blank line in the
        # source into exactly one "\n" in the parsed string; the real record has
        # three blank lines inside this scalar.
        assert prior_entries[0]["entry"].count("\n") == 3, (
            "sanity check: the prior entry's text must contain exactly three "
            "folded (blank-line-derived) newlines — this is the shape that "
            "triggers KI-ACS-017; if this assertion fails the fixture no "
            "longer reproduces the bug and must be re-derived from the real "
            f"record. Got: {prior_entries[0]['entry']!r}"
        )

        _promote(evidence=_person_approval(tmp_path, leaf_path, monkeypatch))

        data_after = yaml.safe_load(leaf_path.read_text(encoding="utf-8"))
        amended_after = data_after.get("amended_by")

        assert isinstance(amended_after, list), (
            f"amended_by must still be a list after promotion, got {amended_after!r}"
        )
        assert len(amended_after) == len(prior_entries) + 1, (
            f"expected exactly one new amended_by entry appended to the "
            f"{len(prior_entries)} prior entries; got {len(amended_after)} total"
        )
        assert amended_after[0] == prior_entries[0], (
            "the pre-existing multi-line amended_by entry must be preserved "
            "exactly (full text, including its blank lines); got "
            f"{amended_after[0]!r} instead of {prior_entries[0]!r}"
        )
        for field, value_before in data_before.items():
            if field in ("readiness", "amended_by"):
                continue
            assert data_after.get(field) == value_before, (
                f"field {field!r} must not be altered by promotion "
                f"(was {value_before!r}, now {data_after.get(field)!r})"
            )
        assert data_after["readiness"] == "approved"

    def test_unparseable_output_restores_original_bytes_and_exits_nonzero(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # covers: ACD-1200b-5-ii
        # angle: failure
        """When the text the writer is about to store does not parse, the file is byte-identical and the answer is a refusal."""
        leaf_path = _write_real_multiline_leaf(tmp_path)
        original_bytes = leaf_path.read_bytes()
        monkeypatch.chdir(tmp_path)
        grant = _person_approval(tmp_path, leaf_path, monkeypatch)
        monkeypatch.setattr(ac_record, "_text_replace_field", _unparseable_replace_field)

        result = _promote(evidence=grant)

        assert leaf_path.read_bytes() == original_bytes, (
            "the record left on disk must be byte-identical to the record "
            "as it stood before the run when the mechanism's own output "
            "does not parse as YAML"
        )
        assert result["outcome"] != "landed", (
            f"the promotion must fail when its own output does not parse; got {result}"
        )
        assert result["outcome"].startswith("refused"), result

    def test_no_promoted_line_reported_for_a_record_left_unwritten(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # covers: ACD-1200b-5-ii
        # angle: failure
        """The report for an unparseable-output record names a failure and contains no line describing it as promoted."""
        leaf_path = _write_real_multiline_leaf(tmp_path)
        monkeypatch.chdir(tmp_path)
        grant = _person_approval(tmp_path, leaf_path, monkeypatch)
        monkeypatch.setattr(ac_record, "_text_replace_field", _unparseable_replace_field)

        captured_stdout = io.StringIO()
        captured_stderr = io.StringIO()
        with redirect_stdout(captured_stdout), redirect_stderr(captured_stderr):
            result = _promote(evidence=grant)

        report = captured_stdout.getvalue() + captured_stderr.getvalue() + json.dumps(result)
        assert "promoted" not in report, (
            "no line describing this record as promoted may appear anywhere "
            f"in the run's report; got: {report!r}"
        )
        assert result["outcome"].startswith("refused"), (
            f"the run must report a failure so the report can be read as proof of the write; got {result}"
        )
        assert result.get("reason"), f"the refusal must say why; got {result}"
        assert result.get("id") == _AC_ID, (
            "the run must name the failing record so the report can be "
            f"read as proof of the write; got {result}"
        )

    def test_cli_run_over_a_multiline_history_tree_exits_zero_and_all_records_parse(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        # covers: ACD-1200b-5-ii
        # angle: reachability
        """Run the writer's real entry point ``main(argv)`` over a tree whose reviewed leaf carries the real multi-line history; status 0 AND the record re-parses."""
        leaf_path = _write_real_multiline_leaf(tmp_path)
        monkeypatch.chdir(tmp_path)

        grant = _person_approval(tmp_path, leaf_path, monkeypatch)
        status = ac_record.main(
            ["set-field", "--id", _AC_ID, "--field", "readiness", "--value-json", json.dumps("approved"),
             "--evidence-json", json.dumps(grant)]
        )
        out = capsys.readouterr().out

        assert status == 0, f"entry point must exit 0 over a multi-line-history tree; stdout: {out!r}"
        written = leaf_path.read_text(encoding="utf-8")
        try:
            data = yaml.safe_load(written)
        except yaml.YAMLError as exc:
            pytest.fail(
                "entry point reported success (status 0) but the written record does "
                f"not parse as YAML — this is KI-ACS-017: {exc}\n"
                f"stdout: {out!r}\n"
                f"--- first 2000 chars written ---\n{written[:2000]}"
            )
        assert data["readiness"] == "approved"
