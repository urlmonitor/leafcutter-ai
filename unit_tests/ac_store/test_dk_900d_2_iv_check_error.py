"""DK-900d-2-iv: the rule check marks a finding about its own trouble, not about the record."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "ac_store"))

import _rc_records  # noqa: E402
import _rc_report  # noqa: E402
import requirement_rule_check as check  # noqa: E402

ERROR = {"kind": "check-error"}


def test_a_record_file_that_cannot_be_opened_is_a_check_error(tmp_path):
    # covers: DK-900d-2-iv
    # angle: discrimination
    """A folder stands for a file the system does not hand out; broken YAML is the record's own."""
    folder = tmp_path / "AAA-100.yaml"
    folder.mkdir()
    broken = tmp_path / "AAA-200.yaml"
    broken.write_text("id: [", encoding="utf-8")

    assert _rc_records.load_one(folder, tmp_path).detail == ERROR
    assert _rc_records.load_one(broken, tmp_path).detail is None


def test_a_repair_the_system_refuses_is_a_check_error(tmp_path, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: discrimination
    ctx = _rc_records.Context(repo_root=tmp_path, folder=tmp_path, store_root=tmp_path, stage="ba")
    finding = _rc_report.Finding("a.yaml", "AAA-100", "back-links", "fixed", "m",
                                 repair=("covered_by", ("append", "AAA-100a")))

    def raising(error):
        def edit(*_args):
            raise error
        return edit

    monkeypatch.setattr(check, "apply_edit", raising(PermissionError("locked")))
    assert [f.detail for f in check._apply_repairs(ctx, [finding])[1]] == [ERROR]
    monkeypatch.setattr(check, "apply_edit", raising(check.EditError("the layout is odd")))
    assert [f.detail for f in check._apply_repairs(ctx, [finding])[1]] == [None]
