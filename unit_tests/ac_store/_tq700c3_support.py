"""Shared support for the TQ-700c-3 / TQ-700c-3-i tests of the shared test-run step.

Every test drives the DEPLOYED ``run_tests.py`` (shared reference layout) as a subprocess over a
fixture project plus a fixture AC store written with ``yaml.safe_dump``. The answer is expected to
carry, per test, ``covers``: a list of ``{"ac_id": str, "work_status": str}`` items, one per AC id on
the test's covers tag, ``[]`` when untagged. An id the store does not hold gets ``not_in_store``.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

TODO_ID = "FX-100a-1"
DONE_ID = "FX-100a-2"
ORPHAN_ID = "FX-999z-9"
NOT_IN_STORE = "not_in_store"

_TAG = "# cov" + "ers: "


def _source(tagged: dict[str, list[str]], failing: set[str]) -> str:
    """Python source of a test module: one function per name; tags one per line; fail or pass."""
    parts = []
    for name, ids in tagged.items():
        body = "".join(f"    {_TAG}{ac_id}\n" for ac_id in ids)
        body += "    assert 1 == 2\n" if name in failing else "    assert 1 == 1\n"
        parts.append(f"def {name}():\n{body}")
    return "\n\n".join(parts)


def both_and_plain_source() -> str:
    """test_both (tags FX-100a-1 and FX-100a-2, fails on an assertion) and test_plain (no tag, passes)."""
    return _source({"test_both": [TODO_ID, DONE_ID], "test_plain": []}, {"test_both"})


def orphan_source() -> str:
    """test_orphan tags FX-999z-9 (not in the store) and FX-100a-1; it passes."""
    return _source({"test_orphan": [ORPHAN_ID, TODO_ID]}, set())


def write_store(root: Path, statuses: dict[str, str]) -> Path:
    """Write one AC record per id with the real serializer. Returns the store directory."""
    store = root / "acs"
    store.mkdir(parents=True, exist_ok=True)
    for old in store.glob("*.yaml"):
        old.unlink()
    for ac_id, work_status in statuses.items():
        record = {"id": ac_id, "status": "active", "work_status": work_status, "covered_by": []}
        (store / f"{ac_id}.yaml").write_text(yaml.safe_dump(record), encoding="utf-8")
    return store


def run(layout: Path, root: Path, store: Path, rel: str) -> tuple[subprocess.CompletedProcess, dict]:
    """Run the deployed step on one test file against the store; return (process, answer)."""
    proc = S.run_step(layout, S.path_request(root, rel, "--ac-root", str(store)))
    return proc, S.one_object(proc)


def by_function(answer: dict) -> dict[str, dict]:
    return {t["function"]: t for t in answer["tests"]}


def covers_map(test: dict) -> dict[str, str]:
    """ac_id -> work_status of a test's covers list; fails on an item without exactly those keys."""
    covers = test["covers"]
    assert isinstance(covers, list), covers
    for item in covers:
        assert isinstance(item, dict) and set(item) == {"ac_id", "work_status"}, covers
    mapped = {item["ac_id"]: item["work_status"] for item in covers}
    assert len(mapped) == len(covers), f"duplicate ac_id in covers: {covers}"
    return mapped
