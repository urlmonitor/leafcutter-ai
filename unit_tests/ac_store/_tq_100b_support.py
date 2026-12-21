"""
MODULE: unit_tests/ac_store/_tq_100b_support.py
GOAL: Shared helpers for the TQ-100b-4 / TQ-100b-5 / TQ-100b-5-i test files:
    run the real done-proof scanner in a fresh subprocess, reach the DEPLOYED
    layout, and drive the coverage-tag parity check as a process.
BUSINESS CONTEXT: Every helper here runs the real readers over real files; none
    compares pattern strings.

=== Contract the coder must satisfy (parity entry point) ===

  ``check_coverage_tag_parity.py`` lives beside ``check_done_proof.py`` in
  templates/scripts/commit_guardian/ (deployed to
  <layout>/.leafcutter/scripts/commit_guardian/). CLI::

      python check_coverage_tag_parity.py --test-root DIR [--source-dir DIR]

  It runs the closed set of recognition rules R1 (test_enforcement
  COVERS_TAG_RE via the done-proof scan), R1f (the import-fallback copy in
  check_done_proof.py), R2 (check_test_ac_tags COVERS_REGEX, presence only) and
  R3 (check_ac_coverage _COVERS_REGEX) over every test file under --test-root,
  locating its sibling reader modules from its own file location. With
  --source-dir it also runs R2's SOURCE copy
  (<DIR>/check_test_ac_tags.py) as rule ``R2src``.

  stdout is ONE JSON object::

      {"rules": ["R1","R1f","R2","R3"(,"R2src")], "records": <int>,
       "disagreements": [{"value": str, "file": str, "function": str|null,
                          "accepted_by": [rule,...], "rejected_by": [rule,...]}],
       "ok": <bool>}

  Exit status 0 iff there are no disagreements; 1 otherwise (and the block
  message on stderr names value, file, accepting and rejecting rules).
"""

from __future__ import annotations

import atexit
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
AC_ROOT = REPO_ROOT / "docs" / "acceptance-criteria"
UNIT_TESTS = REPO_ROOT / "unit_tests"
SOURCE_AC_STORE = REPO_ROOT / "scripts" / "ac_store"
SOURCE_GUARDIAN_TEMPLATES = REPO_ROOT / "templates" / "scripts" / "commit_guardian"

ID_SHAPE = re.compile(r"[A-Z]{2,6}(?:-[A-Z]{2,6})?-\d+[a-z\d-]*")
OWN_TEST_PREFIX = "test_tq_100b_"
PARITY_SCRIPT = "check_coverage_tag_parity.py"
# Probe id shape valid under every rule; spelled in two pieces so this very
# file never carries a literal tag line of its own.
PROBE_TAG_LINE = "# cov" + "ers: QQ-777"

_SCAN_DRIVER = textwrap.dedent(
    """\
    import json, sys
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    import yaml
    if hasattr(yaml, "CSafeLoader"):  # same parse result, ~10x faster than the pure-python loader
        yaml.SafeLoader = yaml.CSafeLoader
    import done_proof as d
    ac_root, test_root, mode = Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
    # The AC-store walk (~40 s, identical for every call over the same store and
    # reader) is memoised on disk; the scan of the tests tree is never cached.
    import pickle
    _real_map, _cache = d._build_ac_status_map, Path(sys.argv[5])
    def _cached_map(root):
        if _cache.is_file():
            return pickle.loads(_cache.read_bytes())
        built = _real_map(root)
        tmp = _cache.with_name(_cache.name + "." + str(__import__("os").getpid()))
        tmp.write_bytes(pickle.dumps(built))
        tmp.replace(_cache)
        return built
    d._build_ac_status_map = _cached_map
    if mode == "pre_narrowing_records":
        # The grammar every reader used before TQ-100b-4: any non-space run after
        # "covers:", one capture per line.
        import re, _done_proof_tag_scan as scan
        scan.COVERS_TAG_RE = re.compile(r"(?:#|//)\\s*covers:\\s*(\\S+)")
        scan.covers_ids_from_match = lambda text, match: [match.group(1)]
    if mode.endswith("records"):
        tags = d._scan_test_root_for_covers_tags(test_root)
        print(json.dumps([[str(t["location"]), t["ac_id"]] for t in tags
                          if not Path(str(t["file"])).name.startswith("test_tq_100b_")]))
    elif mode == "verdict":
        v = d.verify_done_eligible("ZZ-NOSUCH-0", ac_root=ac_root, test_root=test_root)
        print(json.dumps({"dangling": [t["id"] for t in v["dangling_tags"]],
                          "eligible": v["eligible"]}))
    else:
        m = d._build_ac_status_map(ac_root)
        tags = d._scan_test_root_for_covers_tags(test_root)
        counts = {}
        for t in tags:
            if t["ac_id"] in m and not Path(str(t["file"])).name.startswith("test_tq_100b_"):
                counts[t["ac_id"]] = counts.get(t["ac_id"], 0) + 1
        print(json.dumps({"unresolved": sorted({t["ac_id"] for t in tags if t["ac_id"] not in m}),
                          "resolved_counts": counts, "records": len(tags)}))
    """
)


_MAP_CACHE_DIR = Path(tempfile.mkdtemp(prefix="tq100b_map_"))
atexit.register(shutil.rmtree, _MAP_CACHE_DIR, ignore_errors=True)


def _map_cache_file(ac_store_dir: Path) -> Path:
    """One AC-status-map cache per reader copy (source and deployed stay separate)."""
    return _MAP_CACHE_DIR / (hashlib.sha1(str(ac_store_dir).encode()).hexdigest() + ".pkl")


def run_scan(ac_store_dir: Path, test_root: Path, mode: str = "scan") -> dict:
    """Run the real done-proof reader in a fresh subprocess and return its JSON."""
    with tempfile.TemporaryDirectory() as tmp:
        driver = Path(tmp) / "_scan_driver.py"
        driver.write_text(_SCAN_DRIVER, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(driver), str(ac_store_dir), str(AC_ROOT), str(test_root), mode,
             str(_map_cache_file(ac_store_dir))],
            capture_output=True, text=True, timeout=600, cwd=str(REPO_ROOT),
        )
    if proc.returncode != 0:
        raise AssertionError(f"scan driver failed rc={proc.returncode}: {proc.stderr[-1500:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def narrowing_mismatches(ac_store_dir: Path, test_root: Path) -> tuple[list[str], int]:
    """Compare the reader's tag records with the pre-narrowing grammar's, live.

    Both runs scan the same tree, so the comparison holds whatever tests are
    added later. Per tag line: an id-shaped capture must be read unchanged, a
    capture that is an id plus a comma (a comma-separated line) must be read
    starting with that id, and any other capture must be dropped. No new tag
    line may appear. Returns (mismatch descriptions, number of dropped captures).
    """
    def by_line(rows):
        lines: dict[str, list[str]] = {}
        for location, ac_id in rows:
            lines.setdefault(location, []).append(ac_id)
        return lines

    old = by_line(run_scan(ac_store_dir, test_root, mode="pre_narrowing_records"))
    new = by_line(run_scan(ac_store_dir, test_root, mode="records"))
    mismatches = [f"{loc}: new tag line {ids}" for loc, ids in new.items() if loc not in old]
    dropped = 0
    for loc, (capture,) in old.items():
        got = new.get(loc, [])
        if ID_SHAPE.fullmatch(capture):
            ok = got == [capture]
        elif capture.endswith(",") and ID_SHAPE.fullmatch(capture[:-1]):
            ok = got[:1] == [capture[:-1]]
        else:
            ok, dropped = got == [], dropped + 1
        if not ok:
            mismatches.append(f"{loc}: before {capture!r}, now {got}")
    return mismatches, dropped


def deployed_scripts_dir() -> Path:
    """The ``scripts`` directory of the shared deployed layout (a real build.py deploy)."""
    sys.path.insert(0, str(REPO_ROOT))
    try:
        from scripts.suite_performance import _shared_layout_producer as producer
        layout = producer.get_or_produce_shared_layout()
    finally:
        sys.path.remove(str(REPO_ROOT))
    for cand in (layout / ".leafcutter" / "scripts", layout / "scripts"):
        if (cand / "ac_store").is_dir() and (cand / "commit_guardian").is_dir():
            return cand
    raise AssertionError(f"no deployed ac_store + commit_guardian under {layout}")


def copy_deployed_project(dest: Path, with_source: bool = True) -> Path:
    """Copy the deployed ac_store and commit_guardian dirs (and R2's source) under *dest*.

    Returns the copied ``commit_guardian`` directory. When *with_source* the
    template source of check_test_ac_tags.py is copied to ``dest/source``.
    """
    scripts = deployed_scripts_dir()
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in ("ac_store", "commit_guardian"):
        shutil.copytree(scripts / name, dest / "scripts" / name, ignore=ignore)
    if with_source:
        (dest / "source").mkdir()
        shutil.copy2(SOURCE_GUARDIAN_TEMPLATES / "check_test_ac_tags.py", dest / "source")
    return dest / "scripts" / "commit_guardian"


def run_parity(guardian_dir: Path, test_root: Path, source_dir: Path | None = None):
    """Run the parity CLI found in *guardian_dir*; return (rc, parsed_json_or_None, stdout, stderr)."""
    script = guardian_dir / PARITY_SCRIPT
    cmd = [sys.executable, str(script), "--test-root", str(test_root)]
    if source_dir is not None:
        cmd += ["--source-dir", str(source_dir)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, cwd=str(guardian_dir))
    try:
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        payload = None
    return proc.returncode, payload, proc.stdout, proc.stderr


def make_probe_tree(root: Path) -> Path:
    """A real on-disk test tree whose one tag is valid under every reader."""
    tree = root / "probe_tests"
    tree.mkdir()
    (tree / "test_probe.py").write_text(
        "def test_probe():\n    " + PROBE_TAG_LINE + "\n    assert True\n", encoding="utf-8"
    )
    return tree


# One genuine recognition change per rule: the rule stops recognising ids with
# the probe prefix. Appended as a module-end override so it does not depend on
# how the rule's pattern happens to be spelled in the file.
_OVERRIDES = {
    "R1": ("ac_store/test_enforcement.py",
           '\nCOVERS_TAG_RE = re.compile(r"(?:#|//)\\s*covers:\\s*(?!QQ-)(\\S+)")\n'),
    "R1f": ("commit_guardian/check_done_proof.py",
            '\nCOVERS_TAG_RE = re.compile(r"(?:#|//)\\s*covers:\\s*(?!QQ-)(\\S+)")\n'),
    "R2": ("commit_guardian/check_test_ac_tags.py",
           '\nCOVERS_REGEX = re.compile(r"covers:\\s*(?!QQ-)[A-Z]{2,6}-[0-9]{3}")\n'),
    "R3": ("commit_guardian/check_ac_coverage.py",
           '\n_COVERS_REGEX = re.compile(r"#\\s*covers:\\s*(?!QQ-)([A-Z]{2,6}-[0-9]{3,})")\n'),
}
COSMETIC = "\n# cosmetic-only edit: no behaviour change\n"


def apply_change(scripts_copy: Path, rule: str, target: Path | None = None) -> None:
    """Apply the rule's recognition change (or, for R2src, to the source copy) in a temp copy."""
    rel, text = _OVERRIDES["R2" if rule == "R2src" else rule]
    path = target if target is not None else scripts_copy / rel
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def apply_cosmetic(path: Path) -> None:
    path.write_text(path.read_text(encoding="utf-8") + COSMETIC, encoding="utf-8")
