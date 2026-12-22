"""
MODULE: unit_tests/scripts/open_pr/_bo4500c_support.py
GOAL: Shared harness for the BO-4500c-1 / BO-4500c-2 (-i, -ii, -iii) tests of the shared review
    step templates/scripts/open_pr.py. Builds a real workspace (git repo + bare origin), a stateful
    fake ``gh`` (and a recording ``git`` / ``ssh`` wrapper) on PATH, and runs the REAL step as a
    subprocess. Nothing here is production code; it only drives and observes the step.

Fake gh behaviour (state file, JSON, GH_FAKE_STATE):
    hosts           {host: {"logged_in": [...], "active": name}}   multi-host report order kept
    switch_noop     "auth switch" exits 0 but changes nothing
    status_exit     non-zero exit code of "auth status" (0 = normal)
    status_no_active  "auth status" exits 0 but every block says "Active account: false"
    status_all_hosts  "auth status" ignores --hostname and prints every host (a gh that does not scope)
    existing_prs    open reviews returned by "pr list" / GET api (number, url, headRefName, ...)
    default_branch  name returned by repo view / repos/<o>/<r>
    emu_block       "pr create" fails with the EMU createPullRequest error
    created         reviews created (author derived like real gh: GH_TOKEN, GITHUB_TOKEN, else
                    the active account of github.com)
    The fake ignores --jq/--template and always prints JSON (``pr list``: a list of objects with
    number, url, headRefName, baseRefName, state; ``repo view``: {"defaultBranchRef": {"name"}};
    ``api repos/o/r``: {"default_branch"}; ``api -X POST .../pulls``: {"number","html_url"}).
    A token env value of the form ``token-of-<account>`` makes that variable name an account.
Every gh / git / ssh call is appended to GH_FAKE_LOG as one JSON line: tool, argv, tokens (the
    token variables present in that child's environment), cwd.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
STEP_SCRIPT = REPO_ROOT / "templates" / "scripts" / "open_pr.py"
STEP_CONFIG = REPO_ROOT / "config" / "open_pr_step.json"
STEP_SCHEMA = REPO_ROOT / "config" / "open_pr_step.schema.json"
BRANCH = "feature/bo-9999-demo"
ACCOUNT = "octo-maintainer"
OTHER = "octo-emu-corp"
TOKEN_VARS = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN")
ANSWER_KEYS = ("status", "reason_code", "reason", "pr_number", "pr_url", "path_used", "head",
               "base", "account", "detail", "answer_version")
REVIEW_CALLS = ("list", "create", "api", "repo_view")

_FAKE_GH = r'''#!{python}
import json, os, sys
state_path = os.environ["GH_FAKE_STATE"]
state = json.load(open(state_path))
argv = sys.argv[1:]
tokens = {{k: os.environ[k] for k in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN") if k in os.environ}}
with open(os.environ["GH_FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({{"tool": "gh", "argv": argv, "tokens": tokens, "cwd": os.getcwd()}}) + "\n")

def save():
    json.dump(state, open(state_path, "w"))

def opt(names):
    for i, a in enumerate(argv):
        if a in names and i + 1 < len(argv):
            return argv[i + 1]
    return None

def author():
    for var in ("GH_TOKEN", "GITHUB_TOKEN"):
        if var in tokens:
            return tokens[var].replace("token-of-", "")
    return state["hosts"].get("github.com", {{}}).get("active")

if argv[:2] == ["auth", "switch"]:
    user = opt(("--user", "-u"))
    host = opt(("--hostname", "-h")) or "github.com"
    info = state["hosts"].get(host)
    if info is None or user not in info["logged_in"]:
        sys.stderr.write("no accounts matched that criteria\n")
        sys.exit(1)
    if not state.get("switch_noop"):
        info["active"] = user
        save()
    sys.exit(0)
if argv[:2] == ["auth", "status"]:
    if state.get("status_exit"):
        sys.stderr.write("fake gh: auth status failed\n")
        sys.exit(state["status_exit"])
    only = None if state.get("status_all_hosts") else opt(("--hostname", "-h"))
    for host, info in state["hosts"].items():
        if only and host != only:
            continue
        print(host)
        for name in info["logged_in"]:
            active = (name == info["active"]) and not state.get("status_no_active")
            print("  ✓ Logged in to %s account %s (keyring)" % (host, name))
            print("  - Active account: %s" % ("true" if active else "false"))
    sys.exit(0)
if argv[:2] == ["pr", "list"]:
    if state.get("list_error"):
        sys.stderr.write(state["list_error"])
        sys.exit(1)
    head = opt(("--head", "-H"))
    rows = [p for p in state["existing_prs"] if head is None or p["headRefName"] == head]
    print(json.dumps(rows))
    sys.exit(0)
if argv[:2] == ["pr", "create"]:
    if state.get("emu_block"):
        sys.stderr.write("GraphQL: Unauthorized: As an Enterprise Managed User, you cannot access this content (createPullRequest)\n")
        sys.exit(1)
    number = 100 + len(state["created"])
    pr = {{"number": number, "url": "https://github.com/octo/demo/pull/%d" % number,
          "headRefName": opt(("--head", "-H")) or "", "baseRefName": opt(("--base", "-B")) or "main",
          "state": "OPEN", "author": author(), "via": "cli"}}
    state["created"].append(pr)
    state["existing_prs"].append(pr)
    save()
    print(pr["url"])
    sys.exit(0)
if argv[:2] == ["repo", "view"]:
    print(json.dumps({{"defaultBranchRef": {{"name": state["default_branch"]}}}}))
    sys.exit(0)
if argv and argv[0] == "api":
    joined = " ".join(argv)
    if "POST" in argv and "/pulls" in joined:
        number = 100 + len(state["created"])
        fields = {{}}
        for i, a in enumerate(argv):
            if a in ("-f", "-F", "--field", "--raw-field") and i + 1 < len(argv) and "=" in argv[i + 1]:
                k, v = argv[i + 1].split("=", 1)
                fields[k] = v
        pr = {{"number": number, "url": "https://github.com/octo/demo/pull/%d" % number,
              "headRefName": fields.get("head", ""), "baseRefName": fields.get("base", "main"),
              "state": "OPEN", "author": author(), "via": "rest"}}
        state["created"].append(pr)
        state["existing_prs"].append(pr)
        save()
        print(json.dumps({{"number": number, "html_url": pr["url"]}}))
        sys.exit(0)
    if "/pulls" in joined:
        print(json.dumps(state["existing_prs"]))
        sys.exit(0)
    print(json.dumps({{"default_branch": state["default_branch"]}}))
    sys.exit(0)
sys.stderr.write("fake gh: unsupported call %r\n" % (argv,))
sys.exit(1)
'''

_RECORDING_WRAPPER = r'''#!{python}
import json, os, sys
tokens = {{k: os.environ[k] for k in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN") if k in os.environ}}
with open(os.environ["GH_FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({{"tool": "{tool}", "argv": sys.argv[1:], "tokens": tokens, "cwd": os.getcwd()}}) + "\n")
{body}
'''

_GIT_BODY = '''os.execv({real_git!r}, [{real_git!r}] + sys.argv[1:])'''
_SSH_BODY = '''if sys.argv[1:2] == ["-G"]:
    host = sys.argv[2]
    mapping = json.loads(os.environ.get("GH_FAKE_SSH_HOSTS", "{}"))
    print("hostname " + mapping.get(host, host))
    sys.exit(0)
sys.stderr.write("fake ssh: unsupported\\n")
sys.exit(255)'''


def _run(args: list[str], cwd: Path, env: dict[str, str] | None = None) -> str:
    done = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, check=True)
    return done.stdout


class World:
    """A workspace repo, its bare origin, the fake tools and the recorded call log."""

    def __init__(self, root: Path, *, origin_url: str = "https://github.com/octo/demo.git",
                 ssh_hosts: dict[str, str] | None = None):
        self.root = root
        self.bin = root / "bin"
        self.bin.mkdir()
        self.bare = root / "origin.git"
        self.workspace = root / "workspace"
        self.state_path = root / "gh_state.json"
        self.log_path = root / "calls.jsonl"
        self.log_path.write_text("")
        self.home = root / "home"
        (self.home / ".ssh").mkdir(parents=True)
        self.ssh_hosts = ssh_hosts or {}
        self.origin_url = origin_url
        self.set_state()
        real_git = shutil.which("git")
        assert real_git, "the harness needs a real git on PATH"
        self._tool("gh", _FAKE_GH.format(python=sys.executable))
        self._tool("git", _RECORDING_WRAPPER.format(python=sys.executable, tool="git",
                                                    body=_GIT_BODY.format(real_git=real_git)))
        self._tool("ssh", _RECORDING_WRAPPER.format(python=sys.executable, tool="ssh", body=_SSH_BODY))
        if ssh_hosts:
            lines = "".join(f"Host {a}\n  HostName {h}\n" for a, h in ssh_hosts.items())
            (self.home / ".ssh" / "config").write_text(lines)
        self._git_setup(real_git)

    def _tool(self, name: str, text: str) -> None:
        path = self.bin / name
        path.write_text(text)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)

    def _git_setup(self, real_git: str) -> None:
        env = {**os.environ, "HOME": str(self.home), "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        _run([real_git, "init", "--bare", "-b", "main", str(self.bare)], self.root, env)
        self.workspace.mkdir()
        _run([real_git, "init", "-b", "main"], self.workspace, env)
        (self.workspace / "README.md").write_text("demo\n")
        _run([real_git, "add", "README.md"], self.workspace, env)
        _run([real_git, "commit", "-m", "init"], self.workspace, env)
        _run([real_git, "remote", "add", "origin", self.origin_url], self.workspace, env)
        _run([real_git, "config", f"url.{self.bare}.pushInsteadOf", self.origin_url], self.workspace, env)
        _run([real_git, "config", f"url.{self.bare}.insteadOf", self.origin_url], self.workspace, env)
        _run([real_git, "push", "origin", "main"], self.workspace, env)
        _run([real_git, "checkout", "-b", BRANCH], self.workspace, env)
        (self.workspace / "feature.txt").write_text("feature\n")
        _run([real_git, "add", "feature.txt"], self.workspace, env)
        _run([real_git, "commit", "-m", "feat: demo"], self.workspace, env)
        self.real_git = real_git
        self.git_env = env

    # ----- state -------------------------------------------------------------------------
    def set_state(self, **overrides: Any) -> None:
        state: dict[str, Any] = {
            "hosts": {"github.com": {"logged_in": [OTHER, ACCOUNT], "active": OTHER}},
            "switch_noop": False, "status_exit": 0, "status_no_active": False,
            "existing_prs": [], "default_branch": "main", "emu_block": False, "created": [],
        }
        if self.state_path.exists():
            state.update(json.loads(self.state_path.read_text()))
        state.update(overrides)
        self.state_path.write_text(json.dumps(state))

    def state(self) -> dict[str, Any]:
        return json.loads(self.state_path.read_text())

    def write_install_config(self, content: Any, *, relpath: str = ".leafcutter/derived_skills_config.json") -> Path:
        path = self.workspace / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return path

    def name_account(self, account: Any = ACCOUNT, repository: Any = None) -> Path:
        block: dict[str, Any] = {"account": account}
        if repository is not None:
            block["repository"] = repository
        return self.write_install_config({"github_delivery": block})

    def checkout(self, branch: str) -> None:
        _run([self.real_git, "checkout", branch], self.workspace, self.git_env)

    def write_body(self) -> Path:
        path = self.root / "body.md"
        path.write_text("Body written by the caller.\n")
        return path

    # ----- observation ---------------------------------------------------------------------
    def calls(self) -> list[dict[str, Any]]:
        rows = [json.loads(line) for line in self.log_path.read_text().splitlines() if line.strip()]
        for row in rows:
            row["kind"] = classify(row)
        return rows

    def kinds(self) -> list[str]:
        return [c["kind"] for c in self.calls() if c["kind"] != "other"]

    def origin_refs(self) -> str:
        return subprocess.run([self.real_git, "--git-dir", str(self.bare), "for-each-ref"],
                              capture_output=True, text=True, check=False).stdout

    def break_origin(self) -> None:
        shutil.move(str(self.bare), str(self.bare) + ".gone")

    # ----- running the step ------------------------------------------------------------------
    def env(self, extra: dict[str, str] | None = None, *, tokens: dict[str, str] | None = None) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in TOKEN_VARS}
        env.update({"PATH": f"{self.bin}{os.pathsep}{env.get('PATH', '')}", "HOME": str(self.home),
                    "GH_FAKE_STATE": str(self.state_path), "GH_FAKE_LOG": str(self.log_path),
                    "GH_FAKE_SSH_HOSTS": json.dumps(self.ssh_hosts), "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})
        env.update(tokens or {})
        env.update(extra or {})
        return env

    def argv(self, script: Path = STEP_SCRIPT, *, title: str = "feat: demo", extra: list[str] | None = None,
             workspace: Path | None = None) -> list[str]:
        return [sys.executable, str(script), "--workspace", str(workspace or self.workspace),
                "--title", title, "--body-file", str(self.write_body()), *(extra or [])]

    def run(self, *, script: Path = STEP_SCRIPT, env: dict[str, str] | None = None,
            extra: list[str] | None = None, cwd: Path | None = None, argv: list[str] | None = None,
            workspace: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(argv or self.argv(script, extra=extra, workspace=workspace),
                              cwd=cwd or self.workspace, env=env or self.env(), capture_output=True,
                              text=True, check=False, timeout=60, stdin=subprocess.DEVNULL)


def classify(call: dict[str, Any]) -> str:
    argv = call["argv"]
    if call["tool"] == "git":
        return "push" if argv[:1] == ["push"] else "other"
    if call["tool"] != "gh":
        return "other"
    if argv[:2] == ["auth", "switch"]:
        return "switch"
    if argv[:2] == ["auth", "status"]:
        return "status"
    if argv[:2] == ["auth", "login"]:
        return "login"
    if argv[:2] == ["pr", "list"]:
        return "list"
    if argv[:2] == ["pr", "create"]:
        return "create"
    if argv[:2] == ["repo", "view"]:
        return "repo_view"
    if argv[:1] == ["api"]:
        return "api"
    return "other"


def _loads_or_none(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def answer_of(result: subprocess.CompletedProcess) -> dict[str, Any]:
    """The one JSON object on stdout; an assertion (never a collection error) when there is none."""
    text = result.stdout
    assert text.strip(), (f"step printed nothing on stdout (exit {result.returncode}); "
                          f"stderr: {result.stderr[-400:]!r}")
    parsed = _loads_or_none(text)
    assert parsed is not None, f"stdout is not one JSON object; stdout={text[:300]!r}"
    assert isinstance(parsed, dict), f"stdout JSON is not an object: {parsed!r}"
    return parsed


def run_answer(world: World, **kwargs: Any) -> dict[str, Any]:
    return answer_of(world.run(**kwargs))


def assert_nothing_left(world: World, refs_before: str) -> None:
    """No push, no review look-up or creation, refs of the bare origin unchanged."""
    kinds = world.kinds()
    assert "push" not in kinds, kinds
    for kind in REVIEW_CALLS:
        assert kind not in kinds, (kind, kinds)
    assert world.origin_refs() == refs_before


def load_step_module():
    """Load the real step module in-process (cold, by path); an assertion when it does not exist."""
    import importlib.util

    assert STEP_SCRIPT.exists(), "templates/scripts/open_pr.py must exist"
    scripts_dir = str(STEP_SCRIPT.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    spec = importlib.util.spec_from_file_location("open_pr_under_test", STEP_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(getattr(module, "main", None)), "open_pr.py must expose main(argv)"
    return module


def copy_step_layout(dest: Path, contract: dict[str, Any] | None = None) -> Path:
    """A private deployed-style copy: dest/scripts (all template scripts) and dest/config (contract)."""
    shutil.copytree(REPO_ROOT / "templates" / "scripts", dest / "scripts")
    (dest / "config").mkdir()
    assert STEP_CONFIG.exists(), "config/open_pr_step.json must exist (the step's contract file)"
    data = json.loads(STEP_CONFIG.read_text())
    data.update(contract or {})
    (dest / "config" / "open_pr_step.json").write_text(json.dumps(data))
    if STEP_SCHEMA.exists():
        shutil.copy(STEP_SCHEMA, dest / "config" / "open_pr_step.schema.json")
    return dest / "scripts" / "open_pr.py"
