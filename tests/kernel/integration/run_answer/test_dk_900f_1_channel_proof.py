"""DK-900f-1: the per-install key and the proof's documented canonical form (ADR-085 3.3-3.4)."""

from __future__ import annotations

import hashlib
import hmac
import stat
import subprocess
import sys

import pytest

RESPONSE = {"free_text": "offline stub test ü", "choice_id": "approve"}
# The canonical response: sorted keys, compact separators, non-ASCII kept, UTF-8.
CANONICAL = '{"choice_id":"approve","free_text":"offline stub test ü"}'


def test_channel_proof_matches_documented_vector_and_key_file_is_private(tmp_path):
    # covers: DK-900f-1
    # angle: real_artifact
    from kernel.interaction import channel_proof

    key = bytes(range(32))
    digest = hashlib.sha256(CANONICAL.encode("utf-8")).hexdigest()
    message = f"gr-plan-0203|int-0000000000000203|0|atlas|{digest}".encode()

    proof = channel_proof.compute_proof(
        key, "gr-plan-0203", "int-0000000000000203", 0, "atlas", RESPONSE)

    assert proof == hmac.new(key, message, hashlib.sha256).hexdigest()

    folder = tmp_path / "config" / "leafcutter"
    key = channel_proof.load_or_create_key(folder)
    path = folder / "answer.key"

    assert len(key) == 32 and path.read_bytes() == key
    assert channel_proof.load_or_create_key(folder) == key, "the key was replaced"
    assert channel_proof.load_or_create_key(tmp_path / "second") != key, "not random"
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        return
    saved = tmp_path / "acl.txt"
    subprocess.run(["icacls", str(path), "/save", str(saved)], check=True,
                   capture_output=True)
    sddl = saved.read_text(encoding="utf-16-le").splitlines()[1]
    dacl = sddl[sddl.index("D:"):]
    assert dacl.startswith("D:P"), f"the key inherits its folder's access: {dacl}"
    for group in (";;;WD)", ";;;BU)", ";;;AU)"):
        assert group not in dacl, f"others may read the key: {dacl}"


@pytest.mark.parametrize("inside", ["", "deeper/leafcutter"])
def test_key_is_never_created_under_a_forbidden_root(tmp_path, inside):
    # covers: DK-900f-1
    # angle: failure
    """Repository, workspace, durable log root and run root are passed as forbidden."""
    from kernel.interaction import channel_proof

    root = tmp_path / "workspace"
    root.mkdir()

    with pytest.raises(channel_proof.KeyLocationRefused):
        channel_proof.load_or_create_key(root / inside, forbidden_roots=[root])

    assert not list(root.rglob("answer.key"))


def test_default_key_folder_does_not_follow_the_callers_environment(tmp_path, monkeypatch):
    # covers: DK-900f-1
    # angle: discrimination
    """Otherwise a caller points the verifier at a key folder of its own and signs for itself."""
    from kernel.interaction import channel_proof

    before = channel_proof.default_config_dir()
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))

    assert channel_proof.default_config_dir() == before
    assert before.is_absolute() and before.name == "leafcutter"
