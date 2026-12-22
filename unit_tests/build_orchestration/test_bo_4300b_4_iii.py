"""
MODULE: unit_tests/build_orchestration/test_bo_4300b_4_iii.py
AC: BO-4300b-4-iii -- a workspace whose shim paths were turned into links by a stray bare build is
    not reported ready, and the maker's copy build puts copies back (keeping only links the project
    committed).
Real-filesystem proof in temporary git repositories: the readiness function the maker calls for its
verdict (worktree_readiness.install_paths_regular, via compute_checks) and the package build's own
install_shims run under the maker's environment. No build.py is spawned. Skipped, with the reason,
where the OS denies symlink creation.

DECISION HISTORY
====================================================================
- 2026-12-15 [test-writer/BO-4300b-4-iii]: Created the red baseline. (#TICKETLESS reason=quick-fix-ac-first)
====================================================================
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
for _p in (_REPO / "scripts", _REPO / "templates" / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import worktree_readiness as wr  # noqa: E402

_spec = importlib.util.spec_from_file_location("build_helpers", _REPO / "scripts" / "build_helpers.py")
assert _spec is not None and _spec.loader is not None  # noqa: S101
_bh = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("build_helpers", _bh)
_spec.loader.exec_module(_bh)

MAKER_ENV = {"LEAFCUTTER_SHIM_STRATEGY": "copy", "LEAFCUTTER_SHIM_KEEP_LINKS": "1"}
# (shim path, its output under .leafcutter) -- a sample of build_helpers.shim_map
SHIM_CASES = [
    ("scripts/feedback", "scripts/feedback"),
    (".claude/skills", "skills"),
    (".gemini", "gemini"),
]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c", "commit.gpgsign=false",
                    *args], cwd=root, check=True, capture_output=True, text=True)  # noqa: S603, S607


def _link_text(shim: str, output: str) -> str:
    """Relative link text from the shim's folder to its own output under .leafcutter."""
    depth = len(Path(shim).parts) - 1
    return "/".join([".."] * depth + [".leafcutter", output])


def _other_text(shim: str, output: str) -> str:
    """A different spelling of the same target: it still reaches the shim's own output."""
    parts = Path(shim).parts
    if len(parts) == 1:
        return "./.leafcutter/" + output
    return "/".join([".."] * (len(parts) - 1) + [parts[0], "..", ".leafcutter", output])


def _project(root: Path, shim: str, output: str) -> Path:
    """A git repository holding the install output (committed), with no shim path yet."""
    root.mkdir(parents=True)
    out = root / ".leafcutter" / output
    out.mkdir(parents=True)
    (out / "payload.txt").write_text("package content\n", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return root


def _link(root: Path, shim: str, text: str) -> None:
    path = root / shim
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(text, target_is_directory=True)


def _commit_link(root: Path, shim: str) -> None:
    _git(root, "add", "--", shim)
    _git(root, "commit", "-q", "-m", "commit shim link")


def _copy_shim(root: Path, shim: str, output: str) -> None:
    """The maker's own result: an ordinary directory copy of the output."""
    path = root / shim
    path.mkdir(parents=True)
    (path / "payload.txt").write_text("package content\n", encoding="utf-8")


def _build_shims(root: Path, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    for key, value in MAKER_ENV.items():
        monkeypatch.setenv(key, value)
    return _bh.install_shims(root, output_root=root / ".leafcutter", config={"output_root": ".leafcutter"}, force=True)


@pytest.fixture(autouse=True)
def _need_symlinks(tmp_path: Path) -> None:
    probe = tmp_path / "probe-link"
    try:
        probe.symlink_to("missing")
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"this OS denies symlink creation: {exc}")
    probe.unlink()


@pytest.mark.parametrize(("shim", "output"), SHIM_CASES)
def test_a_stray_link_at_a_shim_path_makes_the_workspace_unready(tmp_path, shim, output):
    # covers: BO-4300b-4-iii
    # angle: criterion
    """Readiness must refuse an uncommitted link at a shim path. Today install_paths_regular looks only at
    .leafcutter, .pre-commit-config.yaml and .git/hooks, so the link is not seen (RED: returns True).
    Control: the same path as an ordinary directory is ready (passes today)."""
    ordinary = _project(tmp_path / "ordinary", shim, output)
    _copy_shim(ordinary, shim, output)
    assert wr.install_paths_regular(ordinary) is True, "control: ordinary shim directory must stay ready"

    stray = _project(tmp_path / "stray", shim, output)
    _link(stray, shim, _link_text(shim, output))
    assert (stray / shim / "payload.txt").is_file(), "fixture: the link must lead to the output"
    assert wr.install_paths_regular(stray) is False, f"an uncommitted link at {shim} was reported ready"


@pytest.mark.parametrize(("shim", "output"), SHIM_CASES)
def test_the_maker_copy_build_replaces_an_uncommitted_shim_link(tmp_path, monkeypatch, shim, output):
    # covers: BO-4300b-4-iii
    # angle: discrimination
    # must_catch: kept_link keeping a link without checking that HEAD records it
    """Uncommitted link -> copy (RED today: kept as 'kept (existing link)'). Control: a committed link is
    kept (passes today). Wrong version: HEAD holds a link at the path but with other text than on disk;
    that must be replaced too (a check for 'any symlink in HEAD' would keep it)."""
    text = _link_text(shim, output)

    stray = _project(tmp_path / "stray", shim, output)
    _link(stray, shim, text)
    results = _build_shims(stray, monkeypatch)
    assert not (stray / shim).is_symlink(), f"an uncommitted link was kept: {results}"
    assert (stray / shim / "payload.txt").read_text(encoding="utf-8") == "package content\n"

    committed = _project(tmp_path / "committed", shim, output)
    _link(committed, shim, text)
    _commit_link(committed, shim)
    results = _build_shims(committed, monkeypatch)
    kept = [r["method"] for r in results if r["canonical"] == shim]
    assert (committed / shim).is_symlink() and os.readlink(committed / shim) == text, results
    assert kept == ["kept (existing link)"], results

    differs = _project(tmp_path / "differs", shim, output)
    _link(differs, shim, text)
    _commit_link(differs, shim)
    (differs / shim).unlink()
    _link(differs, shim, _other_text(shim, output))
    assert (differs / shim / "payload.txt").is_file(), "fixture: the re-pointed link must still reach the output"
    _build_shims(differs, monkeypatch)
    assert not (differs / shim).is_symlink(), "a link whose target differs from the committed one was kept"


@pytest.mark.parametrize(("shim", "output"), SHIM_CASES)
def test_a_committed_shim_link_does_not_make_the_workspace_unready(tmp_path, shim, output):
    # covers: BO-4300b-4-iii
    # angle: boundary
    # must_catch: accepting any link that resolves to the shim's output as committed
    """A shim path committed as a link to its own output passes readiness (passes today: shim paths are not
    inspected). The same path re-pointed on disk to a different spelling of a target that still reaches the
    output differs from HEAD and must fail (RED today: True)."""
    text = _link_text(shim, output)
    ws = _project(tmp_path / "ws", shim, output)
    _link(ws, shim, text)
    _commit_link(ws, shim)
    assert wr.install_paths_regular(ws) is True, "a committed shim link must not make the workspace unready"

    (ws / shim).unlink()
    _link(ws, shim, _other_text(shim, output))
    assert (ws / shim / "payload.txt").is_file(), "fixture: the re-pointed link must still reach the output"
    assert wr.install_paths_regular(ws) is False, "a link differing from the committed one was reported ready"


# ---------------------------------------------------------------------------
# Round 2: the answer the maker returns, the published list, parent folders.
# ---------------------------------------------------------------------------
def _answer_workspace(root: Path, cfg_dir: Path) -> tuple[Path, Path]:
    """A committed git workspace with a no-op declared install command; returns (workspace, config path)."""
    root.mkdir(parents=True)
    for rel in (".leafcutter/claude/skills", ".leafcutter/scripts/feedback", ".leafcutter/skills"):
        (root / rel).mkdir(parents=True)
        (root / rel / "payload.txt").write_text("package content\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "work")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "noop.py").write_text("pass\n", encoding="utf-8")
    config = cfg_dir / "skills_config.json"
    config.write_text(json.dumps({"workspace_install_command": ["{python}", str(cfg_dir / "noop.py")]}),
                      encoding="utf-8")
    return root, config


def _refusal(ws: Path, config: Path) -> dict:
    """The answer prove_ready (the maker's readiness verdict) returns for *ws*."""
    return wr.prove_ready(ws, str(ws), kind="work", branch="work", project_root=ws, config_path=config)


def test_the_readiness_answer_names_each_linked_shim_path_and_the_remedy(tmp_path):
    # covers: BO-4300b-4-iii
    # angle: failure
    """Two uncommitted shim links: the refusal text names both paths and the remedy. Today it says only
    'untrue of the workspace: install_paths_regular' (RED). The refusal itself already happens (passes)."""
    ws, config = _answer_workspace(tmp_path / "ws", tmp_path / "cfg")
    _link(ws, "scripts/feedback", "../.leafcutter/scripts/feedback")
    _link(ws, ".claude/skills", "../.leafcutter/skills")
    answer = _refusal(ws, config)
    assert answer.get("code") == "VERIFY_FAILED", answer
    assert "install_paths_regular" in answer.get("failed_ingredients", []), answer
    text = str(answer.get("message", ""))
    assert "scripts/feedback" in text and ".claude/skills" in text, f"the linked paths are not named: {text!r}"
    assert "remove" in text.lower() and "merge" in text.lower(), f"the remedy is not stated: {text!r}"


def test_readiness_reads_the_published_shim_list_without_build_helpers(tmp_path, monkeypatch, caplog):
    # covers: BO-4300b-4-iii
    # angle: real_artifact
    # must_catch: the readiness check importing build_helpers, or restating the shim list by hand
    """Run the real publishing phase, block build_helpers, and the stray link is still refused (passes today).
    A malformed published list (string, empty list) falls through with a warning (RED today: characters /
    nothing are read and the link is missed). git check-ignore ignores shim_paths.json like
    knowledge_sink.json in a repo that commits its config/ (RED today: only knowledge_sink.json is)."""
    import build_shim_paths as bsp  # noqa: PLC0415

    ws = _project(tmp_path / "ws", "scripts/feedback", "scripts/feedback")
    published = ws / ".leafcutter"
    assert bsp.build_install_declarations(published, {}, False, True) >= 1
    declared = json.loads((published / "config" / "shim_paths.json").read_text(encoding="utf-8"))
    assert "scripts/feedback" in declared["shim_paths"], declared
    _link(ws, "scripts/feedback", "../.leafcutter/scripts/feedback")
    with monkeypatch.context() as blocked:
        blocked.setitem(sys.modules, "build_helpers", None)  # a later `import build_helpers` raises ImportError
        assert wr.install_paths_regular(ws) is False, "the published list was not read without build_helpers"

    for label, payload in (("string", {"shim_paths": "scripts/feedback"}), ("empty", {"shim_paths": []})):
        caplog.clear()
        bad = _project(tmp_path / f"bad_{label}", "scripts/feedback", "scripts/feedback")
        (bad / ".leafcutter" / "config").mkdir()
        (bad / ".leafcutter" / "config" / "shim_paths.json").write_text(json.dumps(payload), encoding="utf-8")
        _link(bad, "scripts/feedback", "../.leafcutter/scripts/feedback")
        with caplog.at_level("WARNING"):
            ready = wr.install_paths_regular(bad)
        assert ready is False, f"a {label} shim list hid the stray link"
        assert any(r.levelname == "WARNING" for r in caplog.records), f"no warning for a {label} shim list"

    repo = tmp_path / "config_repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    bsp.build_install_declarations(repo / ".leafcutter", {}, False, True)
    ignored = {}
    for name in ("knowledge_sink.json", "shim_paths.json"):
        proc = subprocess.run(["git", "check-ignore", "-q", f".leafcutter/config/{name}"], cwd=repo,  # noqa: S603, S607
                              check=False, capture_output=True, text=True)
        ignored[name] = proc.returncode == 0
    assert ignored["knowledge_sink.json"] is True, f"control: {ignored}"
    assert ignored["shim_paths.json"] is True, f"the published list is not git-ignored: {ignored}"


@pytest.mark.parametrize(("parent", "target"), [(".claude", ".leafcutter/claude"), ("scripts", ".leafcutter/scripts")])
def test_a_link_at_a_folder_holding_shim_paths_is_reported(tmp_path, parent, target):
    # covers: BO-4300b-4-iii
    # angle: boundary
    # must_catch: inspecting only the leaf shim paths, so a link at their parent folder goes unseen
    """An uncommitted link at .claude (or scripts), the folder holding shim paths, is unready and named.
    Control: the same folder as an ordinary directory is ready (passes today)."""
    ws, config = _answer_workspace(tmp_path / "ws", tmp_path / "cfg")
    assert wr.install_paths_regular(ws) is True, "control: no link, ready"
    _link(ws, parent, target)
    assert wr.install_paths_regular(ws) is False, f"an uncommitted link at {parent} was reported ready"
    text = str(_refusal(ws, config).get("message", ""))
    assert re.search(rf"(?<![\w.]){re.escape(parent)}(?![\w/])", text), f"{parent} is not named: {text!r}"
