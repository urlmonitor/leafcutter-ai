"""
MODULE: _linkage_downgrade
GOAL: Detect a done -> not-done AC downgrade made while a covering test fails.
BUSINESS CONTEXT: A not-done AC's failing tests are informational, so flipping a
    shipped AC back from done would silently relax the gate for a real
    regression (TQ-100c-2-ii).  The downgrade is only blocked when BOTH signals
    fire: git history says the AC was done, and a covering test fails now.
ARCHITECTURE: Helper for ``scripts.ac_store.linkage_integrity_check`` (the one
    pre-pytest integrity entry point).  The prior state comes from the AC YAML
    file's git history (merge-base with main, and the last committed revision);
    the failing signal comes from running the covering tests in a subprocess.
    When git history is unavailable the AC is reported unverifiable on stderr
    (WARNING) and not flagged, so a non-git tree is never mistaken for a
    violation.
    The covering run empties the project's ``addopts``, drops ``PYTEST_ADDOPTS``
    and re-adds only those ``-p`` plugins of ``pytest.ini`` that are on the fixed
    list ``_FIXTURE_PLUGINS``.  Every other plugin stays out, so a test needing
    one fails and stays flagged.
    The covering tests of one file run in one process first; a test for which that
    run shows no plain pass is judged alone (TQ-100c-2-iii).
"""

from __future__ import annotations

import configparser
import os
import shlex
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

import yaml

_BASE_REFS = ("origin/main", "main", "master")
_GIT_TIMEOUT = 30
_TEST_TIMEOUT = 110
_JOINT_TIMEOUT = 450
_FILES_AT_ONCE = min(4, os.cpu_count() or 1)
# Plugins known to provide fixtures and not to turn a failure into a pass. Add one
# only after checking it neither deselects, skips, xfails nor rewrites the exit status
# towards success.
_FIXTURE_PLUGINS = frozenset({"scripts.suite_performance.pytest_shared_reference_layout"})


def _git(top: Path, *args: str) -> str | None:
    """Return stdout of ``git -C top args`` or None when git fails or is absent."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(top), *args],
            capture_output=True, text=True, timeout=_GIT_TIMEOUT, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"WARNING: linkage_integrity_check: git unavailable: {exc}", file=sys.stderr)
        return None
    return proc.stdout if proc.returncode == 0 else None


def find_ac_files(ac_store_root: str | Path, only: set[Path] | None = None) -> dict[str, Path]:
    """Return ``{ac_id: yaml_path}`` for every AC under *ac_store_root*.

    Reuses the scan_ac_store loader so the store is read one way. When *only*
    is given, just those (resolved) paths are loaded: parsing the whole store
    costs minutes, and only changed AC files can hold a downgrade.
    """
    from scripts.ac_store import scan_ac_store  # noqa: PLC0415

    found: dict[str, Path] = {}
    for path in scan_ac_store._walk_ac_yamls(Path(ac_store_root)):
        if only is not None and path.resolve() not in only:
            continue
        record = scan_ac_store._load_ac(path)
        if record and record.get("id"):
            found[str(record["id"])] = path
    return found


def _revisions(top: Path) -> list[str]:
    """Return the revisions that say what an AC's status was: merge-base(s) and HEAD."""
    revs: list[str] = []
    for ref in _BASE_REFS:
        base = _git(top, "merge-base", "HEAD", ref)
        if base and base.strip():
            revs.append(base.strip())
            break
    head = _git(top, "rev-parse", "HEAD")
    if head and head.strip():
        revs.append(head.strip())
    return revs


def changed_since_base(root: Path) -> set[Path] | None:
    """Return the files changed since the merge-base (committed or not); None if unknown.

    A downgrade is a change to the AC file, so an AC file outside this set
    cannot have gone done -> not-done and its git history need not be read.
    """
    top_out = _git(root, "rev-parse", "--show-toplevel")
    if not top_out:
        return None
    top = Path(top_out.strip())
    revs = _revisions(top)
    if not revs:
        return None
    out = _git(top, "diff", "--name-only", revs[0])
    if out is None:
        return None
    return {(top / line).resolve() for line in out.splitlines() if line.strip()}


def was_done_in_history(ac_file: Path) -> bool | None:
    """Return True/False whether git history shows *ac_file* as done; None if unknown.

    Args:
        ac_file: Path of the AC YAML file.

    Returns:
        True when the merge-base or last committed revision has
        ``work_status: done``; False when history is readable and never says so;
        None when git history is unavailable (not a repo, no commits).
    """
    top_out = _git(ac_file.parent, "rev-parse", "--show-toplevel")
    if not top_out:
        return None
    top = Path(top_out.strip())
    revs = _revisions(top)
    if not revs:
        return None
    rel = ac_file.resolve().relative_to(top.resolve()).as_posix()
    for rev in revs:
        text = _git(top, "show", f"{rev}:{rel}")
        if text is None:
            continue
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
            continue
        if isinstance(data, dict) and data.get("work_status") == "done":
            return True
    return False


def _plugin_args(test_file: Path) -> list[str]:
    """Return ``-p`` arguments for the listed fixture plugins registered for *test_file*.

    Reads ``addopts`` of the nearest ``pytest.ini`` above the test file and takes
    over only ``-p`` entries named in ``_FIXTURE_PLUGINS``.  No readable ini means
    no plugins, so a test that needs one fails and stays flagged.
    """
    ini = next((d / "pytest.ini" for d in test_file.parents if (d / "pytest.ini").is_file()), None)
    if ini is None:
        return []
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(ini.read_text(encoding="utf-8"))
        tokens = shlex.split(parser.get("pytest", "addopts", fallback=""))
    except (OSError, ValueError, configparser.Error) as exc:
        print(f"WARNING: linkage_integrity_check: cannot read plugins from {ini}: {exc}", file=sys.stderr)
        return []
    args: list[str] = []
    for token, following in zip(tokens, [*tokens[1:], ""]):
        if not token.startswith("-p"):
            continue
        name = token[2:] or following
        if name in _FIXTURE_PLUGINS:
            args += ["-p", name]
    return args


def _run_pytest(test_root: Path, records: list[dict], timeout: int, *extra: str) -> int | None:
    """Run the tests of *records* in one pytest process; return its exit status, None without one."""
    cmd = [
        sys.executable, "-m", "pytest", *(f"{r['file']}::{r['function']}" for r in records),
        "-q", "--no-header", "-p", "no:cacheprovider", "-o", "addopts=", f"--rootdir={test_root}",
        *_plugin_args((Path(test_root) / records[0]["file"]).resolve()), *extra,
    ]
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False,
            cwd=str(test_root), env={**env, "PYTHONUTF8": "1"},
        ).returncode
    except (OSError, subprocess.SubprocessError) as exc:
        what = f"{cmd[3]}: {exc}" if len(records) == 1 else f"{len(records)} tests together: {type(exc).__name__}"
        print(f"WARNING: linkage_integrity_check: cannot run {what}", file=sys.stderr)
        return None


def _plain_passes(report: Path, records: list[dict], seconds: float) -> list[dict]:
    """Return the records the JUnit *report* shows as passed; none when it is unreadable.

    A record passes only when every result of its test (one per parameter) is a pass and a
    run of its own would stay well inside its time limit.  Such a run also needs the time
    the joint run, which took *seconds*, spent outside the tests: start, imports, exit
    and all fixtures, since the report cannot say which of them the tests share.
    """
    try:
        tree = ElementTree.parse(report).getroot()
    except (OSError, ElementTree.ParseError):
        return []
    results: list[tuple[str, bool, float]] = []
    for case in tree.iter("testcase"):
        plain = all(case.find(tag) is None for tag in ("failure", "error", "skipped"))
        name = case.get("name", "").partition("[")[0]
        results.append((f"{case.get('classname')}.{name}", plain, float(case.get("time", 0))))
    outside = max(0.0, seconds - sum(spent for _, _, spent in results))
    passed: list[dict] = []
    for rec in records:
        name = f"{Path(rec['file']).stem}.{rec['function'].replace('::', '.')}"
        own = [(plain, spent) for test, plain, spent in results if test.endswith(name)]
        alone = outside + sum(spent for _, spent in own)
        if own and all(plain for plain, _ in own) and alone <= _TEST_TIMEOUT * 0.75:
            passed.append(rec)
    return passed


def _run_file(test_root: Path, records: list[dict]) -> tuple[bool, list[dict]]:
    """Run *records*, all from one file, in one process; return whether it ended clean and what passed."""
    limit = min(_JOINT_TIMEOUT, _TEST_TIMEOUT * len(records))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as scratch:
        report = Path(scratch) / "report.xml"
        started = time.monotonic()
        status = _run_pytest(test_root, records, limit, f"--junitxml={report}", "-o", "junit_duration_report=call")
        seconds = time.monotonic() - started
        return status == 0, _plain_passes(report, records, seconds) if status in (0, 1) else []


def _failing_of_file(test_root: Path, records: list[dict], clean: bool, passed: list[dict]) -> list[dict]:
    """Return the failing ones of *records* after a joint run of their file.

    Only a pass in a joint run that ended with exit status 0 is believed.  The passes of
    any other run are run together once more: a failing module teardown, for one, shows
    at the last test only but hits each test alone.  Whatever is left is judged alone.
    """
    believed = passed if clean else []
    if passed and not clean:
        clean, passed = _run_file(test_root, passed)
        believed = passed if clean else []
    doubtful = [rec for rec in records if rec not in believed]
    return [rec for rec in doubtful if _run_pytest(test_root, [rec], _TEST_TIMEOUT) not in (0, 5)]


def failing_tests(test_root: Path, records: list[dict]) -> list[dict]:
    """Return the records whose test currently fails, in the given order.

    The tests of one file run together, and up to ``_FILES_AT_ONCE`` files side by side.
    Files stay apart, so no conftest, pytest.ini or second file of the same name reaches
    the tests of another one.  Runs of a single test have the machine to themselves.
    Fail-safe: a test without a pass in a clean joint run is judged by a run of its own,
    and one that errors, times out or cannot start counts as failing.
    """
    files: dict[Path, list[dict]] = {}
    for rec in records:
        files.setdefault((Path(test_root) / rec["file"]).resolve(), []).append(rec)
    groups = list(files.values())
    with ThreadPoolExecutor(max_workers=_FILES_AT_ONCE) as pool:
        outcomes = list(pool.map(lambda group: _run_file(test_root, group), groups))
    failing = [
        rec for group, (clean, passed) in zip(groups, outcomes, strict=True)
        for rec in _failing_of_file(test_root, group, clean, passed)
    ]
    return [rec for rec in records if rec in failing]


def find_downgrades_while_failing(
    records: list[dict], cache: dict[str, str], ac_store_root: str | Path, test_root: Path
) -> list[tuple[str, str, dict]]:
    """Return ``(ac_id, work_status, record)`` for each downgraded AC with a failing covering test.

    Args:
        records: ``{test_id, covers_tag, file, function}`` dicts read from the test tree.
        cache: AC id -> work_status mapping.
        ac_store_root: AC store root (to locate each AC file for its git history).
        test_root: Test tree root the covering tests run under.

    Returns:
        One tuple per failing covering test of an AC that was done and is not now.
    """
    by_ac: dict[str, list[dict]] = {}
    for rec in records:
        ac_id = rec.get("covers_tag")
        if ac_id in cache and cache[ac_id] != "done" and rec.get("file"):
            by_ac.setdefault(ac_id, []).append(rec)
    if not by_ac:
        return []
    files = find_ac_files(ac_store_root, only=changed_since_base(Path(ac_store_root)))
    flagged: list[tuple[str, str, dict]] = []
    for ac_id, recs in sorted(by_ac.items()):
        if ac_id not in files:
            continue
        was_done = was_done_in_history(files[ac_id])
        if was_done is None:
            print(
                f"WARNING: linkage_integrity_check: git history unavailable for {ac_id}; "
                "cannot verify it was never done.",
                file=sys.stderr,
            )
        elif was_done:
            flagged.extend((ac_id, cache[ac_id], r) for r in failing_tests(test_root, recs))
    return flagged
