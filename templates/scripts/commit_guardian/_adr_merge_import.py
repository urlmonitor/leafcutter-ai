"""
Recognise an ADR file that a merge brought in, and find any OTHER claimant.

MODULE: _adr_merge_import
GOAL: Let check_adr_collision.py excuse a staged ADR that is byte-for-byte the
    file a merge is importing from MERGE_HEAD (a branch other than
    origin/main), while still refusing the number when a DIFFERENT ADR file
    claims it anywhere the guard can see.
BUSINESS CONTEXT: Merging a branch that carries ADR-059 stages that file. The
    guard also finds ADR-059 on the in-flight remote branch it came from and
    used to call it "already claimed" -- the file colliding with itself --
    blocking an approved merge. The identity of the claim is (path, blob), not
    the number: the import is its own claim, anything else is a real second
    claimant.
ARCHITECTURE: Pure helpers over git reads (run_git); every read that cannot be
    completed raises ReadFailure, so an unreadable MERGE_HEAD fails closed per
    ADR-029 Amendment 1. Nothing here exempts a number; the caller still judges
    each staged file on its own path.

DECISION HISTORY:
  - 2026-12-21 [python-coder/GE-122a-1-ii]: Created. Fixes the false "ADR-059
    already claimed" when a branch merges a non-main branch's ADR. The probe is
    MERGE_HEAD:path blob equality plus absence from HEAD, and the number stays
    contested if any other (path, blob) claims it on origin/main, any remote
    branch, or HEAD. (#TICKETLESS reason=false-claim-on-merge-fix)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_THIS_DIR = str(Path(__file__).resolve().parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from _adr_git import ReadFailure, run_git  # type: ignore[import]  # noqa: E402

_ADR_DIR = "docs/architecture/adrs/"
_LS_TREE_RE = re.compile(r"^\d+ blob ([0-9a-f]+)\t(.+)$")
_ADR_NAME_RE = re.compile(r"ADR-(\d+)-.*\.md$", re.IGNORECASE)


def merge_head_sha() -> str | None:
    """Return the commit MERGE_HEAD names, or None when no merge is in progress.

    Returns:
        str | None: The merge-head commit sha, or None if there is no MERGE_HEAD.

    Raises:
        ReadFailure: When MERGE_HEAD exists but does not resolve to a commit --
            the merge state is unreadable, so no import can be vouched for.
    """
    rc, stdout, stderr = run_git("rev-parse", "--git-path", "MERGE_HEAD")
    if rc != 0:
        raise ReadFailure(f"could not locate MERGE_HEAD: {stderr.strip()}")  # noqa: TRY003
    if not Path(stdout.strip()).exists():
        return None
    rc, stdout, stderr = run_git("rev-parse", "--verify", "MERGE_HEAD^{commit}")
    if rc != 0:
        raise ReadFailure(  # noqa: TRY003
            f"MERGE_HEAD exists but is not a readable commit: {stderr.strip()}"
        )
    return stdout.strip()


def staged_blob(path: str) -> str | None:
    """Return the blob sha staged at path, or None when it is not in the index."""
    rc, stdout, _ = run_git("rev-parse", f":{path}")
    return stdout.strip() if rc == 0 else None


def is_merge_head_import(path: str, merge_head: str) -> bool:
    """Return True when the staged file is exactly what MERGE_HEAD carries.

    Three probes, all on THIS path: the staged blob equals the blob at
    MERGE_HEAD, and the path was not already in HEAD. A modified blob, or a
    file the author wrote at a path the merge also happens to carry, is not an
    import.

    Args:
        path: Path of the staged ADR file being judged.
        merge_head: Commit sha returned by merge_head_sha().

    Returns:
        bool: True if staging this file is what the merge did.
    """
    blob = staged_blob(path)
    rc, stdout, _ = run_git("rev-parse", f"{merge_head}:{path}")
    if blob is None or rc != 0 or stdout.strip() != blob:
        return False
    rc_head, _, _ = run_git("cat-file", "-e", f"HEAD:{path}")
    return rc_head != 0


def _claims_on_ref(ref: str) -> list[tuple[int, str, str]]:
    """Return (number, path, blob) for every ADR file on ref; [] if unreadable."""
    rc, stdout, _ = run_git("ls-tree", "-r", ref, _ADR_DIR)
    if rc != 0:
        return []
    claims = []
    for line in stdout.splitlines():
        found = _LS_TREE_RE.match(line.strip("\r"))
        name = _ADR_NAME_RE.match(Path(found.group(2)).name) if found else None
        if found and name:
            claims.append((int(name.group(1)), found.group(2), found.group(1)))
    return claims


def collect_claims() -> list[tuple[str, int, str, str]]:
    """Return (ref, number, path, blob) over origin/main, every remote branch and HEAD.

    Raises:
        ReadFailure: When the remote-branch listing could not be read.
    """
    rc, stdout, stderr = run_git("branch", "-r", "--format=%(refname:short)")
    if rc != 0:
        raise ReadFailure(  # noqa: TRY003
            f"could not list remote branches (git branch -r exited {rc}): {stderr.strip()}"
        )
    refs = ["origin/main", "HEAD", *[b.strip() for b in stdout.splitlines() if b.strip()]]
    return [
        (ref, num, path, blob)
        for ref in dict.fromkeys(refs)
        for num, path, blob in _claims_on_ref(ref)
    ]


def find_foreign_claim(
    num: int, path: str, claims: list[tuple[str, int, str, str]]
) -> str | None:
    """Return a description of a DIFFERENT ADR file claiming num, if any.

    The staged import's own (path, blob) -- on whichever remote it came from --
    is not foreign; a different path, or the same path holding a different
    blob, is.

    Args:
        num: ADR integer claimed by the staged import.
        path: Path of the staged import.
        claims: Output of collect_claims().

    Returns:
        str | None: "<path> on <ref>" for the first foreign claimant, else None.
    """
    own_blob = staged_blob(path)
    for ref, claim_num, claim_path, blob in claims:
        if claim_num == num and (claim_path != path or blob != own_blob):
            return f"{claim_path} on {ref}"
    return None
