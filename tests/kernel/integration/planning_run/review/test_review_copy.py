"""DK-900d-1, second review: nothing a check does reaches the workspace's own files (W2, W3)."""

from __future__ import annotations

import os
import stat

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.review import _seeds
from tests.kernel.integration.planning_run.review._seeds import seeded

__all__ = ["seeded"]

pytestmark = pytest.mark.shared_layout_reader

_IN_PLACE = '''from pathlib import Path
root = Path(__file__).resolve().parents[3]
with open(root / "src-note.txt", "a", encoding="utf-8") as handle:
    handle.write("GENERATED\\n")
'''


def test_a_script_that_writes_in_place_changes_only_the_copy(seeded, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    def seed(root):
        _seeds._write(root / "docs/product-truth/scripts/generate_product_truth.py", _IN_PLACE)
        _seeds._write(root / "src-note.txt", "original\n")

    project = seeded(seed)
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project)

    assert outcome.status == "waiting_human", project.record().failure
    assert (project.workspace / "src-note.txt").read_text(encoding="utf-8") == "original\n"


def test_a_read_only_file_outside_the_stores_does_not_stop_the_check(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    source = project.workspace / _answers.SOURCE_FILE
    os.chmod(source, stat.S_IREAD)
    try:
        outcome = sup.start(project)

        assert outcome.status == "waiting_human", project.record().failure
        assert not os.access(source, os.W_OK), "the file is left as it was"
        assert not (project.log_root / "runs" / sup.RUN_ID / "t").exists()
    finally:
        os.chmod(source, stat.S_IWRITE | stat.S_IREAD)
