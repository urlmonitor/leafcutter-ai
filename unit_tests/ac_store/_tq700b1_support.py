"""Shared support for the TQ-700b-1 tests of the before-and-after comparison.

The comparison module ``scripts/ac_store/_rt_compare.py`` does not exist yet. These tests pin its
contract (the coder must build exactly this):

* ``compare_runs(base: dict, current: dict) -> dict`` takes two run answers of the step's own shape
  (TQ-700g-1) and returns the comparison answer
  ``{comparable, outcome, reason, differing, base, current, tests}``; ``base`` and ``current`` are
  the two input answers embedded unchanged; ``tests`` is empty when ``comparable`` is false; each
  sorted entry is ``{nodeid, file, category, base_outcome, current_outcome}``.
* the deployed step ``run_tests.py`` accepts ``--compare-base REF`` beside the usual request
  options: it makes its own base run in a checkout of REF and prints one comparison answer.

Run answers come from the REAL step (the deployed copy in the shared reference layout); the
variants the table rows need are derived from one real answer, never typed from scratch.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "ac_store"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _tq700g1_support as G  # noqa: E402

CATEGORIES = ("newly_failing", "already_failing", "fixed", "absent_at_base",
              "unchanged_passing", "not_compared")
ENTRY_FIELDS = ("nodeid", "file", "category", "base_outcome", "current_outcome")
COMPARISON_FIELDS = ("comparable", "outcome", "reason", "differing", "base", "current", "tests")

CMP_PASS_BASE = "def test_t1():\n    assert True\n\n\ndef test_t2():\n    assert False\n\n\n" \
                "def test_t3():\n    assert False\n\n\ndef test_t5():\n    assert True\n"
CMP_CURRENT = "def test_t1():\n    assert False\n\n\ndef test_t2():\n    assert False\n\n\n" \
              "def test_t3():\n    assert True\n\n\ndef test_t4():\n    assert False\n\n\n" \
              "def test_t5():\n    assert True\n"


def load_compare():
    """Import the comparison module fresh from the source tree (red until it exists)."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import _rt_compare

    return _rt_compare


def real_answer(layout: Path, root: Path, *args: str) -> dict:
    """One run answer printed by the real deployed step for *root* (full suite unless args)."""
    proc = G.run_step(layout, ["--test-root", str(root), *args])
    return G.one_object(proc)


_TEMPLATES: dict[str, dict] = {}


def real_template(layout: Path, tmp_path: Path) -> dict:
    """A real passing run answer to derive variants from (made once per layout, then copied)."""
    key = str(layout)
    if key not in _TEMPLATES:
        root = G.make_project(tmp_path / "template", {"test_x.py": G.PASSING})
        _TEMPLATES[key] = real_answer(layout, root, "--paths", "tests/test_x.py")
    return copy.deepcopy(_TEMPLATES[key])


def entry(nodeid: str, outcome: str, reason: str | None = None) -> dict:
    """A per-test entry in the step's own shape (same fields as a real entry)."""
    return {"nodeid": nodeid, "file": nodeid.split("::")[0], "function": None, "case_id": None,
            "outcome": outcome, "kind": outcome, "reason": reason, "covers": [], "message": None}


def derive(template: dict, entries: list[dict]) -> dict:
    """A run answer whose per-test entries are *entries*; the run outcome follows from them.

    Everything else (interpreter, strict, scope, layout) is the real template's, so the two derived
    answers of one comparison are made 'the same way'.
    """
    answer = copy.deepcopy(template)
    answer["tests"] = copy.deepcopy(entries)
    errors = [e for e in entries if e["outcome"] in ("error", "not-run")]
    failing = [e for e in entries if e["outcome"] in ("failed", "known_failing")]
    if errors:
        answer["outcome"], answer["reason"] = "error", errors[0]["reason"]
    elif failing:
        answer["outcome"], answer["reason"] = "failed", "test_failed"
    else:
        answer["outcome"], answer["reason"] = "passed", None
    answer["collected"] = len([e for e in entries if e["outcome"] != "not-run"])
    return answer


def run_level_answer(template: dict, reason: str) -> dict:
    """A run that ended error with a run-level *reason*: no test reached a result."""
    answer = copy.deepcopy(template)
    answer.update(tests=[], collected=0, outcome="error", reason=reason, exit_code=None)
    return answer


def by_node(comparison: dict) -> dict:
    """Sorted entries keyed by nodeid (fails when a nodeid appears twice)."""
    out: dict = {}
    for item in comparison["tests"]:
        assert item["nodeid"] not in out, f"sorted twice: {item['nodeid']}"
        out[item["nodeid"]] = item
    return out


def run_git(root: Path, *args: str) -> str:
    """Run ``git -C root args`` and return stdout; a failure fails the test setup loudly."""
    proc = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"git {args} failed: {proc.stderr}"
    return proc.stdout.strip()


def git_project(root: Path, base_files: dict[str, str], current_files: dict[str, str]) -> str:
    """A git project committed twice (base, then current); returns the base commit sha."""
    G.make_project(root, base_files)
    run_git(root, "init", "-q")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "base")
    sha = run_git(root, "rev-parse", "HEAD")
    for name, body in current_files.items():
        (root / "tests" / name).write_text(body, encoding="utf-8")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "current")
    return sha


def compare_via_step(layout: Path, root: Path, base_sha: str, *rels: str) -> tuple[dict, int]:
    """Run the deployed step for a before-and-after request; return (answer, exit status)."""
    proc = G.run_step(layout, ["--test-root", str(root), "--paths", *rels,
                               "--compare-base", base_sha])
    return G.one_object(proc), proc.returncode


def sorted_tests(answer: dict) -> dict:
    """Per-nodeid sorted entries of a comparison answer, asserting it is a real comparison."""
    assert answer.get("comparable") is True, (answer.get("outcome"), answer.get("reason"),
                                              answer.get("cause"))
    return by_node(answer)


def dumps(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, default=str)
