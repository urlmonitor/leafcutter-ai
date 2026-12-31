"""
MODULE: test_pull_request_project_context
GOAL: Verify that the pull-request agent template and project context file are
    correctly wired per TICKET-20260604-PullRequestAgentProjectContext.
BUSINESS CONTEXT: The pull-request agent must read PROJECT_CONTEXT.md before
    running gh pr create, so the EMU account guard and PR writing standards are
    applied automatically. This test verifies the wiring is in place.
ARCHITECTURE: The context-file checks read files from the repo. The BO-4500c-5-vii
    checks run the real open_pr.py step against a stand-in gh in scratch installs and
    read the shared reference layout.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent

_PULL_REQUEST_TEMPLATE = _REPO_ROOT / "templates" / "agents" / "pull-request.md"
_PROJECT_CONTEXT = (
    _REPO_ROOT / ".agents" / "agents" / "pull-request" / "PROJECT_CONTEXT.md"
)


class TestPullRequestTemplatePreflight(unittest.TestCase):
    """AC-4: pull-request template must contain Pre-Flight instruction for PROJECT_CONTEXT.md."""

    def setUp(self) -> None:
        with _PULL_REQUEST_TEMPLATE.open("r", encoding="utf-8") as f:
            self._template_text = f.read()

    def test_preflight_section_exists(self) -> None:
        """Template must contain a section named 'Pre-Flight' (AC-1, AC-4)."""
        self.assertIn(
            "Pre-Flight",
            self._template_text,
            "pull-request.md must contain a 'Pre-Flight' section header",
        )

    def test_project_context_reference_in_preflight(self) -> None:
        """Pre-Flight section must reference PROJECT_CONTEXT.md (AC-1, AC-4)."""
        # Find the Pre-Flight section and verify PROJECT_CONTEXT.md appears within it.
        preflight_idx = self._template_text.find("Pre-Flight")
        self.assertGreater(
            preflight_idx,
            -1,
            "No 'Pre-Flight' section found in pull-request.md",
        )
        # The reference to PROJECT_CONTEXT.md must appear after the Pre-Flight heading.
        context_idx = self._template_text.find("PROJECT_CONTEXT.md", preflight_idx)
        self.assertGreater(
            context_idx,
            preflight_idx,
            "PROJECT_CONTEXT.md must be referenced inside the Pre-Flight section of pull-request.md",
        )


class TestProjectContextFileExists(unittest.TestCase):
    """AC-5: .agents/agents/pull-request/PROJECT_CONTEXT.md must exist on disk."""

    def test_project_context_file_exists(self) -> None:
        """Project context file must be present at the expected repo-relative path (AC-5)."""
        self.assertTrue(
            _PROJECT_CONTEXT.exists(),
            f"Expected PROJECT_CONTEXT.md at {_PROJECT_CONTEXT} but file not found",
        )

    def test_project_context_file_is_not_empty(self) -> None:
        """Project context file must contain non-empty content."""
        self.assertGreater(
            _PROJECT_CONTEXT.stat().st_size,
            0,
            f"PROJECT_CONTEXT.md at {_PROJECT_CONTEXT} must not be empty",
        )


class TestProjectContextContent(unittest.TestCase):
    """AC-6: PROJECT_CONTEXT.md must contain the title limit (70) and the body structure.

    The account assertions were removed by BO-4500c-5-vii: no tracked file names an account.
    """

    def setUp(self) -> None:
        with _PROJECT_CONTEXT.open("r", encoding="utf-8") as f:
            self._context_text = f.read()

    def test_title_length_limit_70_present(self) -> None:
        """Context file must contain '70' for the PR title length limit (AC-3, AC-6)."""
        self.assertIn(
            "70",
            self._context_text,
            "PROJECT_CONTEXT.md must contain '70' (PR title length limit)",
        )

    def test_pr_summary_structure_present(self) -> None:
        """Context file must include the ## Summary / ## Test plan body structure (AC-3)."""
        self.assertIn(
            "## Summary",
            self._context_text,
            "PROJECT_CONTEXT.md must contain '## Summary' PR body structure",
        )
        self.assertIn(
            "## Test plan",
            self._context_text,
            "PROJECT_CONTEXT.md must contain '## Test plan' PR body structure",
        )


# ---------------------------------------------------------------------------
# BO-4500c-5-vii: the account comes from the install's own untracked configuration key
# (github_delivery.account), never from a tracked file. Stand-in gh from the open_pr harness.
# ---------------------------------------------------------------------------

_THIS_FILE = Path(__file__).resolve()
_DEFAULT_CONFIG = _REPO_ROOT / "config" / "skills_config.default.json"
_OLD_ASSERTIONS = ("test_emu_guard_urlmonitor_present", "test_gh_auth_switch_instruction_present")
_KEPT_ASSERTIONS = {  # kept unchanged: each still asserts exactly these strings in the context file
    "test_title_length_limit_70_present": {"70"},
    "test_pr_summary_structure_present": {"## Summary", "## Test plan"},
}
_ACCOUNT_MARKERS = ("urlmonitor", "gh auth switch")
_INSTALL_CONFIG_RELPATH = ".claude/skills_config.json"  # an untracked install configuration, like an adopter's

sys.path.insert(0, str(_REPO_ROOT / "unit_tests" / "scripts" / "open_pr"))
import _bo4500c_support as S  # noqa: E402  (the real-step harness: stand-in gh, scratch repo + origin)


def _world(root: Path, *, account: str | None = S.ACCOUNT) -> "S.World":
    """A scratch install whose own untracked skills_config.json names *account* (or names none)."""
    root.mkdir(parents=True, exist_ok=True)
    world = S.World(root)
    block = {"account": account} if account is not None else {}  # None: the block stays, only the key goes
    world.write_install_config({"github_delivery": block}, relpath=_INSTALL_CONFIG_RELPATH)
    return world


def _switch_users(world: "S.World") -> list[str]:
    """The accounts the recorded stand-in gh was asked to switch to, in order."""
    users: list[str] = []
    for call in world.calls():
        if call["kind"] == "switch":
            argv = call["argv"]
            users.extend(argv[argv.index(flag) + 1] for flag in ("--user", "-u") if flag in argv)
    return users


def _delivery_target_named(config_path: Path) -> list[str]:
    """The delivery keys (account / repository) a configuration file gives a value; [] when it names none."""
    block = json.loads(config_path.read_text(encoding="utf-8")).get("github_delivery")
    if not isinstance(block, dict):
        return []
    return [key for key in ("account", "repository") if block.get(key)]


def _key_sets_account(node: object) -> bool:
    """True when *node* (parsed JSON/YAML) holds github_delivery with a non-empty account anywhere inside."""
    if isinstance(node, dict):
        block = node.get("github_delivery")
        if isinstance(block, dict) and block.get("account"):
            return True
        return any(_key_sets_account(v) for v in node.values())
    if isinstance(node, list):
        return any(_key_sets_account(v) for v in node)
    return False


def _tracked_files_setting_account(repo: Path) -> list[str]:
    """Tracked JSON/YAML files (enumerated through git ls-files) that set github_delivery.account."""
    listing = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"], capture_output=True, check=True)
    hits: list[str] = []
    for rel in filter(None, listing.stdout.decode("utf-8").split("\0")):
        path = repo / rel
        if path.suffix not in (".json", ".yaml", ".yml") or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "github_delivery" not in text:
            continue
        try:
            docs = [json.loads(text)] if path.suffix == ".json" else list(yaml.safe_load_all(text))
        except (ValueError, yaml.YAMLError):
            continue
        if any(_key_sets_account(doc) for doc in docs):
            hits.append(rel)
    return hits


def _asserted_constants(func: ast.FunctionDef) -> set[str]:
    """The string literals passed as the first argument of self.assert* calls inside *func*."""
    return {
        call.args[0].value
        for call in ast.walk(func)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
        and call.func.attr.startswith("assert") and call.args
        and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)
    }


def _scratch_git_repo(root: Path, files: dict[str, str], *, track: bool = True) -> Path:
    """A real git repo at *root* holding *files*; committed when *track*, left untracked otherwise."""
    root.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e.x",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e.x"}
    subprocess.run(["git", "init", "-q", str(root)], check=True, env=env)
    (root / "keep.txt").write_text("x\n", encoding="utf-8")
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "keep.txt", *(files if track else [])], check=True, env=env)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "seed"], check=True, env=env)
    return root


def test_step_reads_the_account_key_from_a_test_installs_untracked_config_and_switches(tmp_path):
    # covers: BO-4500c-5-vii
    # angle: criterion
    """AC: with github_delivery.account = octo-maintainer in the install's own config, the step switches gh to it."""
    world = _world(tmp_path / "keyed")
    answer = S.run_answer(world)
    assert answer["status"] == "opened", answer
    assert _switch_users(world) == ["octo-maintainer"], world.calls()
    assert answer["account"] == "octo-maintainer", answer


def test_with_the_key_removed_the_step_makes_no_switch(tmp_path):
    # covers: BO-4500c-5-vii
    # angle: criterion
    """AC: the same install with the key deleted makes zero auth switch calls (control: with the key, exactly one)."""
    keyed = _world(tmp_path / "keyed")
    S.run_answer(keyed)
    assert len(_switch_users(keyed)) == 1
    bare = _world(tmp_path / "bare", account=None)
    answer = S.run_answer(bare)
    assert _switch_users(bare) == [], bare.calls()
    assert answer["status"] == "opened", answer


def test_shipped_default_install_config_names_no_account_and_no_repository():
    # covers: BO-4500c-5-vii
    # angle: criterion
    """AC: config/skills_config.default.json names no github_delivery account and no repository."""
    assert _DEFAULT_CONFIG.is_file(), _DEFAULT_CONFIG
    assert _delivery_target_named(_DEFAULT_CONFIG) == [], "the shipped default names a delivery account or repository"


@pytest.mark.shared_layout_reader
def test_an_install_built_from_the_package_starts_with_no_account_it_did_not_set(shared_reference_layout):
    # covers: BO-4500c-5-vii
    # angle: criterion
    """AC: the deployed step, asked in a built install, finds no account or repository; no deployed config names one."""
    layout = Path(shared_reference_layout)
    configs = [p for p in layout.rglob("*skills_config*.json") if "node_modules" not in p.parts]
    assert configs, f"the build deployed no install configuration under {layout}"
    for config in configs:
        assert _delivery_target_named(config) == [], f"{config} starts with a delivery account or repository"
    deployed = layout / ".leafcutter" / "scripts" / "open_pr_config.py"
    spec = importlib.util.spec_from_file_location("_bo4500c5vii_deployed_open_pr_config", deployed)
    step_config = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(step_config)
    delivery = step_config.read_delivery(layout, step_config.load_contract())
    assert (delivery["account"], delivery["repository"]) == (None, None), delivery


def test_rewritten_tests_assert_the_step_reads_the_key_and_the_default_names_no_account(tmp_path):
    # covers: BO-4500c-5-vii
    # angle: discrimination
    """Wrong versions caught: a default config that gains an account; a step copy that drops the account key read."""
    gained = tmp_path / "default_with_account.json"
    data = json.loads(_DEFAULT_CONFIG.read_text(encoding="utf-8"))
    data["github_delivery"] = {"account": "someone-personal"}
    gained.write_text(json.dumps(data), encoding="utf-8")
    assert _delivery_target_named(gained) == ["account"], "the default-config assertion cannot see an added account"
    assert _delivery_target_named(_DEFAULT_CONFIG) == [], "control: the real default must name nothing"

    genuine = _world(tmp_path / "genuine")
    S.run_answer(genuine)
    assert _switch_users(genuine) == ["octo-maintainer"], "control: the real step must switch"
    copy_root = tmp_path / "step_copy"
    copy_root.mkdir()
    script = S.copy_step_layout(copy_root)
    config_py = script.parent / "open_pr_config.py"
    source = config_py.read_text(encoding="utf-8")
    assert "        result[key] = value" in source, "the account-key read moved; update this wrong version"
    config_py.write_text(source.replace("        result[key] = value", "        pass"), encoding="utf-8")
    ignoring = _world(tmp_path / "ignoring")
    answer = S.answer_of(ignoring.run(script=script))
    assert answer["status"] == "opened", f"the altered copy must still run, so only the key read differs: {answer}"
    assert _switch_users(ignoring) == [], "a step that ignores the key must fail the switch assertion"


def test_no_git_tracked_file_sets_a_value_for_the_account_key(tmp_path):
    # covers: BO-4500c-5-vii
    # angle: criterion
    """AC: no tracked file sets github_delivery.account; a planted tracked fixture proves the check can fail."""
    planted = _scratch_git_repo(tmp_path / "planted", {"cfg.json": json.dumps({"github_delivery": {"account": "x"}})})
    assert _tracked_files_setting_account(planted) == ["cfg.json"], "the check cannot see a tracked account"
    untracked = _scratch_git_repo(tmp_path / "untracked",
                                  {".claude/skills_config.json": json.dumps({"github_delivery": {"account": "x"}})},
                                  track=False)
    assert _tracked_files_setting_account(untracked) == [], "an untracked install config must never be read"
    assert _tracked_files_setting_account(_REPO_ROOT) == []


def test_the_old_assertions_that_a_tracked_file_names_an_account_are_gone():
    # covers: BO-4500c-5-vii
    # angle: criterion
    """AC: no context-file test asserts an account any more; the two kept tests assert what they asserted before."""
    tree = ast.parse(_THIS_FILE.read_text(encoding="utf-8"))
    defined = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert not defined & set(_OLD_ASSERTIONS), f"still asserts a tracked file names an account: {defined & set(_OLD_ASSERTIONS)}"
    content_class = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TestProjectContextContent")
    methods = {n.name: n for n in content_class.body if isinstance(n, ast.FunctionDef)}
    for name, method in methods.items():
        hits = [c for c in _asserted_constants(method) if any(m in c for m in _ACCOUNT_MARKERS)]
        assert not hits, f"{name} still asserts the context file names an account: {hits}"
    for name, expected in _KEPT_ASSERTIONS.items():
        assert name in methods, f"{name} was removed; it must be kept unchanged"
        assert _asserted_constants(methods[name]) == expected, f"{name} changed what it asserts"


def test_open_pr_cli_reads_the_install_key_end_to_end(tmp_path):
    # covers: BO-4500c-5-vii
    # angle: reachability
    """AC: the real CLI, run as a subprocess with argv in the scratch install, answers account octo-maintainer."""
    world = _world(tmp_path / "cli")
    proc = world.run()
    answer = S.answer_of(proc)
    assert proc.returncode == 0, (answer, proc.stderr[-300:])
    assert answer["account"] == "octo-maintainer", answer
    assert _switch_users(world) == ["octo-maintainer"]
    assert world.state()["created"][0]["author"] == "octo-maintainer", "the review was not opened under the key's account"


if __name__ == "__main__":
    unittest.main()
