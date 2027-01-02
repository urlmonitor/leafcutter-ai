"""BO-3500e-3: a page that passed can be committed, and the index write survives a kill."""

# criterion id: BO-3500e-3
from __future__ import annotations

from datetime import date
import importlib
import json
import shutil
from types import SimpleNamespace

import pytest

from kernel.graphs.build_run.pages import gate
from kernel.graphs.workspace_steps import tree
from kernel.standalone_agent.families import build_authors
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _page_support as pages
from unit_tests.build_orchestration._workspace_maker_fixtures import link_checkout

pytestmark = pytest.mark.shared_layout_reader

CODE = _answers.SOURCE_PATH
REGISTRY = "docs/components.json"
BASE = {pages.HOME: "# Docs\n\n[badge](how-to/x.md)\n", CODE: "x = 1\n", pages.INDEX: "# Index\n",
        REGISTRY: json.dumps({"components": {"shop": {}, "badge": {}}})}
BODY = pages.GOOD.removeprefix(pages.front())
#: Looks like a cloud key, is none; put together here so that no scanner reads one in this file.
KEY_LIKE = "AKIA" + "IOSFODNN7ABCDEFG"


@pytest.mark.parametrize("page, said", [
    (BODY, "Missing YAML frontmatter"),
    (pages.front(title="Read: the badge") + BODY, "Missing YAML frontmatter"),
    (pages.front(description=None) + BODY, "description"),
    (pages.front(description='" "') + BODY, "description"),
    (pages.front(title=None) + BODY, "'title'"),
    (pages.front(components=None) + BODY, "'components'"),
    (pages.front(components="\n  - no_such_part") + BODY, "Unknown component 'no_such_part'"),
    (pages.front(type="guide") + BODY, "unknown doc type: guide"),
    (pages.front(status="published") + BODY, "Invalid status 'published'"),
    (pages.front(created=None) + BODY, "'created'"),
    (pages.front(related_docs="\n  - docs/gone.md") + BODY, "docs/gone.md"),
    (pages.front(related_code="\n  - scripts/gone.py") + BODY, "scripts/gone.py"),
    (pages.GOOD + "\nOne more line.\n" * 160, "limit: 300"),
    (pages.GOOD + "".join(f"\n## Part {at}\n\nWords.\n" for at in range(26)), "limit: 25"),
    (pages.GOOD + f'\n    api_key = "{KEY_LIKE}"\n', "AWS_KEY"),
    (pages.front(created="2026-02-30") + BODY, "frontmatter of docs/how-to/x.md is not valid"),
    (pages.front(created="2026-02-30 ---") + BODY, "frontmatter of docs/how-to/x.md is not valid"),
    (pages.front(type="[how-to]") + BODY, "frontmatter of docs/how-to/x.md is not valid"),
    (pages.front(components="\n  - shop: badge") + BODY, "is not valid"),
    (pages.front(related_docs=f"\n  - {pages.HOME}", related_code=f"\n  - {CODE}") + BODY, "")])
def test_what_the_commit_checks_refuse_the_page_check_refuses(tmp_path, page, said):
    # covers: BO-3500e-3
    # angle: seam
    root = pages.make_repository(tmp_path / "repo", BASE)
    sup._put(root / pages.PAGE, page)
    before = sup.git(root, "status", "--porcelain", "-uall")

    code, answer = pages.run_check(root)

    if said:
        assert code == 1 and any(said in reason for reason in answer["reasons"]), answer
        assert KEY_LIKE not in json.dumps(answer)
        assert sup.git(root, "status", "--porcelain", "-uall") == before, "nothing is staged"
    else:
        assert (code, answer["reasons"]) == (0, [])


LEAKS = [
    pages.GOOD + f"\n[KEY] {KEY_LIKE}\n",
    pages.front(status=KEY_LIKE) + BODY,
    pages.front(components=f"\n  - {KEY_LIKE}") + BODY,
    pages.GOOD + f"\n[a](gone.md?k={KEY_LIKE})\n"]


@pytest.mark.parametrize("page", LEAKS, ids=["line", "status", "component", "link"])
def test_a_secret_in_the_page_is_named_and_never_quoted(tmp_path, page):
    # covers: BO-3500e-3
    # angle: security
    root = pages.make_repository(tmp_path / "repo", {**BASE, pages.HOME: "# Docs\n"})
    sup._put(root / pages.PAGE, page)
    line = next(at for at, text in enumerate(page.splitlines(), 1) if KEY_LIKE in text)

    code, answer = pages.run_check(root)

    assert (code, answer) == (1, {"passed": False, "reasons": [
        f"the commit check check_secrets refuses {pages.PAGE}: AWS_KEY in line {line}"]})


@pytest.mark.parametrize("page", LEAKS, ids=["line", "status", "component", "link"])
def test_the_run_keeps_a_secret_only_in_the_draft(install, tmp_path, monkeypatch, page):
    # covers: BO-3500e-3
    # angle: security
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch, {pages.PAGE: page})

    outcome = sup.start(project)

    assert outcome.status == "waiting_human", pages.failure(project)
    assert "AWS_KEY in line" in project.calls[1]["goal"]
    assert KEY_LIKE not in json.dumps(project.calls, default=str)
    kept = project.store().run_dir(sup.RUN_ID)
    holds = sorted(file.relative_to(kept).as_posix() for file in kept.rglob("*")
                   if file.is_file() and KEY_LIKE.encode() in file.read_bytes())
    assert holds == [f"drafts/implement/attempt-{at}/{pages.PAGE}.draft" for at in (1, 2)]


@pytest.mark.parametrize("extra, said", [
    ("\nOne more line.\n" * 160, "limit: 300"), (f"\n{KEY_LIKE}\n", "AWS_KEY"), ("", "")])
def test_a_page_with_a_name_git_quotes_is_checked_too(tmp_path, monkeypatch, extra, said):
    # covers: BO-3500e-3
    # angle: boundary
    page = "docs/how-to/\u00fcber.md"
    root = pages.make_repository(tmp_path / "repo", {
        **BASE, pages.HOME: "# Docs\n\n[badge](how-to/\u00fcber.md)\n"})
    sup._put(root / page, pages.GOOD + extra)
    for name, value in (("COUNT", "1"), ("KEY_0", "core.quotepath"), ("VALUE_0", "true")):
        monkeypatch.setenv(f"GIT_CONFIG_{name}", value)

    code, answer = pages.run_check(root, page=page)

    assert code == (1 if said else 0), answer
    assert said in " ".join(answer["reasons"])


def test_the_git_settings_of_the_caller_stay(tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: seam
    root = pages.make_repository(tmp_path / "repo", BASE)
    sup._put(root / pages.PAGE, pages.GOOD)
    monkeypatch.syspath_prepend(str(pages.CHECK.parent))
    check = importlib.import_module("page_check")
    for name, value in (("COUNT", "1"), ("KEY_0", "user.nickname"), ("VALUE_0", "caller")):
        monkeypatch.setenv(f"GIT_CONFIG_{name}", value)
    with check._staged(root, "HEAD", pages.PAGE) as env:
        for name, value in (("user.nickname", "caller"), ("core.quotepath", "false")):
            assert check._git(root, "config", name, env=env).decode().strip() == value


def test_a_name_the_commit_checks_cannot_read_is_not_checked(tmp_path):
    # covers: BO-3500e-3
    # angle: failure
    root = pages.make_repository(tmp_path / "repo", BASE)
    for more in ((), ("--before-start",)):
        code, answer = pages.run_check(root, *more, page='docs/how-to/a"b.md')
        assert (code, answer["reasons"]) == (2, []) and "name" in answer["error"]


@pytest.mark.parametrize("linked", [False, True], ids=["clone", "linked worktree"])
def test_a_refused_page_leaves_nothing_in_the_repository(tmp_path, linked):
    # covers: BO-3500e-3
    # angle: boundary
    main = root = pages.make_repository(tmp_path / "repo", BASE)
    sup.git(root, "config", "core.splitIndex", "true")
    if linked:
        root = tmp_path / "linked"
        link_checkout(main, ["-q", "-b", "other", str(root)])
    sup._put(root / pages.PAGE, LEAKS[0])

    def held():
        return sorted(str(file) for file in (main / ".git").rglob("*") if file.is_file())

    before = held()
    assert pages.run_check(root)[0] == 1
    assert held() == before


def test_a_record_with_an_impossible_date_names_no_page(tmp_path):
    # covers: BO-3500e-3
    # angle: failure
    root = pages.make_repository(tmp_path / "repo", {
        **BASE, pages.HOME: "# Docs\n", "docs/acceptance-criteria/ui/AB-1a.yaml":
        "id: AB-1a\ncreated: 2026-02-30\ndoc_links:\n- path: docs/how-to/x.md\n"})
    sup._put(root / pages.PAGE, pages.GOOD)
    code, answer = pages.run_check(root)
    assert code == 1 and "a person maintains" in answer["reasons"][0]


def test_a_page_that_was_too_long_before_may_shrink_but_not_grow(tmp_path):
    # covers: BO-3500e-3
    # angle: boundary
    long = pages.GOOD + "\nOne more line.\n" * 160
    root = pages.make_repository(tmp_path / "repo", {**BASE, pages.PAGE: long})
    sup._put(root / pages.PAGE, long + "\nAnd one more.\n")
    assert pages.run_check(root)[0] == 1
    sup._put(root / pages.PAGE, long.removesuffix("\nOne more line.\n"))
    assert pages.run_check(root) == (0, {"passed": True, "reasons": []})


CHECKS = ("check_secrets.py", "check_doc_frontmatter.py", "check_doc_length.py")


@pytest.mark.parametrize("breakage", ["", *CHECKS])
def test_without_the_commit_checks_the_page_is_not_checked(tmp_path, monkeypatch, breakage):
    # covers: BO-3500e-3
    # angle: failure
    copy = tmp_path / "install" / "scripts"
    source = pages.REPOSITORY / "scripts"
    copy.mkdir(parents=True)
    shutil.copytree(source / "build_orchestration", copy / "build_orchestration")
    shutil.copy(source / "generate_doc_index.py", copy)
    for name in CHECKS if breakage else ():
        sup._put(copy / "commit_guardian" / name,
                 "raise RuntimeError('broken')\n" if name == breakage else "")
    monkeypatch.setattr(pages, "CHECK", copy / "build_orchestration" / "page_check.py")
    root = pages.make_repository(tmp_path / "repo", BASE)
    sup._put(root / pages.PAGE, pages.GOOD)

    code, answer = pages.run_check(root)

    assert (code, answer["passed"], answer["reasons"]) == (2, False, [])
    assert (breakage or ", ".join(CHECKS[1:])) in answer["error"]
    if not breakage:
        assert pages.run_check(root, "--before-start")[0] == 2


@pytest.mark.parametrize("fault, said", [
    ({"description": None}, "description"), ({"created": "2026-02-30"}, "is not valid")])
def test_a_faulty_frontmatter_goes_back_to_the_author(
        install, tmp_path, monkeypatch, fault, said):
    # covers: BO-3500e-3
    # angle: seam
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch, {pages.PAGE: pages.front(**fault) + BODY},
                      {pages.PAGE: pages.GOOD})
    assert sup.start(project).status == "waiting_host", pages.failure(project)
    assert [call["role"] for call in project.calls] == [
        "how-to-author", "how-to-author", "pr-reviewer"]
    assert said in project.calls[1]["goal"]


def test_the_author_is_told_the_frontmatter_and_its_values(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: criterion
    project = pages.make_page_project(install, tmp_path, files={REGISTRY: BASE[REGISTRY]})
    author = pages.answer_with(project, monkeypatch)
    assert sup.start(project).status == "waiting_host", pages.failure(project)
    frame, evidence = build_authors.prompt(author.cases[0], SimpleNamespace(goal="g"), {})
    assert json.loads(evidence)["page_facts"] == {
        "today": date.today().isoformat(), "component_ids": ["badge", "shop"]}
    for name in ("description", *pages.FRONT, "related_docs", "300 lines"):
        assert name in frame.partition("Output schema:")[0], name


class Killed(BaseException):
    """Ends a drive the way a killed process does: nothing gets to record a failure."""


def _killing(*_args, **_more):
    raise Killed


def test_a_run_killed_after_the_index_was_written_goes_on(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: failure
    # must_catch: the index is written directly and adopted afterwards
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch)
    index = project.workspace / pages.INDEX
    before = tree.read_bytes(index)

    def killed(real):
        def changing(*args, **kwargs):
            if tree.read_bytes(index) != before:
                raise Killed
            done = real(*args, **kwargs)
            if tree.read_bytes(index) != before:
                raise Killed
            return done
        return changing

    with monkeypatch.context() as patch:
        for owner, name in ((tree, "write_bytes"), (tree.Ledger, "write"), (tree.Ledger, "adopt")):
            patch.setattr(owner, name, killed(getattr(owner, name)))
        with pytest.raises(Killed):
            sup.start(project)
    assert tree.read_bytes(index) != before and project.record().status.value == "running"
    paid = len(project.calls)

    outcome = sup.graph().continue_build_run(sup.RUN_ID, install_root=project.install)

    assert outcome.status == "waiting_host", pages.failure(project)
    assert [call["role"] for call in project.calls][paid:] == ["pr-reviewer"]
    assert pages.INDEX in sup.git(project.workspace, "log", "--name-only", "--format=")
    assert sup.git(project.workspace, "status", "--porcelain") == ""


@pytest.mark.parametrize("path, code", [
    (pages.PAGE, "run_files_changed"), ("docs/how-to/mine.md", "foreign_changes")])
def test_the_page_check_starts_only_on_the_runs_own_files(
        install, tmp_path, monkeypatch, path, code):
    # covers: BO-3500e-3
    # angle: failure
    # must_catch: the page check runs without comparing the workspace with the ledger
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch)
    with monkeypatch.context() as patch:
        patch.setattr(gate, "page_answer", _killing)
        with pytest.raises(Killed):
            sup.start(project)
    file = project.workspace / path
    sup._put(file, pages.GOOD + "\nA person's line.\n")
    asked: list[str] = []
    monkeypatch.setattr(gate, "page_answer", lambda *_args, **_more: asked.append(path))

    outcome = sup.graph().continue_build_run(sup.RUN_ID, install_root=project.install)

    failure = pages.failure(project)
    assert (outcome.status, failure.node, failure.code) == ("failed", "green_gate", code)
    assert asked == [] and path in failure.remedy
    assert "A person's line." in file.read_text(encoding="utf-8")
