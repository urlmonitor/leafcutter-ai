"""
MODULE: unit_tests/ac_store/_tq_100b_4_verdict_support.py
GOAL: Shared helpers for the TQ-100b-4-i / TQ-100b-4-ii tests: run the real
    done-proof entry point (verify_done_eligible, the call the done-proof gate
    runs) in a fresh subprocess over a real on-disk tree and return its verdict.

=== Contract the coder must satisfy (verdict shape) ===

  Every verdict verify_done_eligible returns carries, besides ``dangling_tags``
  (``[{"id", "location"}]``, well-shaped ids that resolve to no active AC):

    ``malformed_tags``    -- ``[{"value", "file", "function", "location"}]``: one
                             record per genuine tag (tag position) whose captured
                             value is NOT shaped like an AC id. ``value`` is the
                             captured text verbatim, ``location`` is "file:line".
                             A class distinct from ``dangling_tags``.
    ``unscannable_files`` -- ``[str]``: test files that could not be parsed.

  A "genuine tag" is a real comment line directly above a test def or the first
  line of its body, or a docstring whose own leading content is the covers marker.
  The marker inside a string literal, or embedded in larger docstring text, is not.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _tq_100b_support as sup  # noqa: E402

# Spelled in pieces so no test file of the repo carries a literal tag line of its own.
MARK = "# cov" + "ers: "

_DRIVER = textwrap.dedent(
    """\
    import json, os, pickle, sys
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    import yaml
    if hasattr(yaml, "CSafeLoader"):
        yaml.SafeLoader = yaml.CSafeLoader
    import done_proof as d
    ac_root, test_root, cache = Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
    _real = d._build_ac_status_map
    def _cached(root):
        if cache.is_file():
            return pickle.loads(cache.read_bytes())
        built = _real(root)
        tmp = cache.with_name(cache.name + "." + str(os.getpid()))
        tmp.write_bytes(pickle.dumps(built))
        tmp.replace(cache)
        return built
    d._build_ac_status_map = _cached
    v = d.verify_done_eligible("ZZ-NOSUCH-0", ac_root=ac_root, test_root=test_root)
    print(json.dumps(v, default=str))
    """
)


def run_verdict(tree: Path, ac_store_dir: Path | None = None) -> dict:
    """Run verify_done_eligible over *tree* in a fresh subprocess; return the verdict."""
    ac_store_dir = ac_store_dir or sup.SOURCE_AC_STORE
    with tempfile.TemporaryDirectory() as tmp:
        driver = Path(tmp) / "_verdict_driver.py"
        driver.write_text(_DRIVER, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(driver), str(ac_store_dir), str(sup.AC_ROOT), str(tree),
             str(sup._map_cache_file(ac_store_dir))],
            capture_output=True, text=True, timeout=600, cwd=str(sup.REPO_ROOT),
        )
    if proc.returncode != 0:
        raise AssertionError(f"verdict driver failed rc={proc.returncode}: {proc.stderr[-1500:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def write_tree(root: Path, files: dict[str, str]) -> Path:
    """Write *files* (relative name -> source) under root/tree; return the tree."""
    tree = root / "tree"
    tree.mkdir(exist_ok=True)
    for name, text in files.items():
        (tree / name).write_text(text, encoding="utf-8")
    return tree


def dangling_ids(verdict: dict) -> list[str]:
    return [t["id"] for t in verdict.get("dangling_tags", [])]


def malformed_values(verdict: dict) -> list[str]:
    return [t["value"] for t in verdict["malformed_tags"]]
