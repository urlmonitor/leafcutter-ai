"""DK-900b-6-i: the file search proposes the files a requirement's work will change.

Every check enters through a real subprocess (the search command, or a tiny driver that
calls propose()), so a missing or wrong search fails by assertion, not by import error.
Sibling ids follow the prefix rule '(.+?-\\d+[a-z]+)': AB-100b and AB-100b-1 are siblings.
A word in over 40 % of the files is ignored, so every repository here holds enough others.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

# covers: DK-900b-6-i

ROOT = Path(__file__).resolve().parents[5]
MODULE = "kernel.graphs.build_run.file_choice.search"
TARGET = "AB-100b"
SIBLING = "AB-100b-1"

DRIVER = (
    "import json, socket, sys\n"
    "class _boom(socket.socket):\n"
    "    def __init__(self, *a, **k):\n"
    "        raise RuntimeError('network used')\n"
    "socket.socket = _boom\n"
    "from kernel.graphs.build_run.file_choice.search import propose\n"
    "print(json.dumps(propose(sys.argv[1], sys.argv[2], rev='HEAD', limit=40)))\n"
)


def _base_files() -> dict[str, str]:
    files = {
        "pkg/widget.py": "from pkg.helper import assist\n\ndef render_widget():\n    return assist()\n",
        "pkg/helper.py": "def assist():\n    return 1\n",
        "pkg/uses.py": "from pkg.widget import render_widget\n\nvalue = render_widget()\n",
        "pkg/other.py": "def keep():\n    return 'unrelated'\n",
        "pkg/named.py": "def zzz():\n    return 'zilch'\n",
        "pkg/words.py": "# zebrafish_marker lives here\n",
        "tests/test_widget.py": "from pkg.widget import render_widget\n",
        "changelogs/x.md": "render_widget changed\n",
    }
    files.update(_others(12))
    return files


def _others(count: int, text: str = "") -> dict[str, str]:
    """Files no requirement here is about; text goes into each of them."""
    return {f"rest/fill{i}.py": f"{text}def fill_{i}():\n    return {i}\n" for i in range(count)}


def _record(ac_id, criteria="Then nothing special happens", it_requirements=(), declared=None):
    record = {
        "id": ac_id, "title": "A thing", "level": "L2", "readiness": "approved",
        "work_status": "open", "component": "x", "criteria": criteria,
        "it_requirements": list(it_requirements),
    }
    if declared is not None:
        record["declared_files"] = [{"path": p, "state": "existing"} for p in declared]
    return record


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True, text=True)
    return done.stdout


def _make_repo(tmp_path: Path, name: str, files: dict[str, str], records: list[dict]) -> Path:
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    for rel, text in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    for rec in records:
        target = repo / "docs" / "acceptance-criteria" / "c" / f"{rec['id']}.yaml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(yaml.safe_dump(rec, sort_keys=True), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "base")
    return repo


def _change(repo: Path, files: dict[str, str], record: dict | None) -> None:
    """Commit new contents for the files, and for one record when given."""
    if record is not None:
        name = f"docs/acceptance-criteria/c/{record['id']}.yaml"
        files = {**files, name: yaml.safe_dump(record, sort_keys=True)}
    for rel, text in files.items():
        (repo / rel).write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "change")


def _env(hashseed: str | None = None) -> dict[str, str]:
    env = {**os.environ, "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    if hashseed is not None:
        env["PYTHONHASHSEED"] = hashseed
    return env


def _cli(repo: Path, ac_id: str, hashseed: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", MODULE, "--workspace", str(repo), "--ac-id", ac_id],
        cwd=ROOT, env=_env(hashseed), capture_output=True, text=True)


def _paths(repo: Path, ac_id: str = TARGET) -> list[str]:
    done = _cli(repo, ac_id)
    assert done.returncode == 0, "the search command exited non-zero"
    return [entry["path"] for entry in json.loads(done.stdout)]


def test_proposals_are_existing_files_with_a_reason_and_need_no_network(tmp_path):
    # covers: DK-900b-6-i
    # angle: criterion
    files = _base_files()
    records = [
        _record(SIBLING, declared=["pkg/other.py"]),
        _record(TARGET, criteria="Then render_widget is shown"),
    ]
    repo = _make_repo(tmp_path, "r", files, records)
    (repo / "pkg" / "untracked.py").write_text("# render_widget untracked\n", encoding="utf-8")
    tracked = set(_git(repo, "ls-tree", "-r", "--name-only", "HEAD").split())

    done = subprocess.run([sys.executable, "-c", DRIVER, str(repo), TARGET],
                          cwd=ROOT, env=_env(), capture_output=True, text=True)
    assert done.returncode == 0, "propose() failed with the network switched off"
    proposals = json.loads(done.stdout)

    assert proposals, "a requirement naming render_widget must get proposals"
    assert len(proposals) <= 40
    for entry in proposals:
        assert set(entry) == {"path", "reason"}
        assert entry["path"] in tracked
        assert isinstance(entry["reason"], str) and entry["reason"].strip()
    assert "pkg/untracked.py" not in [e["path"] for e in proposals]
    assert proposals[0]["path"] == "pkg/widget.py", "the best match comes first"

    many = {f"pkg/many{i}.py": f"def render_widget_{i}():\n    return 'render_widget'\n" for i in range(60)}
    big = _make_repo(tmp_path, "big", {**files, **many, **_others(120)}, records)
    done = subprocess.run([sys.executable, "-c", DRIVER, str(big), TARGET],
                          cwd=ROOT, env=_env(), capture_output=True, text=True)
    assert done.returncode == 0, "propose() failed on the large repository"
    assert len(json.loads(done.stdout)) == 40


def test_each_of_the_four_signals_finds_its_file(tmp_path):
    # covers: DK-900b-6-i
    # angle: criterion
    files = _base_files()

    word = _make_repo(tmp_path, "word", files,
                      [_record(TARGET, criteria="Then zebrafish_marker is shown")])
    assert "pkg/words.py" in _paths(word), "the word search must find pkg/words.py"

    # the words of the named paths are in most files, so the word search ignores them
    common = _others(30, "# pkg widget helper uses named\n")
    named = _make_repo(tmp_path, "named", {**files, **common},
                       [_record(TARGET, it_requirements=["Change pkg/named.py to do more"])])
    assert "pkg/named.py" in _paths(named), "a path named in the requirement must be proposed"

    around = _make_repo(tmp_path, "around", {**files, **common},
                        [_record(TARGET, it_requirements=["Change pkg/widget.py to do more"])])
    found = _paths(around)
    assert "pkg/uses.py" in found, "a file importing the named path must be proposed"
    assert "pkg/helper.py" in found, "a file imported by the named path must be proposed"
    assert not [path for path in found if path.startswith("rest/")], "words alone found files"

    sibling = _make_repo(tmp_path, "sibling", files,
                         [_record(SIBLING, declared=["pkg/other.py"]), _record(TARGET)])
    assert _paths(sibling) == ["pkg/other.py"], "a sibling requirement's file must be proposed"

    control = _make_repo(tmp_path, "control", files, [_record(TARGET)])
    assert _paths(control) == [], "without a signal nothing is proposed"


def test_files_changed_with_a_sibling_record_are_found(tmp_path):
    # covers: DK-900b-6-i
    # angle: criterion
    # over 40 files, so the first commit itself says nothing about the sibling
    repo = _make_repo(tmp_path, "r", {**_base_files(), **_others(45)},
                      [_record(SIBLING), _record(TARGET)])
    _change(repo, {"pkg/named.py": "def zzz():\n    return 'more'\n"},
            _record(SIBLING, criteria="Then it was built"))
    _change(repo, {f"rest/fill{i}.py": "x = 1\n" for i in range(12)}
            | {f"rest/new{i}.py": "x = 1\n" for i in range(29)},
            _record(SIBLING, criteria="Then a sweep changed 41 other files"))
    _change(repo, {"pkg/words.py": "x = 1\n"}, None)

    assert _paths(repo) == ["pkg/named.py"]


def test_imports_are_followed_the_way_this_repository_writes_them(tmp_path):
    # covers: DK-900b-6-i
    # angle: boundary
    files = {
        **_others(30, "# tools runner shared web view app\n"),
        "tools/runner.py": "import shared_part\n\nfrom . import (\n    first,  # one\n    second,\n)\n",
        "tools/shared_part.py": "A = 1\n", "tools/first.py": "B = 1\n", "tools/second.py": "C = 1\n",
        "web/app.ts": "import { v } from './view';\n", "web/view.tsx": "export const v = 1;\n",
    }
    repo = _make_repo(tmp_path, "r", files, [
        _record(TARGET, it_requirements=["Change tools/runner.py", "Change web/app.ts"])])

    assert set(_paths(repo)) == {
        "tools/runner.py", "tools/shared_part.py", "tools/first.py", "tools/second.py",
        "web/app.ts", "web/view.tsx"}


def test_declared_files_are_a_hint_only(tmp_path):
    # covers: DK-900b-6-i
    # angle: boundary
    files = _base_files()
    files["pkg/widget.py"] = ("def render_widget():\n    return render_widget\n"
                              "# render_widget render_widget render_widget\n")
    files["pkg/other.py"] = "# one mention of render_widget\n" + "x = 1\n" * 40
    criteria = "Then render_widget is shown"

    plain = _make_repo(tmp_path, "plain", files, [_record(TARGET, criteria=criteria)])
    without = _paths(plain)
    assert "pkg/other.py" in without, "the control file must be found by its word"

    hinted = _make_repo(
        tmp_path, "hinted", files,
        [_record(TARGET, criteria=criteria, declared=["pkg/other.py", "pkg/ghost.py"])])
    with_hint = _paths(hinted)
    assert with_hint.index("pkg/other.py") < without.index("pkg/other.py"), "declared file must rank higher"
    assert "pkg/widget.py" in with_hint, "declared_files must not limit the proposals"
    assert len(with_hint) > 1
    assert "pkg/ghost.py" not in with_hint, "a declared path that does not exist is not proposed"

    bare = _record(TARGET, criteria=criteria)
    assert "declared_files" not in bare
    assert _paths(plain), "a requirement without declared_files is searched all the same"


def test_tests_records_and_changelogs_are_never_proposed(tmp_path):
    # covers: DK-900b-6-i
    # angle: failure
    files = {**_base_files(), **_others(60)}
    code = ["kernel/memory/store.py", "kernel/knowledge_base.py"]
    for rel in code:
        files[rel] = "# render_widget\n"
    excluded = [
        "tests/test_widget.py", "unit_tests/test_widget2.py", "pkg/test_thing.py",
        "web/widget.test.ts", "web/__tests__/w.ts", "changelogs/x.md", "changelogs/y.md",
        "docs/product-truth/p.json", "tickets/t.md", "INDEX.md", "docs/INDEX.md",
        "index.json", "pkg/index.yaml", "docs/known-issues.md", "memory/m.md",
    ]
    for rel in excluded:
        files[rel] = "render_widget render_widget render_widget\n"
    records = [_record(TARGET, criteria="Then render_widget is shown", declared=excluded + ["pkg/widget.py"])]
    records[0]["it_requirements"] = ["Change " + p for p in excluded]
    repo = _make_repo(tmp_path, "r", files, records)

    proposed = _paths(repo)

    assert "pkg/widget.py" in proposed, "the control file must still be proposed"
    assert set(code) <= set(proposed), "code about memory or knowledge is no generated file"
    leaked = [p for p in proposed if p in excluded or p.startswith("docs/acceptance-criteria/")]
    assert leaked == []


def test_the_same_commit_gives_the_same_list(tmp_path):
    # covers: DK-900b-6-i
    # angle: boundary
    files = {**_base_files(), **_others(60)}
    for i in range(25):
        files[f"pkg/tie{i}.py"] = "# render_widget tie\n"
    repo = _make_repo(tmp_path, "r", files, [_record(TARGET, criteria="Then render_widget is shown")])

    first = _cli(repo, TARGET, hashseed="1")
    second = _cli(repo, TARGET, hashseed="2")

    assert first.returncode == 0 and second.returncode == 0, "the search command exited non-zero"
    assert len(json.loads(first.stdout)) >= 20, "many equal scores must be listed"
    assert json.loads(first.stdout) == json.loads(second.stdout)


def test_the_search_is_reachable_from_its_command(tmp_path):
    # covers: DK-900b-6-i
    # angle: reachability
    repo = _make_repo(tmp_path, "r", _base_files(),
                      [_record(SIBLING, declared=["pkg/other.py"]),
                       _record(TARGET, criteria="Then render_widget is shown")])

    done = _cli(repo, TARGET)

    assert done.returncode == 0, "the search command exited non-zero"
    listed = json.loads(done.stdout)
    assert isinstance(listed, list) and listed
    assert "pkg/widget.py" in [e["path"] for e in listed]
    called = subprocess.run([sys.executable, "-c", DRIVER, str(repo), TARGET],
                            cwd=ROOT, env=_env(), capture_output=True, text=True)
    assert listed == json.loads(called.stdout), "the command prints the list of propose()"

    unknown = _cli(repo, "AB-999z")
    assert unknown.returncode == 2, "an unknown requirement is no empty list"
