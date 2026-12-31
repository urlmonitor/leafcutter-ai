"""
MODULE: worktree_head_files
GOAL: Say from the repository's own files that a workspace's HEAD is certainly a
    readable commit, so that ``list`` need not start git for it (BO-4600f-3).
BUSINESS CONTEXT: ``list`` asks every ready workspace whether its repository can
    still be read. One git process each made it take seconds, and the run list
    that waits for it has a budget of one second.
ARCHITECTURE: Stdlib-only, imports no other maker module. Used by the read-only
    ``list`` verb ALONE; clearing, ``locate`` and ``ensure`` decide with git
    (``worktree_remove_half.head_state``). The one answer given here is "yes,
    certainly readable": HEAD leads to a commit whose stored bytes hash to its
    id. Everything else - damaged, missing, unreadable, another format, anything
    not understood - answers False, and the caller then asks git. So this module
    can never call a repository unreadable.
"""

from __future__ import annotations

import hashlib
import logging
import mmap
import os
import re
import struct
import zlib
from pathlib import Path

_log = logging.getLogger(__name__)

_SHA = re.compile(rb"[0-9a-f]{40}\r?\n?")
_REF_NAME = re.compile(r"refs(/(?!\.)[^\x00-\x20\x7f~^:?*\[\\/]+(?<!\.lock))+")
_PACKED_HEADER = re.compile(rb"# pack-refs with:( [a-z-]+)* ?")
_PACKED_REF = re.compile(rb"([0-9a-f]{40}) ([^\x00-\x20]+)")
_PEELED = re.compile(rb"\^[0-9a-f]{40}")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_SECTION = re.compile(r'\[([A-Za-z0-9.-]+)( "(?:[^"\\]|\\.)*")?\]')
_QUOTED = r'"(?:[^"\\]|\\[\\"ntb])*"'
_VARIABLE = re.compile(rf'([A-Za-z][A-Za-z0-9-]*)(?:[ \t]*=[ \t]*((?:[^"\\]|\\[\\"ntb]|{_QUOTED})*))?')
_BOOLEAN, _TEXT = re.compile(r"true|false"), re.compile(r".*")
# The settings whose effect on git is known: what a clone and the maker write. Any other goes to git.
_KNOWN_SETTINGS: dict[tuple[str, str], re.Pattern[str]] = {
    ("core", "repositoryformatversion"): re.compile("0"),
    ("core", "autocrlf"): re.compile(r"true|false|input"),
    **{("core", name): _BOOLEAN for name in ("filemode", "bare", "logallrefupdates", "symlinks", "ignorecase",
                                             "precomposeunicode")},
    ("remote", "url"): _TEXT, ("remote", "fetch"): _TEXT, ("remote", "pushurl"): _TEXT,
    ("branch", "remote"): _TEXT, ("branch", "merge"): _TEXT, ("branch", "vscode-merge-base"): _TEXT,
    ("user", "name"): _TEXT, ("user", "email"): _TEXT,
    ("push", "default"): re.compile(r"nothing|matching|simple|upstream|current|tracking"),
    ("gc", "auto"): re.compile(r"[0-9]+"), ("maintenance", "auto"): _BOOLEAN,
}
_REDIRECTING = ("GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS",
                "GIT_GRAFT_FILE", "GIT_NAMESPACE", "GIT_OBJECT_DIRECTORY", "GIT_REPLACE_REF_BASE",
                "GIT_SHALLOW_FILE")
_PACK_COMMIT = 1


def _known_setting(section: str, name: str, value: str | None) -> bool:
    """True for a setting on the allow-list with a value it knows; a key without ``=`` never is."""
    allowed = _KNOWN_SETTINGS.get((section, name))
    return allowed is not None and value is not None and allowed.fullmatch(value) is not None


def _plain_config(path: Path) -> bool:
    """True for a config made of allow-listed settings only (so repository format 0 and nothing that changes reading)."""
    section = ""
    text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    if _CONTROL.search(text):  # to git these are no line ends and no blanks
        return False
    for raw in text.split("\n"):
        line = raw.strip(" \t")
        if not line or line.startswith(("#", ";")):
            continue
        header = _SECTION.fullmatch(line)
        if header:
            section = header.group(1).lower()
            continue
        variable = _VARIABLE.fullmatch(line)
        if not variable:
            return False
        value = variable.group(2)
        if not _known_setting(section, variable.group(1).lower(), None if value is None else value.strip(" \t").lower()):
            return False
    return True


def _good_ref_name(name: str) -> bool:
    """True for a name git accepts as a ref below ``refs/`` (stricter is fine, looser is not)."""
    return bool(_REF_NAME.fullmatch(name)) and ".." not in name and "@{" not in name and not name.endswith(".")


def _packed_refs(git_dir: Path) -> dict[str, str] | None:
    """``{ref: id}`` of ``packed-refs`` ({} when there is none), or None when it is not exactly as git writes it."""
    path = git_dir / "packed-refs"
    if not path.exists():
        return {}
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        return None
    lines = data.split(b"\n")[:-1]
    if lines and lines[0].startswith(b"#"):
        if not _PACKED_HEADER.fullmatch(lines[0]):
            return None
        lines = lines[1:]
    refs: dict[str, str] = {}
    previous, may_peel = b"", False
    for line in lines:
        record = _PACKED_REF.fullmatch(line)
        if record is None:
            if not (may_peel and _PEELED.fullmatch(line)):
                return None
            may_peel = False
            continue
        sha, raw = record.groups()
        name = raw.decode("utf-8")
        # git searches the file by halving it: out of order, a name it holds is not found.
        if raw <= previous or not _good_ref_name(name) or name.startswith("refs/replace/"):
            return None
        refs[name] = sha.decode("ascii")
        previous, may_peel = raw, True
    return refs


def _head_commit_id(git_dir: Path) -> str | None:
    """The id HEAD names, read from HEAD, the loose ref or ``packed-refs``; None when unsure."""
    packed = _packed_refs(git_dir)
    head = (git_dir / "HEAD").read_bytes()
    if packed is None:
        return None
    if _SHA.fullmatch(head):
        return head.strip().decode("ascii")
    if not head.startswith(b"ref: "):
        return None
    name = head[5:].decode("utf-8").rstrip("\r\n")
    if not _good_ref_name(name):
        return None
    loose = git_dir / name
    if not loose.exists():
        return packed.get(name)
    content = loose.read_bytes()
    return content.strip().decode("ascii") if _SHA.fullmatch(content) else None


def _inflate(handle, size_hint: int = 4096) -> tuple[bytes, bytes] | None:
    """``(content, bytes read past it)`` of the zlib stream at *handle*'s position; None when it is cut short."""
    stream, parts = zlib.decompressobj(), []
    while not stream.eof:
        chunk = handle.read(size_hint)
        if not chunk:
            return None
        parts.append(stream.decompress(chunk))
    return b"".join(parts), stream.unused_data


def _is_commit(sha: str, data: bytes) -> bool:
    """True when *data* is the content of the commit with id *sha*."""
    return hashlib.sha1(b"commit %d\x00" % len(data) + data, usedforsecurity=False).hexdigest() == sha


def _loose_commit(path: Path, sha: str) -> bool:
    """True when the loose object at *path* is exactly the commit *sha*."""
    with path.open("rb") as handle:
        stored = _inflate(handle)
        if stored is None or stored[1] or handle.read(1):  # git refuses bytes after the object
            return False
    header, _, data = stored[0].partition(b"\x00")
    return header == b"commit %d" % len(data) and _is_commit(sha, data)


def _index_offset(index: mmap.mmap, sha: bytes) -> int | None:
    """Where a version 2 pack index says *sha* lies in its pack; None when it is not there or the index is odd."""
    if len(index) < 1072 or index[:8] != b"\xfftOc\x00\x00\x00\x02":
        return None
    fanout = struct.unpack(">256I", index[8:1032])
    count = fanout[255]
    if any(before > after for before, after in zip(fanout, fanout[1:])):
        return None  # git refuses the whole index
    names, offsets, large = 1032, 1032 + count * 24, 1032 + count * 28
    if len(index) < large + 40 or (len(index) - large - 40) % 8 or len(index) > large + 40 + max(count - 1, 0) * 8:
        return None
    low, high = (fanout[sha[0] - 1] if sha[0] else 0), fanout[sha[0]]
    while low < high:
        middle = (low + high) // 2
        found = index[names + middle * 20:names + middle * 20 + 20]
        if found == sha:
            offset = struct.unpack_from(">I", index, offsets + middle * 4)[0]
            if not offset & 0x80000000:
                return offset
            return struct.unpack_from(">Q", index, large + (offset & 0x7FFFFFFF) * 8)[0]
        low, high = (middle + 1, high) if found < sha else (low, middle)
    return None


def _packed_commit(index_path: Path, sha: str) -> bool:
    """True when the pack beside *index_path* holds *sha* whole (not as a delta) and git would accept the pack."""
    with index_path.open("rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as index:
        offset = _index_offset(index, bytes.fromhex(sha))
        if offset is None:
            return False
        count, checksum = index[1028:1032], index[-40:-20]
    with index_path.with_suffix(".pack").open("rb") as pack:
        header = pack.read(12)
        pack.seek(-20, os.SEEK_END)
        if header[:8] not in (b"PACK\x00\x00\x00\x02", b"PACK\x00\x00\x00\x03") or header[8:12] != count or pack.read(20) != checksum:
            return False
        pack.seek(offset)
        byte = pack.read(1)
        if not byte or (byte[0] >> 4) & 7 != _PACK_COMMIT:
            return False
        size, shift = byte[0] & 0x0F, 4
        while byte[0] & 0x80:
            byte = pack.read(1)
            if not byte:
                return False
            size, shift = size | (byte[0] & 0x7F) << shift, shift + 7
        stored = _inflate(pack)
    return stored is not None and len(stored[0]) == size and _is_commit(sha, stored[0])


def _indexes(pack_dir: Path) -> list[Path]:
    """The pack indexes, the newest first: HEAD's commit is usually in a recent pack."""
    if not pack_dir.is_dir():
        return []
    with os.scandir(pack_dir) as entries:
        found = [(entry.stat().st_mtime_ns, entry.path) for entry in entries if entry.name.endswith(".idx")]
    return [Path(path) for _, path in sorted(found, reverse=True)]


def _readable(git_dir: Path) -> bool:
    """The whole check for one repository folder; see ``certainly_readable``."""
    if not (git_dir.is_dir() and (git_dir / "refs").is_dir() and (git_dir / "objects").is_dir()):
        return False
    if any((git_dir / name).exists() for name in ("commondir", "reftable", "shallow", "info/grafts", "refs/replace",
                                                   "objects/pack/multi-pack-index")):
        return False
    if not _plain_config(git_dir / "config"):
        return False
    sha = _head_commit_id(git_dir)
    if sha is None:
        return False
    loose = git_dir / "objects" / sha[:2] / sha[2:]
    if loose.exists():
        return _loose_commit(loose, sha)
    return any(_packed_commit(index, sha) for index in _indexes(git_dir / "objects" / "pack"))


def certainly_readable(workspace: Path) -> bool:
    """True only when *workspace*'s own repository certainly has a readable HEAD commit.

    False says nothing about the repository: the caller asks git.
    """
    if any(name in os.environ for name in _REDIRECTING):
        return False
    try:
        return _readable(workspace / ".git")
    except (OSError, ValueError, zlib.error, struct.error, IndexError) as exc:
        _log.debug("certainly_readable: %s is left to git: %s", workspace, exc)
        return False


# ===========================================================================
# DECISION HISTORY
# ===========================================================================
# - 2026-12-28 [python-coder/fast-lane, BO-4600f-3]: Created: ``list`` reads
#   HEAD from the files and asks git only where it is not certain. (ADR-018)
# - 2026-12-28 [python-coder/fast-lane, BO-4600f-3]: A config counts only when
#   every setting is on an allow-list with a known value; before, unknown keys
#   and keys without a value, which git may refuse, passed. (ADR-018)
# ===========================================================================
