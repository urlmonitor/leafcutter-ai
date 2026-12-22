"""
MODULE: unit_tests/ac_store/_ac_record_support.py
GOAL: Shared helpers for the ACS-1800a test files that prove the AC-record
    writer (scripts/ac_store/ac_record.py).

Fixtures are frozen byte copies of REAL store records, kept under
tests/fixtures/ac_record_writer/<ID>.yaml.frozen (LF as committed). CRLF and mixed
variants are derived from those bytes by byte conversion; nothing is a hand-typed
YAML literal.  The writer is only ever reached through its real command line
(subprocess) or its public module entry; no helper here is mocked.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
AC_RECORD_CLI = REPO_ROOT / "scripts" / "ac_store" / "ac_record.py"
SCRIPTS_AC_STORE = REPO_ROOT / "scripts" / "ac_store"
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "ac_record_writer"

# Store-relative location of each real record (as in the committed store).
STORE_REL = {
    "ACS-200e": "ac-store/ACS-200-automated-verification/ACS-200e.yaml",
    "BO-202": "build-orchestration/BO-202.yaml",
    "ACD-1401": "ac-driven-dev/ACD-1401.yaml",
    "ACS-1700e-3-i": "ac-store/ACS-1700-store-connectedness/ACS-1700e-3-i.yaml",
    "ACS-1800": "ac-store/ACS-1800-honest-record-changes/ACS-1800.yaml",
    "ACD-1200a-11": "ac-driven-dev/ACD-1200-goal-to-epic/ACD-1200a-11.yaml",
    "ACS-100a-6": "ac-store/ACS-100-structured-requirements/ACS-100a-6.yaml",
    "GE-123a-4": "guardrail-engine/GE-123-suppression-narrows-never-disables/GE-123a-4.yaml",
}

VARIANTS = ("lf", "crlf")


def frozen(ac_id: str) -> bytes:
    """Return the frozen LF bytes of the real record *ac_id*."""
    return (FIXTURE_DIR / f"{ac_id}.yaml.frozen").read_bytes()


def to_crlf(data: bytes) -> bytes:
    """Convert every LF of LF-only *data* to CRLF."""
    return data.replace(b"\n", b"\r\n")


def to_mixed(data: bytes) -> bytes:
    """CRLF on odd-numbered lines, LF on even-numbered lines (1-based)."""
    parts = data.split(b"\n")
    out = []
    for idx, part in enumerate(parts[:-1]):
        out.append(part + (b"\r\n" if idx % 2 == 0 else b"\n"))
    out.append(parts[-1])
    return b"".join(out)


def variant(data: bytes, name: str) -> bytes:
    """Return *data* in line-ending variant *name* (lf, crlf or mixed)."""
    return {"lf": data, "crlf": to_crlf(data), "mixed": to_mixed(data)}[name]


def split_lines(data: bytes) -> list[bytes]:
    """Split only at LF / CRLF (never at U+2028 etc.), keeping endings."""
    return _keepends(data)


def _keepends(data: bytes) -> list[bytes]:
    out, start = [], 0
    while True:
        pos = data.find(b"\n", start)
        if pos < 0:
            if start < len(data):
                out.append(data[start:])
            return out
        out.append(data[start:pos + 1])
        start = pos + 1


def ending_of(line: bytes) -> bytes:
    """Return the line ending bytes of *line* (b'' when none)."""
    if line.endswith(b"\r\n"):
        return b"\r\n"
    if line.endswith(b"\n"):
        return b"\n"
    return b""


def load(data: bytes) -> dict:
    """Load YAML *data* bytes into a mapping."""
    return yaml.safe_load(data.decode("utf-8"))


def make_store(root: Path, records: dict[str, bytes]) -> dict[str, Path]:
    """Write *records* (id -> bytes) into <root>/docs/acceptance-criteria/.

    Returns id -> written path.  The repo root for the writer is *root*.
    """
    paths = {}
    for ac_id, data in records.items():
        path = root / "docs" / "acceptance-criteria" / STORE_REL[ac_id]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        paths[ac_id] = path
    return paths


def store_dir(root: Path) -> Path:
    """Return the store directory under *root*."""
    return root / "docs" / "acceptance-criteria"


def snapshot(root: Path) -> dict[str, str]:
    """Hash every entry (bytes and directory listing) under *root*."""
    snap = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        snap[rel] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "<dir>"
    return snap


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_cli(cwd: Path, *args: str, cli: Path = AC_RECORD_CLI) -> subprocess.CompletedProcess:
    """Run the real writer command as a subprocess with cwd *cwd*."""
    return subprocess.run(
        [sys.executable, str(cli), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=_env(),
    )


def answer_of(proc: subprocess.CompletedProcess) -> dict:
    """Parse the ONE JSON answer on stdout; fail with the raw streams otherwise."""
    out = proc.stdout.strip()
    assert out, f"the writer printed no answer (exit {proc.returncode}); stderr: {proc.stderr[-400:]}"
    try:
        answer = json.loads(out)
    except json.JSONDecodeError:
        pytest.fail(f"stdout is not one JSON document: {out[:300]!r}")
    assert isinstance(answer, dict) and "outcome" in answer, f"answer lacks an outcome: {answer!r}"
    return answer


def set_field(cwd: Path, ac_id: str, field: str, value) -> tuple[subprocess.CompletedProcess, dict]:
    """Run `set-field` through the command; return (process, parsed answer)."""
    proc = run_cli(cwd, "set-field", "--id", ac_id, "--field", field, "--value-json", json.dumps(value))
    return proc, answer_of(proc)


def add_item(cwd: Path, ac_id: str, field: str, item) -> tuple[subprocess.CompletedProcess, dict]:
    """Run `add-item` through the command; return (process, parsed answer)."""
    proc = run_cli(cwd, "add-item", "--id", ac_id, "--field", field, "--item-json", json.dumps(item))
    return proc, answer_of(proc)


def one_record(tmp_path: Path, ac_id: str, name: str = "lf", data: bytes | None = None) -> tuple[Path, bytes]:
    """Build a store holding only *ac_id* in variant *name*; return (file path, bytes)."""
    raw = variant(frozen(ac_id) if data is None else data, name)
    path = make_store(tmp_path, {ac_id: raw})[ac_id]
    return path, raw


def key_line_index(data: bytes, key: str) -> int:
    """Index (in LF/CRLF lines) of the column-0 line starting '<key>:' (parser-free, for fixtures with one such line)."""
    prefix = f"{key}:".encode()
    hits = [i for i, ln in enumerate(split_lines(data)) if ln.startswith(prefix)]
    assert len(hits) == 1, f"fixture has {len(hits)} column-0 {key} lines"
    return hits[0]


def copy_install_layout(dest: Path, extra_schema_property: str | None = None) -> Path:
    """Copy scripts/ac_store and config/ac_store_schema.json to a deployed-like layout.

    Also copies config/ac_record_protected_fields.json (the writer refuses to run without it).
    Returns the copied ac_record.py path (it may not exist before the writer does).
    With *extra_schema_property* the copied schema gains that string property.
    """
    shutil.copytree(SCRIPTS_AC_STORE, dest / "scripts" / "ac_store", ignore=shutil.ignore_patterns("__pycache__"))
    (dest / "config").mkdir(parents=True, exist_ok=True)
    schema = json.loads((REPO_ROOT / "config" / "ac_store_schema.json").read_text(encoding="utf-8"))
    if extra_schema_property:
        schema["properties"][extra_schema_property] = {"type": "string"}
    (dest / "config" / "ac_store_schema.json").write_text(json.dumps(schema), encoding="utf-8")
    # ACS-1800d: the writer reads its protected-field list from the install's own config/, so a
    # deployed-like copy must carry it (the schema copy alone leaves the writer with internal_error).
    shutil.copyfile(REPO_ROOT / "config" / "ac_record_protected_fields.json",
                    dest / "config" / "ac_record_protected_fields.json")
    return dest / "scripts" / "ac_store" / "ac_record.py"
