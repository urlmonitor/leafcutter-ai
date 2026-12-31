"""
MODULE: unit_tests/reference/test_bo4500c_1_iv_shared_review_step_reference.py
GOAL: BO-4500c-1-iv - docs/reference/shared-review-step.md agrees with the step it describes: its
    inputs are the options the built step's parser accepts, its answer keys and reason codes are the
    ones in config/open_pr_step.json (each code under its own family), each status names what it
    fills and what a caller does next, and its four example answers have the key set and the
    filled-key pattern of answers captured from the built step.
BUSINESS CONTEXT: The page and the contract file change independently; a drift must make a test
    name the stale entry. Every checker is shown to discriminate on a damaged copy.
ARCHITECTURE: Pure checkers over the page text and the contract JSON; the options come from the real
    parser (open_pr._parse), the example answers from running the real step as a subprocess against
    the fake gh / bare origin harness of unit_tests/scripts/open_pr.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PAGE = _REPO_ROOT / "docs" / "reference" / "shared-review-step.md"
_OPEN_PR_TESTS = _REPO_ROOT / "unit_tests" / "scripts" / "open_pr"
for _sub in ("", "review", "contract"):
    sys.path.insert(0, str(_OPEN_PR_TESTS / _sub) if _sub else str(_OPEN_PR_TESTS))

import _bo4500c_1_support as C  # noqa: E402
import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_support as S  # noqa: E402

CONTRACT = json.loads(S.STEP_CONFIG.read_text(encoding="utf-8"))
# What a caller does next, per status class (the criterion's wording); the keys and codes are never listed here.
NEXT_MOVE = {"opened": "continue", "reused": "continue", "refused": "stop and fix",
             "failed": "decide whether to call again"}
_CELL_KEY = re.compile(r"`([a-z_]+)`")


def section(text: str, heading: str) -> str:
    """The body under the markdown heading line that starts with *heading*, up to the next heading or rule."""
    start = re.search(rf"^(#+) {re.escape(heading)}[^\n]*\n", text, re.MULTILINE)
    assert start, f"page has no section {heading!r}"
    level = len(start.group(1))  # a section ends at a heading of its own level or a higher one, or a rule
    end = re.search(rf"^#{{1,{level}}} |^---$", text[start.end():], re.MULTILINE)
    return text[start.end():][: end.start() if end else None]


def rows(body: str) -> list[list[str]]:
    """The cells of every table row of *body* (header and divider rows excluded)."""
    out = []
    for line in body.splitlines():
        if line.startswith("|") and not re.match(r"^\|[\s|:-]+\|$", line):
            out.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return out[1:]


def parser_options() -> set[str]:
    """The options the built step's parser accepts, read from the Namespace its real _parse() returns."""
    step = S.load_step_module()
    return {"--" + name.replace("_", "-") for name in vars(step._parse([]))}


def input_problems(text: str, options: set[str]) -> list[str]:
    """Options missing from the page's Inputs table, named options the parser lacks, missing path / advice."""
    table = rows(section(text, "Inputs"))
    named = {}
    for cells in table:
        option = re.match(r"`(--[a-z-]+)", cells[0])
        if option:
            named[option.group(1)] = cells[-1]
    problems = [f"{opt}: not listed on the page" for opt in sorted(options - set(named))]
    problems += [f"{opt}: named on the page but the parser does not accept it" for opt in sorted(set(named) - options)]
    problems += [f"{opt}: no purpose given" for opt, purpose in named.items() if len(purpose.split()) < 3]
    if "scripts/open_pr.py" not in text:
        problems.append("the deployed path scripts/open_pr.py is not stated")
    if not re.search(r"--title-file.{0,200}quote", text, re.DOTALL):
        problems.append("no advice to use --title-file and quote paths")
    return problems


def key_problems(text: str, contract: dict) -> list[str]:
    """Answer keys the page's key table lacks or invents; statuses without filled keys or next move."""
    listed = {re.sub(r"[`]", "", cells[0]) for cells in rows(section(text, "Answer Keys"))}
    keys = set(contract["answer_keys"])
    problems = [f"answer key {k}: not on the page" for k in sorted(keys - listed)]
    problems += [f"answer key {k}: on the page but not in the contract" for k in sorted(listed - keys)]
    statuses = {re.sub(r"[`]", "", cells[0]): cells for cells in rows(section(text, "Statuses"))}
    for status in contract["statuses"]:
        cells = statuses.get(status)
        if cells is None:
            problems.append(f"status {status}: no row in the Statuses table")
            continue
        filled = set(_CELL_KEY.findall(re.split(r"\bstay\b", cells[2])[0])) & keys  # keys named before "stay null"
        if "status" not in filled or len(filled) < 4:
            problems.append(f"status {status}: its filled-keys cell names too few answer keys: {sorted(filled)}")
        if NEXT_MOVE[status] not in cells[3].lower():
            problems.append(f"status {status}: next move does not say '{NEXT_MOVE[status]}'")
    return problems


def code_problems(text: str, contract: dict) -> list[str]:
    """Reason codes missing under their family, listed under another family, or not in the contract."""
    problems, listed = [], {}
    for family in contract["reason_codes"]:
        listed[family] = {c for cells in rows(section(text, family)) for c in _CELL_KEY.findall(cells[0])}
    for family, codes in contract["reason_codes"].items():
        problems += [f"{code}: not listed under {family}" for code in codes if code not in listed[family]]
        for other, found in listed.items():
            problems += [f"{code}: listed under {other} but the contract puts it in {family}"
                         for code in found if other != family and code in codes]
        problems += [f"{code}: listed under {family} but not in the contract" for code in sorted(listed[family])
                     if not any(code in c for c in contract["reason_codes"].values())]
    return problems


def page_examples(text: str) -> dict[str, dict]:
    """The JSON example under each status heading of Example Answers, parsed."""
    body = section(text, "Example Answers")
    found = {}
    for status in CONTRACT["statuses"]:
        block = re.search(rf"^### {status}\n.*?```json\n(.*?)```", body, re.DOTALL | re.MULTILINE)
        assert block, f"no example for {status}"
        found[status] = json.loads(block.group(1))
    return found


def filled(answer: dict) -> set[str]:
    """The keys an answer fills (non-null)."""
    return {k for k, v in answer.items() if v is not None}


def example_problems(examples: dict[str, dict], real: dict[str, dict]) -> list[str]:
    """Examples whose status, key set or filled-key pattern differs from the answer captured for it."""
    problems = []
    for status, answer in real.items():
        shown = examples.get(status)
        if shown is None:
            problems.append(f"{status}: no example")
        elif shown.get("status") != status:
            problems.append(f"{status}: the example's status is {shown.get('status')}")
        elif set(shown) != set(answer):
            problems.append(f"{status}: keys differ by {sorted(set(shown) ^ set(answer))}")
        elif filled(shown) != filled(answer):
            problems.append(f"{status}: filled keys differ by {sorted(filled(shown) ^ filled(answer))}")
    return problems


def capture(tmp_path: Path) -> dict[str, dict]:
    """One answer per status from the real step (subprocess, fake gh, bare origin)."""
    opened = C.rich(tmp_path, "opened")
    reused = C.rich(tmp_path, "reused", existing_prs=[T.review(42)])
    refused = C.rich(tmp_path, "refused")
    refused.checkout("main")
    failed = C.rich(tmp_path, "failed")
    return {"opened": S.answer_of(opened.run()), "reused": S.answer_of(reused.run()),
            "refused": S.answer_of(refused.run()), "failed": S.answer_of(failed.run(env=C.env_without_gh(failed)))}


def test_page_lists_every_input_the_real_parser_accepts():
    # covers: BO-4500c-1-iv
    # angle: criterion
    # catches: a page that omits an option the parser accepts, names one it does not, or gives no purpose.
    text = PAGE.read_text(encoding="utf-8")
    options = parser_options()
    assert options == {"--workspace", "--title", "--title-file", "--body-file", "--base", "--expect-head"}, options
    assert input_problems(text, options) == []
    renamed = text.replace("| `--base BRANCH` |", "| `--basis BRANCH` |")
    assert any("--base:" in p and "not listed" in p for p in input_problems(renamed, options))
    invented = text.replace("| `--base BRANCH` |", "| `--fill X` | string | No | Fill the title in. |\n| `--base BRANCH` |")
    assert any("--fill" in p and "parser does not accept" in p for p in input_problems(invented, options))
    assert any("--extra" in p for p in input_problems(text, options | {"--extra"}))  # a new parser option must be listed


def test_page_key_list_equals_answer_keys_and_names_what_each_status_fills():
    # covers: BO-4500c-1-iv
    # angle: criterion
    # catches: a page whose key list lags the contract's answer_keys, or a status without filled keys / next move.
    text = PAGE.read_text(encoding="utf-8")
    assert key_problems(text, CONTRACT) == []
    added = copy.deepcopy(CONTRACT)
    added["answer_keys"]["example_added"] = None
    assert any("example_added" in p for p in key_problems(text, added))
    no_move = text.replace("Stop and fix the request", "Look at it")
    assert any("refused" in p and "stop and fix" in p for p in key_problems(no_move, CONTRACT))
    assert any("reused" in p for p in key_problems(text.replace("| `reused` |", "| `reuse` |"), CONTRACT))


def test_page_lists_every_reason_code_under_its_own_family():
    # covers: BO-4500c-1-iv
    # angle: criterion
    # catches: a code added or moved in the contract file that the page does not follow.
    text = PAGE.read_text(encoding="utf-8")
    assert code_problems(text, CONTRACT) == []
    added = copy.deepcopy(CONTRACT)
    added["reason_codes"]["step"].append("step_example_added")
    assert any("step_example_added" in p for p in code_problems(text, added))
    moved = copy.deepcopy(CONTRACT)
    moved["reason_codes"]["policy"].remove("policy_unknown_option")
    moved["reason_codes"]["step"].append("policy_unknown_option")
    assert any("policy_unknown_option" in p for p in code_problems(text, moved))
    dropped = text.replace("| `step_timed_out` |", "| `step_timed_oops` |")
    assert any("step_timed_out" in p for p in code_problems(dropped, CONTRACT))


def test_page_examples_match_answers_captured_from_the_built_step(tmp_path):
    # covers: BO-4500c-1-iv
    # angle: reachability
    # catches: an example that is hand-typed or stale: a key missing, extra, or filled differently from the real answer.
    real = capture(tmp_path)
    assert {s: a["status"] for s, a in real.items()} == {s: s for s in CONTRACT["statuses"]}
    for answer in real.values():
        assert set(answer) == set(CONTRACT["answer_keys"])
    examples = page_examples(PAGE.read_text(encoding="utf-8"))
    assert example_problems(examples, real) == []
    short = copy.deepcopy(examples)
    del short["opened"]["path_used"]
    assert any("path_used" in p for p in example_problems(short, real))
    shifted = copy.deepcopy(examples)
    shifted["reused"]["path_used"] = "cli"
    assert any("path_used" in p for p in example_problems(shifted, real))
