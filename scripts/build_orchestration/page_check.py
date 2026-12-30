"""
MODULE: scripts/build_orchestration/page_check.py
GOAL: Decide whether a build's how-to or reference page may go on: it changed, it says something,
    its relative links resolve, the commit checks on pages take it and a page or requirement a
    person maintains links to it. When it may, regenerate the documentation index.
BUSINESS CONTEXT: BO-3500e-3 (ADR-086 amendment 1). A page has no tests; this check stands where a
    code build has its green gate. What the page says is judged by the reviewer, not here.
ARCHITECTURE: ``--page P --root W --base HEAD [--index FILE] [--before-start]`` prints one object
    ``{passed, reasons}``. Exit 0 passed, 1 failed, 2 could not check (with ``error``); the last one
    never counts as passed. The text rules are in _page_text. What links to the page is read from
    the base commit, so nothing the build wrote counts. The index comes from
    generate_doc_index.generate_index beside this folder and is written only when the page passed.
    The commit checks are the installed commit_guardian scripts themselves, run on a git index of
    their own, so a page that passed here is not refused after the review was paid.
    ``--before-start`` asks only what is known before the page is written. Anchors in links are
    not checked.
"""

# criterion: BO-3500e-3
from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import posixpath
import re
import subprocess
import sys
import tempfile
from urllib.parse import quote

import yaml

import _page_text as text_rules

logger = logging.getLogger(__name__)

INDEX = "docs/INDEX.md"
AC_ROOT = "docs/acceptance-criteria/"
#: Pages a script writes or collects; a link in one of them is no link a person maintains.
_GENERATED = (INDEX, "docs/roadmap.md")
_GENERATED_FOLDERS = ("docs/agents/cards/", "changelogs/")
_GUIDES = ("docs/how-to/documentation/write-how-to.md",
           "docs/how-to/documentation/write-reference.md")
_GIT_SECONDS = 300
_SECRETS = "check_secrets.py"
#: What reading YAML raises; an impossible date is a ValueError.
_NO_YAML = (yaml.YAMLError, ValueError, RecursionError)
#: The other commit checks that can refuse a page, with where each says why.
_COMMIT_CHECKS = {
    "check_doc_frontmatter.py": re.compile(
        r"VIOLATION: [^\n]*\n(.*?)\n\s*FIX: Add or correct", re.DOTALL),
    "check_doc_length.py": re.compile(r"(\d+ (?:lines|sections) \(limit: \d+\)[^\n]*)"),
}


class CannotCheck(Exception):
    """The check could not be made, which is never a pass."""


def _git(root: Path, *args: str, stdin: bytes | None = None, ok: tuple[int, ...] = (0,),
         env: dict[str, str] | None = None) -> bytes:
    """Return the output of one git command.

    Raises:
        CannotCheck: If git does not run or ends with an exit code that is not expected.
    """
    try:
        done = subprocess.run(["git", "-C", str(root), *args], input=stdin or b"",
                              capture_output=True, timeout=_GIT_SECONDS, check=False, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("git %s did not run: %s", args[0], exc)
        raise CannotCheck(f"git {args[0]} did not run: {exc}") from exc
    if done.returncode not in ok:
        said = done.stderr.decode("utf-8", errors="replace").strip()[-400:]
        raise CannotCheck(f"git {args[0]} failed: {said}")
    return done.stdout


def _names(out: bytes) -> list[str]:
    """The entries of a NUL-separated git listing."""
    return [name for name in out.decode("utf-8", errors="replace").split("\0") if name]


def _at_base(root: Path, base: str, paths: list[str]) -> dict[str, str]:
    """The texts of the files at the base commit; one that is not there is left out."""
    if not paths:
        return {}
    asked = "".join(f"{base}:{path}\n" for path in paths).encode("utf-8")
    out, found, at = _git(root, "cat-file", "--batch", stdin=asked), {}, 0
    for path in paths:
        end = out.index(b"\n", at)
        head = out[at:end].rsplit(b" ", 2)
        at = end + 1
        if head[-1] == b"missing" or not head[-1].isdigit():
            continue
        size = int(head[-1])
        if head[-2] == b"blob":
            found[path] = out[at:at + size].decode("utf-8", errors="replace")
        at += size + 1
    return found


def _files(root: Path) -> set[str]:
    """Every file of the working tree that git tracks or would add, and every folder of one."""
    listed = _names(_git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
    files = {name for name in listed if (root / name).exists()} | {INDEX}
    folders = {parent.as_posix() for name in files for parent in Path(name).parents}
    return files | folders


def _maintained(path: str, text: str) -> bool:
    """Whether a person maintains this page: it is not generated and not in a dot folder."""
    if path in _GENERATED or path.startswith(_GENERATED_FOLDERS):
        return False
    if any(part.startswith(".") for part in path.split("/")):
        return False
    return not text_rules.says_generated(text)


def _requirement_names(text: str, path: str, page: str) -> bool:
    """Whether an active requirement record names the page in its doc_links."""
    try:
        record = yaml.safe_load(text)
    except _NO_YAML as exc:
        logger.warning("cannot read %s: %s", path, exc)
        return False
    if not isinstance(record, dict) or record.get("status", "active") != "active":
        return False
    links = record.get("doc_links")
    named = [link.get("path") if isinstance(link, dict) else link
             for link in (links if isinstance(links, list) else [])]
    return any(isinstance(name, str) and name.partition("#")[0] == page for name in named)


def _is_linked(root: Path, base: str, page: str) -> bool:
    """Whether a maintained page or an active requirement of the base commit links to the page."""
    name = posixpath.basename(page)
    wanted = [part for spelled in sorted({name, quote(name)}) for part in ("-e", spelled)]
    out = _git(root, "grep", "-l", "-z", "-I", "-F", *wanted, base, "--", "*.md",
               f"{AC_ROOT}*.yaml", ok=(0, 1))
    holders = [found.removeprefix(f"{base}:") for found in _names(out)]
    for path, text in _at_base(root, base, [one for one in holders if one != page]).items():
        if path.endswith(".yaml"):
            if _requirement_names(text, path, page):
                return True
        elif _maintained(path, text) and any(
                text_rules.resolved(target, path) == page for target in text_rules.links(text)):
            return True
    return False


def _link_reasons(root: Path, base: str, page: str) -> list[str]:
    """Why the page cannot be found by a reader who starts at a page a person maintains."""
    if _is_linked(root, base, page):
        return []
    return [f"no page or requirement a person maintains links to {page} (a generated index does "
            "not count); link it from such a page or name it in a requirement's doc_links, and "
            "commit that first"]


def _commit_checks() -> Path:
    """The folder with the scripts of the commit checks: in this repository its templates, else beside
    this folder.

    Beside this folder this repository may hold a copy without what the scripts need.

    Raises:
        CannotCheck: If one of them is missing.
    """
    scripts = Path(__file__).resolve().parents[1]
    source = scripts.parent / "templates" / "scripts" / "commit_guardian"
    folder = source if source.is_dir() else scripts / "commit_guardian"
    missing = [name for name in (*_COMMIT_CHECKS, _SECRETS) if not (folder / name).is_file()]
    if missing:
        raise CannotCheck(f"the commit checks {', '.join(missing)} are missing in {folder}")
    return folder


def _refused_by(name: str, root: Path, page: str, env: dict[str, str]) -> list[str]:
    """What one commit check has against the page; empty when it takes it.

    Of the secrets check only its rules and line numbers are told: it prints the lines it found.

    Raises:
        CannotCheck: If the check does not run, or refuses without a reason it can be read from.
    """
    named = [page] if name == "check_doc_frontmatter.py" else []
    try:
        done = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(_commit_checks() / name), *named], cwd=root,
            env=env, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            errors="replace", timeout=_GIT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("%s did not run: %s", name, exc)
        raise CannotCheck(f"{name} did not run: {exc}") from exc
    if done.returncode == 0:
        return []
    if name == _SECRETS:
        place = re.escape(page).replace("/", r"[\\/]")
        found = re.findall(rf"(?m)^  \[([A-Z_]+)\] {place}:(\d+)$", done.stdout)
        said, output = "; ".join(f"{rule} in line {line}" for rule, line in found), done.stderr
    else:
        said = "; ".join(_COMMIT_CHECKS[name].findall(done.stdout))
        output = done.stderr or done.stdout
    if done.returncode != 1 or not said:
        raise CannotCheck(f"{name} gave no usable answer (exit {done.returncode}): "
                          f"{output.strip()[-400:]}")
    return [f"the commit check {Path(name).stem} refuses {page}: {' '.join(said.split())}"]


@contextmanager
def _staged(root: Path, base: str, page: str) -> Iterator[dict[str, str]]:
    """The environment in which git shows the page staged on the base commit.

    Index and new objects go to a folder of their own, so nothing stays in the repository. Names
    are listed unquoted: the commit checks take a quoted one for a file that is not there.
    """
    objects = _git(root, "rev-parse", "--path-format=absolute", "--git-path", "objects")
    known = json.dumps(Path(objects.decode("utf-8").strip()).as_posix(), ensure_ascii=False)
    before = os.environ.get("GIT_ALTERNATE_OBJECT_DIRECTORIES")
    count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    with tempfile.TemporaryDirectory() as folder:
        own = Path(folder) / "objects"
        own.mkdir()
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(folder) / "index"),
               "GIT_OBJECT_DIRECTORY": str(own),
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": os.pathsep.join(filter(None, (known, before))),
               "GIT_CONFIG_COUNT": str(count + 2)}
        for at, name in enumerate(("core.quotePath", "core.splitIndex"), count):
            env |= {f"GIT_CONFIG_KEY_{at}": name, f"GIT_CONFIG_VALUE_{at}": "false"}
        _git(root, "read-tree", base, env=env)
        _git(root, "update-index", "--add", "--", page, env=env)
        yield env


def _frontmatter_fault(text: str) -> str:
    """What is wrong with the frontmatter that its commit check does not say, or ''.

    The commit fills a missing description with a sentence made from the title. Unreadable values
    and lists where names belong make that check crash, which would be no answer to the author.
    """
    # The commit check ends the frontmatter at the next three dashes, wherever they are.
    ends = text.find("---", 3) if text.startswith("---") else -1
    for part in (text[3:ends] if ends > 0 else "", text_rules.frontmatter(text)):
        try:
            fields = yaml.safe_load(part)
        except yaml.YAMLError as exc:
            logger.warning("the frontmatter is no YAML: %s", exc)
            fields = None
        except _NO_YAML as exc:
            logger.warning("the frontmatter cannot be read: %s", exc)
            return f"is not valid: {exc}"
        fields = fields if isinstance(fields, dict) else {}
        parts = fields.get("components")
        for name, values in [(name, [fields.get(name)]) for name in ("type", "status")] + [
                ("components", parts if isinstance(parts, list) else [])]:
            if any(isinstance(value, (list, dict)) for value in values):
                return f"is not valid: {name} holds a list or mapping where a plain name belongs"
    said = fields.get("description")
    return "" if isinstance(said, str) and said.strip() else "has no description"


def _page_reasons(root: Path, base: str, page: str, env: dict[str, str]) -> list[str]:
    """Why the page itself does not pass; empty when it does. The reasons may quote the page."""
    try:
        now = (root / page).read_text(encoding="utf-8")
    except UnicodeError as exc:
        logger.warning("%s is not UTF-8: %s", page, exc)
        return [f"{page} is not UTF-8 text"]
    known = _at_base(root, base, [page, *(guide for guide in _GUIDES if guide != page)])
    before = known.pop(page, None)
    reasons = []
    if before is not None and text_rules.visible(before) == text_rules.visible(now):
        reasons.append(f"{page} was not changed (comments, page dates and blank lines do not count)")
    if not text_rules.has_content(now, list(known.values())):
        reasons.append(f"{page} holds only headings and template text")
    present = _files(root)
    broken = [target for target in text_rules.links(now)
              if text_rules.is_relative(target)
              and text_rules.resolved(target, page) not in present]
    if broken:
        reasons.append(f"relative links of {page} do not resolve: {', '.join(broken)}")
    fault = _frontmatter_fault(now)
    if fault:
        reasons.append(f"the frontmatter of {page} {fault}")
    for name in _COMMIT_CHECKS:
        if not (fault.startswith("is not valid") and name == "check_doc_frontmatter.py"):
            reasons += _refused_by(name, root, page, env)
    return reasons


def _index_text(root: Path) -> str:
    """The regenerated documentation index.

    Raises:
        CannotCheck: If the generator is missing or fails.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from generate_doc_index import generate_index

        return str(generate_index(root))
    except (ImportError, OSError, ValueError) as exc:
        logger.warning("the documentation index cannot be generated: %s", exc)
        raise CannotCheck(f"{INDEX} cannot be regenerated: {exc}") from exc


def _ignored(root: Path, page: str) -> list[str]:
    """Why the commit could not hold the page and the index: git ignores one of them."""
    asked = f"{page}\0{INDEX}\0".encode()
    out = _git(root, "check-ignore", "-z", "--stdin", stdin=asked, ok=(0, 1))
    return [f"git ignores {name}, so it could not be committed" for name in _names(out)]


def check(root: Path, base: str, page: str, *, before_start: bool = False) -> list[str]:
    """Return why the page does not pass; empty when it passes.

    Args:
        root: The top folder of the git work tree.
        base: The commit the change is read against.
        page: The page, relative to root.
        before_start: Ask only what is known before the page is written.

    Returns:
        list[str]: One sentence per condition that does not hold.

    Raises:
        CannotCheck: If git cannot answer or a commit check is missing or gives no answer.
    """
    _commit_checks()
    if re.search(r'["\\\x00-\x1f\x7f]', page):
        raise CannotCheck("the commit checks cannot read a page name with quotation marks, "
                          "backslashes or control characters")
    if before_start:
        return _ignored(root, page) + _link_reasons(root, base, page)
    if not (root / page).is_file():
        return [f"{page} does not exist", *_link_reasons(root, base, page)]
    with _staged(root, base, page) as env:
        # First and alone: every other reason may quote the text that holds the secret.
        return _refused_by(_SECRETS, root, page, env) or [
            *_page_reasons(root, base, page, env), *_link_reasons(root, base, page)]


def main(argv: list[str] | None = None) -> int:
    """Run the check and print its one JSON answer."""
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    parser = argparse.ArgumentParser(description="Check a built documentation page.")
    parser.add_argument("--page", required=True)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--base", default="HEAD")
    parser.add_argument("--index", type=Path, help="where to write the index (docs/INDEX.md)")
    parser.add_argument("--before-start", action="store_true")
    given = parser.parse_args(argv)
    root = given.root.resolve()
    try:
        base = _git(root, "rev-parse", "--verify", f"{given.base}^{{commit}}").decode().strip()
        reasons = check(root, base, given.page, before_start=given.before_start)
        passed = not reasons
        if passed:
            content = _index_text(root)
            if not given.before_start:
                target = given.index or root / INDEX
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8", newline="\n")
    except (CannotCheck, OSError) as exc:
        logger.warning("the page was not checked: %s", exc)
        print(json.dumps({"passed": False, "reasons": [], "error": str(exc)}))
        return 2
    print(json.dumps({"passed": passed, "reasons": reasons}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())


# DECISION HISTORY
# ================================================================================
# - 2026-12-30 [python-coder]: The page check of a build run. The index is written last and only
#   for a page that passed, so a refused page leaves nothing behind. (#BO-3500e-3)
# - 2026-12-30 [python-coder]: A page the commit refuses (frontmatter, length, secrets) passed here
#   and ended the run after the review. The commit's own scripts are run instead of a second copy
#   of their rules, so a project's settings for them count. (#BO-3500e-3)
# - 2026-12-30 [python-coder]: A page's secret reached the run record and the prompt through the
#   reasons; the secrets check now runs first and alone. (#BO-3500e-3)
