"""
MODULE: kernel.interaction.channel_proof
GOAL: The per-install answer key and the proof that an answer or cancel came through a person
    channel.
BUSINESS CONTEXT: DK-900f-1 / ADR-085 sections 3.3 and 3.4. Only Atlas and the terminal command
    compute a proof. It stops mistakes and honest agents, not a hostile program running under
    the same account, which can read the key (ADR-085 section 3.7).
ARCHITECTURE: The one place that knows the canonical form, so no caller re-implements it:

    response  = canonical JSON of the answer object: keys sorted, separators "," and ":",
                non-ASCII characters kept, encoded UTF-8
    message   = "<run_id>|<interaction_id>|<expected_state_revision>|<channel>|<sha256(response)>"
    proof     = hex(HMAC-SHA256(key, UTF-8(message)))

A cancel is proven with interaction_id "cancel", revision 0 and the response {}. The key is 32
random bytes in <config dir>/answer.key, readable by its owner alone.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from kernel.contracts.base import canonical_json, sha256_hex
from kernel.interaction import os_user

logger = logging.getLogger(__name__)

_KEY_FILE = "answer.key"
_KEY_BYTES = 32


class KeyLocationRefused(ValueError):
    """The key would lie somewhere an agent session is given to read."""

    def __init__(self, path: Path, root: Path) -> None:
        """Name the refused place and the folder it lies under."""
        super().__init__(f"the answer key may not lie at {path}, which is under {root}")


class KeyFileInvalid(ValueError):
    """The key file does not hold a key."""

    def __init__(self, path: Path) -> None:
        """Name the file."""
        super().__init__(f"{path} does not hold a {_KEY_BYTES}-byte key; delete it to make a new one")


def default_config_dir() -> Path:
    """Return <user config dir>/leafcutter, whatever the environment of the caller says."""
    return os_user.user_config_root() / "leafcutter"


def _create(path: Path) -> None:
    """Write a new key file unless one appears first; it is owner-only before it holds the key."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".answer.", dir=path.parent)
    fresh = Path(name)
    try:
        os.close(handle)
        os_user.restrict_to_owner(fresh)
        fresh.write_bytes(secrets.token_bytes(_KEY_BYTES))
        try:
            os.link(fresh, path)
        except FileExistsError:
            logger.debug("another process made the answer key first")
    finally:
        fresh.unlink(missing_ok=True)


def load_or_create_key(config_dir: Path, *, forbidden_roots: Iterable[Path] = ()) -> bytes:
    """Return the key of config_dir, creating it on first use.

    Args:
        config_dir: The folder that holds answer.key.
        forbidden_roots: Folders the key may not lie in or below: the repository, workspaces,
            the durable log root and the run root.

    Returns:
        bytes: The 32-byte key.

    Raises:
        KeyLocationRefused: Before anything is read or written.
        KeyFileInvalid: If the file holds something else than a key.
        OSError: If it cannot be written or read.
    """
    path = (Path(config_dir) / _KEY_FILE).resolve()
    for root in forbidden_roots:
        if path.is_relative_to(Path(root).resolve()):
            raise KeyLocationRefused(path, Path(root))
    try:
        if not path.is_file():
            _create(path)
        key = path.read_bytes()
    except OSError:
        logger.exception("the answer key at %s cannot be read or made", path)
        raise
    if len(key) != _KEY_BYTES:
        raise KeyFileInvalid(path)
    return key


def compute_proof(
    key: bytes, run_id: str, interaction_id: str, expected_state_revision: int, channel: str,
    response: Mapping[str, Any],
) -> str:
    """Return the hex proof over one answer (see the module docstring for the form)."""
    digest = sha256_hex(canonical_json(dict(response)))
    message = f"{run_id}|{interaction_id}|{expected_state_revision}|{channel}|{digest}"
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def proof_matches(expected: str, given: str) -> bool:
    """Compare two proofs in constant time; any text may be offered."""
    return hmac.compare_digest(expected.encode("utf-8"), given.encode("utf-8", "replace"))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Key, canonical form and proof. (#DK-900f-1)
# ====================================================================
