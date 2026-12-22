"""
MODULE: unit_tests/scripts/open_pr/review/_bo4500c_4_support.py
GOAL: Fixtures for the BO-4500c-4 (-i .. -vi) and BO-4500c-1-ii tests of the shared review step
    templates/scripts/open_pr.py. Replaces the fake ``gh`` of _bo4500c_support with one that also
    stores the title and body each created review received (read from the file at call time),
    models merged / forked / unlisted reviews, a creation that fails, a race and listing lag, and
    can lie about a push through a ``git`` wrapper. Nothing here is production code.

Extra state keys of the rich fake gh (JSON, GH_FAKE_STATE; all optional):
    list_error        "pr list" prints this on stderr and exits 1
    list_raw          "pr list" prints this text verbatim and exits 0
    ignore_state      "pr list" does not filter by --state (a service that lists merged reviews too)
    reverse_list      "pr list" prints its rows in reverse order
    list_base         {"<number>": base} the listing shows that base for that review
    unlisted          reviews created in this run are never listed
    lag               number of listings after a creation that still hide the created review
    close_from_list   from this many "pr list" calls on, every review is CLOSED
    create_error      "pr create" fails with this text (the text is printed on stderr)
    race_pr           review that appears in the repository when "pr create" fails
    rest_error        "api -X POST .../pulls" fails with this text
    created_number    number given to the next created review
    create_reply_url  text "pr create" prints instead of the created review's address
    break_remote      after a creation, the branch is deleted from the bare origin at this path
Each created review keeps its title and body (the body read from the --body-file / ``-F body=@file``).
Each gh call is logged with ``marked_env`` (env variables holding the marker text) and ``stdin_len``.
"""

from __future__ import annotations

import stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_support as S  # noqa: E402

AWKWARD_BODY = ("Fix the `open_pr` step\nrun $(whoami) now\nsay \"hello\" twice\nEOF\n"
                "line five\nline six\n")
AWKWARD_TITLE = 'Fix `parse` for "quoted" names'
EMU_TEXT = "Unauthorized: As an Enterprise Managed User, you cannot access this content (createPullRequest)"
MARKER = "$(whoami)"

_RICH_GH = r'''#!{python}
import json, os, subprocess, sys
state_path = os.environ["GH_FAKE_STATE"]
state = json.load(open(state_path))
argv = sys.argv[1:]
tokens = {k: os.environ[k] for k in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN") if k in os.environ}
marked = [k for k, v in os.environ.items() if "$(whoami)" in v]
with open(os.environ["GH_FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({"tool": "gh", "argv": argv, "tokens": tokens, "cwd": os.getcwd(),
                         "marked_env": marked, "stdin_len": len(sys.stdin.read())}) + "\n")

def save():
    json.dump(state, open(state_path, "w"))

def opt(names):
    for i, a in enumerate(argv):
        if a in names and i + 1 < len(argv):
            return argv[i + 1]
    return None

def read_file(path):
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return fh.read()

def fail(text):
    save()
    sys.stderr.write(text if text.endswith("\n") else text + "\n")
    sys.exit(1)

def new_review(head, base, title, body, via):
    number = state.get("created_number") or 100 + len(state["created"])
    state["created_number"] = None
    pr = {"number": number, "url": "https://github.com/octo/demo/pull/%d" % number, "headRefName": head,
          "baseRefName": base, "state": "OPEN", "title": title, "body": body, "via": via}
    state["created"].append(pr)
    state["existing_prs"].append(pr)
    return pr

if argv[:2] == ["auth", "status"]:
    for host, info in state["hosts"].items():
        print(host)
        for name in info["logged_in"]:
            print("  \u2713 Logged in to %s account %s (keyring)" % (host, name))
            print("  - Active account: %s" % ("true" if name == info["active"] else "false"))
    sys.exit(0)
if argv[:2] == ["pr", "list"]:
    state["list_calls"] = state.get("list_calls", 0) + 1
    if state.get("close_from_list") and state["list_calls"] >= state["close_from_list"]:
        for p in state["existing_prs"]:
            p["state"] = "CLOSED"
    if state.get("list_error"):
        fail(state["list_error"])
    if "list_raw" in state:
        save()
        sys.stdout.write(state["list_raw"])
        sys.exit(0)
    if "list_seq" in state:
        seq = state["list_seq"]
        save()
        print(json.dumps(seq[min(state["list_calls"], len(seq)) - 1]))
        sys.exit(0)
    head, want = opt(("--head", "-H")), opt(("--state", "-s"))
    rows = [p for p in state["existing_prs"] if (head is None or p["headRefName"] == head)
            and (state.get("ignore_state") or want in (None, "all") or p["state"].lower() == want)]
    made = {p["number"] for p in state["created"]}
    if state.get("unlisted") or (state.get("lag", 0) > 0 and any(r["number"] in made for r in rows)):
        if not state.get("unlisted"):
            state["lag"] -= 1
        rows = [r for r in rows if r["number"] not in made]
    rows = [dict(r, baseRefName=state.get("list_base", {}).get(str(r["number"]), r["baseRefName"])) for r in rows]
    if state.get("reverse_list"):
        rows.reverse()
    save()
    print(json.dumps(rows))
    sys.exit(0)
if argv[:2] == ["pr", "create"]:
    if state.get("emu_block"):
        fail("GraphQL: " + %(emu)r)
    if state.get("create_error"):
        if state.get("race_pr"):
            state["existing_prs"].append(state["race_pr"])
        fail(state["create_error"])
    body_path = opt(("--body-file", "-F"))
    pr = new_review(opt(("--head", "-H")), opt(("--base", "-B")) or "main", opt(("--title", "-t")),
                    read_file(body_path) if body_path else None, "cli")
    if state.get("break_remote"):
        subprocess.run(["git", "--git-dir", state["break_remote"], "update-ref", "-d", "refs/heads/" + pr["headRefName"]],
                       check=True)
    save()
    print(state.get("create_reply_url") or pr["url"])
    sys.exit(0)
if argv[:1] == ["api"] and "POST" in argv and "/pulls" in " ".join(argv):
    if state.get("rest_error"):
        fail(state["rest_error"])
    fields = {}
    for i, a in enumerate(argv):
        if a in ("-f", "-F") and i + 1 < len(argv) and "=" in argv[i + 1]:
            k, v = argv[i + 1].split("=", 1)
            fields[k] = read_file(v[1:]) if a == "-F" and v.startswith("@") else v
    pr = new_review(fields.get("head"), fields.get("base", "main"), fields.get("title"), fields.get("body"), "rest")
    save()
    print(json.dumps({"number": pr["number"], "html_url": pr["url"]}))
    sys.exit(0)
if argv[:2] == ["repo", "view"]:
    print(json.dumps({"defaultBranchRef": {"name": state["default_branch"]}}))
    sys.exit(0)
sys.stderr.write("fake gh: unsupported call %%r\n" %% (argv,))
sys.exit(1)
'''

_LYING_GIT = '''#!{python}
import json, os, sys
tokens = {{}}
with open(os.environ["GH_FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({{"tool": "git", "argv": sys.argv[1:], "tokens": tokens, "cwd": os.getcwd()}}) + "\\n")
if sys.argv[1:2] == ["push"]:
    sys.exit(0)
os.execv({real_git!r}, [{real_git!r}] + sys.argv[1:])
'''


def listed(number: int, head: str = "feature/bo-9999-demo", base: str = "main") -> dict:
    """One open, same-repository review as gh pr list prints it (for the list_seq state)."""
    return {"number": number, "url": f"https://github.com/octo/demo/pull/{number}", "headRefName": head,
            "baseRefName": base, "state": "OPEN", "isCrossRepository": False}


def install_rich_gh(world: S.World) -> S.World:
    """Replace the world's fake gh by the rich one (state file, call log and PATH are unchanged)."""
    text = _RICH_GH.replace("{python}", sys.executable).replace("%(emu)r", repr(EMU_TEXT)).replace("%%", "%")
    path = world.bin / "gh"
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return world


def install_lying_git(world: S.World) -> None:
    """A git whose push exits 0 and sends nothing; everything else is the real git (and recorded)."""
    path = world.bin / "git"
    path.write_text(_LYING_GIT.format(python=sys.executable, real_git=world.real_git))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def rich_world(tmp_path: Path, name: str = "w", *, default: str = "main", **state) -> S.World:
    """Workspace on the feature branch (two commits ahead), the rich fake gh, extra *state* applied."""
    world = install_rich_gh(T.make_world(tmp_path, name, default=default))
    if state:
        world.set_state(**state)
    return world


def origin_world(tmp_path: Path, origin_url: str, name: str = "o", ssh_hosts: dict | None = None,
                 **state) -> S.World:
    """Like rich_world, with the workspace's origin named by *origin_url* (rewritten to the bare repository)."""
    root = tmp_path / name
    root.mkdir()
    world = S.World(root, origin_url=origin_url, ssh_hosts=ssh_hosts)
    T.commit(world, "second.txt")
    world.set_state(default_branch="main", **state)
    return install_rich_gh(world)


def argv_for(world: S.World, *, title: str | None = "feat: demo", title_file: Path | None = None,
             body: Path | str | None = "default", base: str | None = None) -> list[str]:
    """The step's command line; None omits an option, body "default" is the harness's own body file."""
    argv = [sys.executable, str(S.STEP_SCRIPT), "--workspace", str(world.workspace)]
    if title is not None:
        argv += ["--title", title]
    if title_file is not None:
        argv += ["--title-file", str(title_file)]
    if body == "default":
        body = world.write_body()
    if body is not None:
        argv += ["--body-file", str(body)]
    return argv + (["--base", base] if base else [])


def write(path: Path, text: str) -> Path:
    """Write *text* exactly (no newline translation)."""
    path.write_bytes(text.encode("utf-8"))
    return path


def published(world: S.World) -> dict:
    """The one review the step created, with the title and body the repository stored."""
    created = world.state()["created"]
    assert len(created) == 1, created
    return created[0]


def fields_of(argv: list[str]) -> dict[str, str]:
    """The ``-f``/``-F`` key=value fields of a gh api call."""
    return dict(argv[i + 1].split("=", 1) for i, a in enumerate(argv) if a in ("-f", "-F") and "=" in argv[i + 1])


def rest_posts(world: S.World) -> list[list[str]]:
    """Every gh api call that creates a review."""
    return [a for a in T.gh_calls(world, "api") if "POST" in a]


def fast_script(tmp_path: Path, name: str = "fast", **contract) -> Path:
    """A private deployed-style copy of the step whose contract carries *contract* overrides."""
    root = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=tmp_path))
    return S.copy_step_layout(root, {"confirmation_interval_seconds": 0.01, **contract})


def forget_reviews(world: S.World) -> S.World:
    """The repository holds no review and none was created: the next run opens one again (same world)."""
    world.set_state(existing_prs=[], created=[])
    return world
