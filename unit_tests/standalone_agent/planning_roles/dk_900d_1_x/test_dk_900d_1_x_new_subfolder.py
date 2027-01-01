"""DK-900d-1-x: the design grounding check takes a new folder directly below a folder that holds
existing tests of the declared files, and no other missing folder.

# covers: DK-900d-1-x

The rule is asked directly over a project tree in a temporary folder.
"""

from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "scripts" / "ac_store"))

import _rc_design_grounding  # noqa: E402
from _rc_records import load_one  # noqa: E402

HELD = "tests/integration/shop_flow"


def _refused(tmp_path: Path, target: str, declared: bool = True) -> bool:
    """True when the rule calls ``target`` a missing folder."""
    (tmp_path / "src/shop").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src/shop/availability.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / HELD).mkdir(parents=True, exist_ok=True)
    (tmp_path / HELD / "test_flow.py").write_text(
        "from src.shop.availability import A\n", encoding="utf-8")
    (tmp_path / "tests/unrelated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "tests/unrelated/test_other.py").write_text("x = 1\n", encoding="utf-8")
    record = {
        "id": "ZZT-1", "test_intent": [{"clause": "c"}], "test_design_authorship": {"step": "s"},
        "test_design_opened_files": ["src/shop/availability.py"],
        "test_spec": [{"name": "t", "target_dir": target, "proves_clause": "c",
                       "angle": "reachability"}],
    }
    if declared:
        record["declared_files"] = [{"path": "src/shop/availability.py", "state": "existing"}]
    path = tmp_path / "ZZT-1.yaml"
    path.write_text(yaml.safe_dump(record), encoding="utf-8")
    found = _rc_design_grounding.evaluate_record(
        SimpleNamespace(repo_root=tmp_path), load_one(path, tmp_path))
    return any(item.detail.get("kind") == "missing-dir" for item in found)


@pytest.mark.parametrize("target", [f"{HELD}/re_preparation/", f"{HELD}/re_preparation"])
def test_a_new_folder_directly_below_a_folder_with_tests_is_taken(tmp_path, target):
    # covers: DK-900d-1-x
    # angle: criterion
    assert not _refused(tmp_path, target)


@pytest.mark.parametrize("target", [
    "tests/unrelated/new/", "tests/made_up/", f"{HELD}/new/deeper/", "tests/integration/new/",
    "../outside/", f"{HELD}/../../../outside/",
])
def test_every_other_missing_folder_stays_refused(tmp_path, target):
    # covers: DK-900d-1-x
    # angle: discrimination
    assert _refused(tmp_path, target)


def test_without_declared_files_the_folder_stays_refused(tmp_path):
    # covers: DK-900d-1-x
    # angle: boundary
    assert _refused(tmp_path, f"{HELD}/re_preparation/", declared=False)
