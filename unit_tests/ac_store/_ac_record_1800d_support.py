"""
MODULE: unit_tests/ac_store/_ac_record_1800d_support.py
GOAL: Shared helpers for the ACS-1800d red tests (guarded details change only with the right
    authority).  Every record is a frozen byte copy of a REAL store record, LF and CRLF.

Names the tests rely on (the contract the coder must provide; all in scripts/ac_store/):
  _ac_record_authority.load_protected_fields() -> list[dict]   entries of the install's own list
  _ac_record_authority.answer_key_path() -> Path                where the key is (test seam)
  _ac_record_authority.sign_grant(payload: Mapping[str, str], key: bytes) -> str
  _ac_record_authority.utc_now() -> datetime
  _ac_record_authority.protected_content_hash(record: Mapping) -> str   the content_sha256 value
  ac_record.REQUEST_INPUTS      the declared request inputs (option names), one declaration
  ac_record.ENV_VARS_READ       every environment variable the writer's modules read
"""
from __future__ import annotations

import ast
import contextlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import set_args  # noqa: E402
from _ac_record_support import (  # noqa: E402
    REPO_ROOT,
    SCRIPTS_AC_STORE,
    _env,
    answer_of,
    copy_install_layout,
    frozen,
    load,
    make_store,
    run_cli,
    variant,
)

SEAM_RUNNER_1800D = Path(__file__).resolve().parent / "ac_record_seam_runner_1800d.py"
PROTECTED_LIST_REL = ("config", "ac_record_protected_fields.json")
NAMES = ["lf", "crlf"]
NEW_CRITERIA = "Given a changed requirement\nWhen read\nThen it says something else\n"
SIX = [
    ("criteria", NEW_CRITERIA),
    ("title", "A different title for the requirement"),
    ("req_status", "draft"),
    ("depends_on", ["ACS-200"]),
    ("test_rationale", "Waived by nobody in particular."),
    ("test_required", False),
]


def sys_path_scripts() -> None:
    """Make scripts/ac_store importable for in-process use."""
    if str(SCRIPTS_AC_STORE) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_AC_STORE))


def authority_module():
    """Import the authority module (absent until ACS-1800d-1 is built)."""
    sys_path_scripts()
    import _ac_record_authority

    return _ac_record_authority


def evidence_args(grant: dict | None) -> list[str]:
    """The --evidence-json option for *grant* (nothing when None)."""
    return [] if grant is None else ["--evidence-json", json.dumps(grant)]


def one(tmp_path: Path, ac_id: str, name: str, data: bytes | None = None) -> tuple[Path, bytes]:
    """A store holding only *ac_id* in line-ending variant *name*; return (path, bytes)."""
    raw = variant(frozen(ac_id) if data is None else data, name)
    return make_store(tmp_path, {ac_id: raw})[ac_id], raw


def without_line(raw: bytes, key: str) -> bytes:
    """*raw* with the single column-0 '<key>:' line removed (an edit of real bytes)."""
    parts = raw.split(b"\n")
    hits = [i for i, ln in enumerate(parts) if ln.startswith(f"{key}:".encode())]
    assert len(hits) == 1, f"{len(hits)} column-0 {key} lines"
    del parts[hits[0]]
    return b"\n".join(parts)


def seam_run(cwd: Path, specs: list[dict], *argv: str) -> subprocess.CompletedProcess:
    """Run the real command through the 1800d seam runner and wait."""
    return subprocess.run([sys.executable, str(SEAM_RUNNER_1800D), json.dumps(specs), *argv], cwd=str(cwd),
                          capture_output=True, text=True, timeout=60, check=False, env=_env())


def install_key(tmp_path: Path) -> tuple[bytes, list[dict]]:
    """Write a temporary key file; return (key bytes, seam specs that point the writer at it)."""
    key = os.urandom(32)
    key_file = tmp_path / "test-answer.key"
    key_file.write_bytes(key)
    return key, [{"seam": "answer_key_path", "path": str(key_file)}]


def make_grant(key: bytes, record: dict, *, kind: str, record_id: str, field: str, role: str,
               channel: str, value: str | None = None, content_of: dict | None = None) -> dict:
    """A signed grant built with the writer's own shared functions (never hand-typed proof)."""
    auth = authority_module()
    now = datetime.now(timezone.utc)
    payload = {
        "kind": kind, "record_id": record_id, "field": field, "role": role, "channel": channel,
        "run_id": "run-acs-1800d", "content_sha256": auth.protected_content_hash(content_of or record),
        "issued_at": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(),
    }
    if value is not None:
        payload["value"] = value
    return {**payload, "proof": auth.sign_grant(payload, key)}


def install_copy(dest: Path, *, mutate=None) -> Path:
    """A deployed-like copy of the writer with the shipped protected list; *mutate* edits the list copy.

    Plain file copies (never build.py).  Returns the copied ac_record.py.
    """
    cli = copy_install_layout(dest)
    shipped = REPO_ROOT.joinpath(*PROTECTED_LIST_REL)
    assert shipped.is_file(), "config/ac_record_protected_fields.json is not shipped"
    target = dest.joinpath(*PROTECTED_LIST_REL)
    shutil.copyfile(shipped, target)
    if mutate is not None:
        mutate(target)
    return cli


@contextlib.contextmanager
def working_dir_and_env(root: Path, env: dict[str, str]):
    """chdir to *root* and set *env* for the in-process module entry; restore both afterwards."""
    old_cwd, old_env = os.getcwd(), {k: os.environ.get(k) for k in env}
    os.chdir(root)
    os.environ.update(env)
    try:
        yield
    finally:
        os.chdir(old_cwd)
        for key, val in old_env.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val


WRITER_SOURCES = ("ac_record.py", "_ac_record_text.py", "_ac_record_guard.py", "_ac_record_authority.py")


def _is_environ(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "environ" and isinstance(node.value, ast.Name) \
        and node.value.id == "os"


def _str_constant(node: ast.AST) -> str | None:
    """The string value of a string-literal node, else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _is_name(node: ast.AST, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _is_env_getter(func: ast.Attribute) -> bool:
    """True for os.environ.get and os.getenv."""
    return (func.attr == "get" and _is_environ(func.value)) or (func.attr == "getenv" and _is_name(func.value, "os"))


def _call_env_name(node: ast.Call) -> str | None:
    """The variable a getter or Path.home call reads (Path.home -> HOME), else None."""
    func = node.func
    if not isinstance(func, ast.Attribute):
        return None
    if _is_env_getter(func) and node.args:
        named = _str_constant(node.args[0])
        if named is not None:
            return named
    if func.attr == "home" and _is_name(func.value, "Path"):
        return "HOME"
    return None


def _node_env_name(node: ast.AST) -> str | None:
    """The environment variable name one AST node reads, else None."""
    if isinstance(node, ast.Subscript) and _is_environ(node.value):
        return _str_constant(node.slice)
    if isinstance(node, ast.Call):
        return _call_env_name(node)
    return None


def env_names_read(source: str) -> set[str]:
    """Environment variable names *source* reads: os.environ[..], os.environ.get, os.getenv, Path.home -> HOME."""
    names = (_node_env_name(node) for node in ast.walk(ast.parse(source)))
    return {name for name in names if name is not None}


def scan_writer_env_vars() -> set[str]:
    """Every variable the writer's own four source modules read, found by AST scan (no declared name trusted)."""
    scanned: set[str] = set()
    for name in WRITER_SOURCES:
        scanned |= env_names_read((SCRIPTS_AC_STORE / name).read_text(encoding="utf-8"))
    return scanned


def refusal_names(answer: dict, *words: str) -> bool:
    """True when every word occurs (case-insensitively) in the whole answer text."""
    text = json.dumps(answer).lower()
    return all(w.lower() in text for w in words)


__all__ = [
    "NAMES", "NEW_CRITERIA", "SIX", "WRITER_SOURCES", "env_names_read", "scan_writer_env_vars", "answer_of", "authority_module", "evidence_args", "frozen", "install_copy",
    "install_key", "load", "make_grant", "make_store", "one", "refusal_names", "run_cli", "seam_run", "set_args",
    "variant", "without_line", "working_dir_and_env",
]
