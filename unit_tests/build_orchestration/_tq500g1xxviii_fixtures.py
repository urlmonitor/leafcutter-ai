"""
MODULE: unit_tests/build_orchestration/_tq500g1xxviii_fixtures.py
GOAL: Shared REAL sandbox and readers for the TQ-500g-1-xxviii tests (the finish step states that
    it runs deliberately weakened copies of the code, and keeps the reply and the prepared versions).
BUSINESS CONTEXT: Every run is the production command line on a real git repo and a real AC store
    (yaml.safe_dump); replies are written with json.dumps. What the answer names is opened and read.
ARCHITECTURE: Not a test file (leading underscore). Builds on the TQ-500g-1-ix / -x / -v / -xxiv
    fixtures. ``kept.versions`` may be a folder or a manifest file: ``version_files`` reads both.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1ix_fixtures as ix
import unit_tests.build_orchestration._tq500g1v_gate_fixtures as g
import unit_tests.build_orchestration._tq500g1x_fixtures as x
import unit_tests.build_orchestration._tq500g1xxiv_fixtures as f

STATEMENT = "runs deliberately weakened copies of the code, to test the tests"
STATUS = ["status", "--porcelain", "--untracked-files=all"]
ADD_DRY = ["add", "-A", "--dry-run"]

BO_ID = "BO-9200"
BO_FILE = "open_pr.py"
BO_TEST = "test_open_pr_refuses_and_keeps_every_setting"
ACCOUNT = "skip the account check"
SETTING_COUNT = 15
_SETTINGS = "".join(f"SETTING_{n:02d} = {n}\n" for n in range(1, SETTING_COUNT + 1))
BO_BASE = _SETTINGS + '\n\ndef open_pr(account_ok):\n    return "opened"\n'
BO_FIX = (_SETTINGS + '\n\ndef open_pr(account_ok):\n    if not account_ok:\n        return "refused"\n'
          '    return "opened"\n')
MARK = "WVTEXT"


def bo_replacements() -> dict[str, tuple[str, str, str]]:
    """The 16 wrong versions of open_pr.py: name -> (path, old, new); each new text holds ``MARK``."""
    out = {ACCOUNT: (BO_FILE, "if not account_ok:", f"if False:  # {MARK}-account")}
    for n in range(1, SETTING_COUNT + 1):
        line = f"SETTING_{n:02d} = {n}\n"
        out[f"change setting {n:02d}"] = (BO_FILE, line, f"SETTING_{n:02d} = 0  # {MARK}-{n:02d}\n")
    return out


def altered(source: str, repl: tuple[str, str, str]) -> bytes:
    """*source* with the one replacement applied, as bytes."""
    _path, old, new = repl
    assert source.count(old) == 1, f"{old!r} is not exactly once in the source"
    return source.replace(old, new, 1).encode("utf-8")


def build_bo(root: Path) -> x.XSandbox:
    """Work BO-9200: base open_pr.py, then the fix; one covering test that catches all 16 versions."""
    work, _ = gitfx.make_worktree(root, {"README.md": "sandbox\n"})
    asserts = "".join(f"    assert open_pr.SETTING_{n:02d} == {n}\n" for n in range(1, SETTING_COUNT + 1))
    test = (x._HEAD + "import open_pr\n\n\n" + f"def {BO_TEST}():\n    # covers: {BO_ID}\n"  # noqa: SLF001
            + '    assert open_pr.open_pr(False) == "refused"\n    assert open_pr.open_pr(True) == "opened"\n'
            + asserts)
    for rel, text in {".gitignore": "__pycache__/\n.pytest_cache/\n", BO_FILE: BO_BASE, x.TEST_FILE: test}.items():
        f.write(work / rel, text)
    base_sha = gitfx.commit_all(work, "base")
    f.write(work / BO_FILE, BO_FIX)
    gitfx.commit_all(work, "the fix")
    ac_root = root / "ac_store"
    spec = [{"name": BO_TEST, "must_catch": list(bo_replacements()), "in_scope_files": [BO_FILE]}]
    gitfx.write_ac_yaml(ac_root, BO_ID, spec)
    return x.XSandbox(root, work, ac_root, False, base_sha)


def blind_to_global_ignores(sb: x.XSandbox) -> None:
    """Make the sandbox's change status independent of the developer's own ignore file."""
    gitfx.run_git(["config", "core.excludesFile", str(sb.root / "no-global-ignores")], cwd=sb.work)


def reply_file(sb: x.XSandbox, work_key: str = ix.WORK_KEY, ac_ids: str = ix.AC_ID) -> Path:
    """Run the real ``list --work-key`` step and return the reply file it names for this round."""
    cmd = [sys.executable, str(ix.WRITER), "list", "--work-key", work_key, "--ac-ids", ac_ids,
           "--ac-root", str(sb.ac_root), "--test-root", str(sb.work), "--base-ref", sb.base_sha]
    proc = subprocess.run(cmd, cwd=sb.work, capture_output=True, text=True, timeout=600, env=x.env())
    out = ix.parse_one_json(proc, "list")
    assert proc.returncode == 0 and out["error"] is None, (proc.returncode, out, proc.stderr[-300:])
    return Path(out["reply_file"])


def finish_raw(sb: x.XSandbox, *, reply: Path | None = None, stdin: bytes = b"", statement: str | None = None,
               limit: int | None = None, **kw) -> subprocess.CompletedProcess:
    """Run the production ``finish`` command line; *reply* is a file, else *stdin* is sent."""
    cmd = g.finish_cmd(sb, **kw)
    if reply is not None:
        cmd[cmd.index("--reply") + 1] = str(reply)
    if statement is not None:
        cmd += ["--statement", statement]
    if limit is not None:
        cmd += ["--limit-seconds", str(limit)]
    raw = subprocess.run(cmd, cwd=sb.work, input=stdin, capture_output=True, timeout=900, env=x.env(), check=False)
    return subprocess.CompletedProcess(raw.args, raw.returncode, raw.stdout.decode("utf-8", "replace"),
                                       raw.stderr.decode("utf-8", "replace"))


def finish(sb: x.XSandbox, **kw) -> tuple[subprocess.CompletedProcess, dict]:
    """:func:`finish_raw` plus the one JSON object it printed."""
    proc = finish_raw(sb, **kw)
    return proc, ix.parse_one_json(proc, "gate")


def kept(out: dict) -> dict:
    """The answer's ``kept`` object ``{reply, versions, error}`` of a normal ending: ``error`` is null."""
    value = out.get("kept")
    assert isinstance(value, dict) and set(value) == {"reply", "versions", "error"}, f"kept is {value!r}: {sorted(out)}"
    assert value["error"] is None, f"a normal ending states a reason: {value}"
    return value


def existing(path: str | None) -> Path:
    """*path* as an existing absolute path."""
    assert isinstance(path, str) and Path(path).is_absolute() and Path(path).exists(), f"not a kept path: {path!r}"
    return Path(path)


def version_files(versions: str | None) -> dict[Path, bytes]:
    """Every file readable from the place the answer names: the files there, and the altered copies
    that a manifest among them points at."""
    place = existing(versions)
    files = [p for p in place.rglob("*") if p.is_file()] if place.is_dir() else [place]
    found = {p: p.read_bytes() for p in files}
    for data in list(found.values()):
        try:
            manifest = json.loads(data)
        except ValueError:
            continue  # not a manifest: an altered copy
        entries = manifest.get("entries", []) if isinstance(manifest, dict) else []
        for item in [i for e in entries for i in e.get("files", [])]:
            copy = Path(item["altered_copy"])
            assert copy.is_file(), f"the manifest names a copy that is gone: {copy}"
            found[copy] = copy.read_bytes()
    return found


def holding(versions: str | None, contents: list[bytes]) -> dict[Path, bytes]:
    """The files under *versions* that are one of *contents* or a manifest; every content must be there."""
    found = version_files(versions)
    missing = [c for c in contents if c not in found.values()]
    assert not missing, f"{len(missing)} prepared version(s) cannot be read under {versions}"
    return {p: d for p, d in found.items() if d in contents or b'"entries"' in d}


def unchanged(files: dict[Path, bytes]) -> None:
    """Every file of *files* is still there with the same bytes."""
    changed = [str(p) for p, data in files.items() if not p.is_file() or p.read_bytes() != data]
    assert not changed, f"a later round changed or removed what the earlier answer named: {changed}"
