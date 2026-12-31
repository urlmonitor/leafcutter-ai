"""
MODULE: unit_tests/agents/test_bo4500c_5_v_pull_request_agent_runs_step.py
GOAL: BO-4500c-5-v -- the pull-request agent takes the dispatch, runs the shared review step
      (open_pr.py) once and relays its answer, and never halts for confirmation inside a
      route's dispatch. Test names are exactly those of the AC's test_spec.

Template-text tests are the proof for an LLM surface (the commit agent's precedent,
unit_tests/workflows/test_bo4500a_5_v_commit_agent_runs_step.py). Every check is a
*checker function over text*: each is first run on a known-good synthetic template and on
samples of each named wrong version (so a green result on the real template cannot be
vacuous), then run on the real template.

ROUTE-DISPATCH MARKER (the one stated fact that splits route from person, never a guess):
    Dispatched by a route: the route's own gate has been passed.
A dispatch that carries this exact line never stops for confirmation. A dispatch without it
is a person's direct call: show the draft, run the step only after a yes. plan-feature's
prompt (BO-4500c-5-i) and every other route must state this line verbatim.

RED BASELINE: every test is an assertion red against templates/agents/pull-request.md today
(it still holds the unconditional Confirmation Contract, git push, gh pr create and a
heredoc body, and never names open_pr.py).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = REPO_ROOT / "templates" / "agents" / "pull-request.md"

ROUTE_MARKER = "Dispatched by a route: the route's own gate has been passed."
STEP = re.compile(r"open_pr\.py")
_FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)

GOOD = """# Pull-request agent

The only way this agent delivers a branch for review is the shared step `.leafcutter/scripts/open_pr.py`. Never push, never create a review by hand.

## Dispatch kind

The dispatch states which kind it is. If the dispatch prompt contains the line `Dispatched by a route: the route's own gate has been passed.` the route has already gated this delivery: never stop to ask for confirmation, never wait for a yes, and run the step at once.
If the dispatch has no such line, a person invoked you directly (the interactive path).
Never guess the dispatch kind from context; only the stated line counts.

## Writing the files

When no description file arrives, draft the title and description following the PR writing standards of PROJECT_CONTEXT.md, write them to files outside the workspace's tracked tree (a temporary directory) and pass those files to the step.

## Interactive path

Show the draft title and description to the person first.
Run the step only after the person says yes.
If the reply is cancel, no, or ambiguous, do not run the step; stop.

## Running the step

Call the step once per dispatch with the workspace, title file and body file exactly as given (unchanged):

```bash
python3 .leafcutter/scripts/open_pr.py --workspace "<workspace>" --title-file "<title-file>" --body-file "<body-file>"
```

## Reply

Reply with one JSON object `{status, review_answer, earlier_answers}`. `review_answer` is the step's answer object exactly as printed, with no key added, removed or reworded. `status` is ok only when `review_answer.status` is opened or reused, and blocker otherwise. When the step printed nothing, `review_answer` is null and `status` is blocker. `earlier_answers` lists the verbatim answers of earlier step calls in this dispatch, in order.

## Conflict path

When `review_answer.reason_code` is `step_push_rejected`, run the conflict path at most once, then make exactly one fresh call of the step and put the earlier answer into `earlier_answers`. Never send the branch to the remote by hand.
"""


def template_text() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def fenced_blocks(text: str) -> list[str]:
    return _FENCE.findall(text)


def _variant(good: str, old: str, new: str) -> str:
    """GOOD with one substring changed; fails loudly when the edit did not change anything."""
    assert old in good, f"control edit target missing: {old!r}"
    return good.replace(old, new)


def _controls(checker, wrong_versions: dict[str, str]) -> None:
    """The checker passes GOOD and flags each named wrong version (no vacuous green)."""
    assert checker(GOOD) == [], f"detector control: known-good sample flagged: {checker(GOOD)}"
    for name, sample in wrong_versions.items():
        assert checker(sample), f"detector control: blind to wrong version: {name}"


# --- 1. one step call ---------------------------------------------------------------
def step_call_problems(text: str) -> list[str]:
    problems = []
    blocks = [b for b in fenced_blocks(text) if STEP.search(b)]
    if len(blocks) != 1:
        problems.append(f"{len(blocks)} fenced blocks run open_pr.py (need exactly 1)")
    for block in blocks[:1]:
        for flag in ("--workspace", "--title-file", "--body-file"):
            if not re.search(rf"{flag}\s+(?:\"[^\"]+\"|'[^']+')", block):
                problems.append(f"{flag} missing or its value not quoted")
        if re.search(r"--title(?![-\w])", block):
            problems.append("inline --title instead of --title-file")
        if re.search(r"open_pr\.py[^\n]*\s(?:-A|--all)\b", block):
            problems.append("sweep flag")
    if not re.search(r"(?is)(workspace|title|file)[^.]{0,160}(unchanged|as given)|(unchanged|as given)[^.]{0,160}(workspace|title|file)", text):
        problems.append("no instruction to pass the caller's values unchanged")
    if not re.search(r"(?i)\bonce\b", text):
        problems.append("no 'once per dispatch' instruction")
    return problems


def test_template_instructs_one_step_call_with_workspace_title_file_and_body_file():
    # covers: BO-4500c-5-v
    # angle: criterion
    """AC BO-4500c-5-v: exactly one fenced command runs open_pr.py with quoted --workspace,
    --title-file and --body-file, once per dispatch, values passed unchanged.

    RED TODAY: the template never names open_pr.py (it pushes and runs gh pr create itself).
    """
    _controls(step_call_problems, {
        "two step blocks": GOOD + "\n```bash\npython3 .leafcutter/scripts/open_pr.py --workspace \"w\" --title-file \"t\" --body-file \"b\"\n```\n",
        "inline --title": _variant(GOOD, '--title-file "<title-file>"', '--title "x"'),
        "unquoted workspace": _variant(GOOD, '--workspace "<workspace>"', "--workspace <workspace>"),
        "no body file": _variant(GOOD, ' --body-file "<body-file>"', ""),
    })
    assert step_call_problems(template_text()) == []


# --- 2. reply envelope ----------------------------------------------------------------
def envelope_problems(text: str) -> list[str]:
    problems = []
    for key in ("review_answer", "earlier_answers"):
        if key not in text:
            problems.append(f"{key} not named")
    if not re.search(r"(?is)\bstatus\b[^.]{0,40}\breview_answer\b", text) and "{status, review_answer" not in text:
        problems.append("envelope status/review_answer shape not stated")
    if not re.search(r"(?is)exactly as (?:the step )?printed", text):
        problems.append("not stated as exactly as printed")
    if not re.search(r"(?is)no key added,? removed,? or reworded|not (?:add|remove|reword)", text):
        problems.append("no 'no key added, removed or reworded'")
    if not re.search(r"(?is)review_answer\.status[^.]{0,60}opened[^.]{0,20}reused", text):
        problems.append("status ok rule (opened or reused) missing")
    if not re.search(r"(?is)printed nothing[^.]{0,80}review_answer[^.]{0,30}null[^.]{0,60}blocker", text):
        problems.append("null review_answer with blocker when nothing printed missing")
    return problems


def test_template_names_the_reply_envelope_that_relays_the_answer_verbatim():
    # covers: BO-4500c-5-v
    # angle: criterion
    """AC BO-4500c-5-v: the envelope names status, review_answer, earlier_answers; the answer
    is relayed exactly as printed; ok iff opened or reused; null + blocker on no output.

    RED TODAY: the template's reply is {status, pr_url, anomalies}; no review_answer.
    """
    _controls(envelope_problems, {
        "no earlier_answers": _variant(GOOD, "`earlier_answers` lists", "The list lists").replace("earlier_answers", "history"),
        "reworded answer": _variant(GOOD, "exactly as printed", "summarised"),
        "no null rule": _variant(GOOD, "`review_answer` is null", "`review_answer` is empty"),
        "wrong ok rule": _variant(GOOD, "opened or reused", "opened"),
    })
    assert envelope_problems(template_text()) == []


# --- 3. route dispatch never halts ----------------------------------------------------
_HALT = re.compile(r"(?i)until the user says yes|wait(?:s)? for (?:a |an |the person's |the user's )?(?:explicit )?(?:yes|confirmation)|Wait\. Only proceed|OK to push")
_CONDITION = re.compile(r"(?i)interactive|directly|a person|the person|no such line|does not state|marker|invoked by a person|route")


def _route_marker_problems(text: str) -> list[str]:
    if ROUTE_MARKER not in text:
        return ["the route-dispatch marker line is not named"]
    i = text.index(ROUTE_MARKER)
    window = text[max(0, i - 300): i + 600]
    if not re.search(r"(?i)(never|do not|does not|must not)\s+(stop|halt|ask|wait|pause)", window) or "confirm" not in window.lower():
        return ["the route branch does not say it never stops for confirmation"]
    return []


def confirmation_problems(text: str) -> list[str]:
    problems = _route_marker_problems(text)
    for para in re.split(r"\n\s*\n", text):
        if _HALT.search(para) and not _CONDITION.search(para):
            problems.append(f"unconditional confirmation halt: {para.strip()[:70]!r}")
    return problems + _dispatch_kind_sentence_problems(re.split(r"[.\n]", text))


def _dispatch_kind_sentence_problems(sentences: list[str]) -> list[str]:
    problems = []
    if not any(re.search(r"(?i)guess|infer", s) and "context" in s.lower() and re.search(r"(?i)never|do not|not\b", s) for s in sentences):
        problems.append("does not forbid guessing the dispatch kind from context")
    if any(re.search(r"(?i)looks like|seems|appears to be", s) and re.search(r"(?i)route|dispatch|supervisor", s) for s in sentences):
        problems.append("guesses the dispatch kind from how it looks")
    if not any(re.search(r"(?i)no such line|does not (?:state|contain|say)|absent", s) and re.search(r"(?i)person|interactive|directly", s) for s in sentences):
        problems.append("a dispatch without the marker is not stated to be a person's direct call")
    return problems


def test_template_has_no_confirmation_halt_inside_a_route_dispatch():
    # covers: BO-4500c-5-v
    # angle: discrimination
    # must_catch: revert the fix
    # must_catch: keep the unconditional Confirmation Contract halt
    # must_catch: guess the dispatch kind from context
    """AC BO-4500c-5-v: a dispatch that states the route's gate was passed never stops for
    confirmation; the split is a stated fact, not a guess from context; the unconditional
    Confirmation Contract (KI-BO-007's halt) is gone.

    Wrong versions caught (each proven on a sample first): the unconditional contract
    paragraph kept; the kind guessed from how the context looks; the route branch asking
    for confirmation; the old template (no marker at all).
    RED TODAY: the template's Confirmation Contract halts every dispatch.
    """
    old_contract = "**You must not run `git push` or `gh pr create` until the user says yes.**\n\nShow the proposed title and body. Wait."
    _controls(confirmation_problems, {
        "keep the unconditional Confirmation Contract": GOOD + "\n" + old_contract + "\n",
        "guess the dispatch kind from context": _variant(
            GOOD, "Never guess the dispatch kind from context; only the stated line counts.",
            "If the context looks like a route called you, skip confirmation."),
        "route branch still asks": _variant(
            GOOD, "never stop to ask for confirmation, never wait for a yes, and run the step at once",
            "stop and ask for confirmation first"),
        "revert the fix (old template)": old_contract,
    })
    assert confirmation_problems(template_text()) == []


# --- 4. no description file -> write files ---------------------------------------------
def write_files_problems(text: str) -> list[str]:
    problems = []
    m = re.search(r"(?is)\bno (?:description|body) file\b[^#]{0,500}", text)
    if not m:
        return ["no instruction for a dispatch without a description file"]
    para = m.group(0)
    for label, pat in (
        ("draft per project writing standards", r"(?i)standards|PROJECT_CONTEXT"),
        ("write title and description to files", r"(?is)(?=.*title)(?=.*description).*write[^.]{0,80}\bfiles?\b"),
        ("files outside the tracked tree", r"(?i)outside[^.]{0,60}(tracked|workspace|tree)|temporary|scratch|/tmp"),
        ("pass the files to the step", r"(?i)pass[^.]{0,60}(files?|step)"),
    ):
        if not re.search(pat, para):
            problems.append(f"missing: {label}")
    return problems


def test_template_writes_title_and_description_to_a_file_when_none_is_given():
    # covers: BO-4500c-5-v
    # angle: criterion
    """AC BO-4500c-5-v: with no description file the agent drafts per the project's PR writing
    standards, writes title and description to files outside the tracked tree and passes them.

    RED TODAY: the template never writes files; it pastes the body into a heredoc.
    """
    good = _variant(GOOD, "When no description file arrives", "When no description file arrives")
    assert write_files_problems(good) == [], "detector control: known-good sample flagged"
    for name, (old, new) in {
        "inline instead of files": ("write them to files outside the workspace's tracked tree (a temporary directory) and pass those files to the step", "put them on the command line"),
        "no standards": ("following the PR writing standards of PROJECT_CONTEXT.md, ", ""),
    }.items():
        assert write_files_problems(_variant(GOOD, old, new)), f"detector control: blind to {name}"
    assert write_files_problems(template_text()) == []


# --- 5. the person's yes gate -----------------------------------------------------------
def yes_gate_problems(text: str) -> list[str]:
    problems = []
    blocks = list(_FENCE.finditer(text))
    step = next((m for m in blocks if STEP.search(m.group(1))), None)
    if step is None:
        return ["no fenced step command to order the gate against"]
    show = re.search(r"(?i)show(?:s)? (?:the |it |him |her )?(?:proposed |draft )?(?:draft|title)|Proposed PR", text)
    yes = re.search(r"(?is)only after[^.\n]{0,80}\byes\b", text)
    if not show:
        problems.append("the draft is never shown")
    elif show.start() > step.start():
        problems.append("the step command comes before the draft is shown")
    if not yes:
        problems.append("no 'only after ... yes' condition")
    elif yes.start() > step.start():
        problems.append("the yes condition comes after the step command")
    if not re.search(r"(?is)(cancel|ambiguous|not yes|negative)[^.\n]{0,100}(do not run|not run|never run|stop)", text):
        problems.append("no refusal path: a not-yes reply does not stop the step")
    return problems


def test_template_keeps_the_persons_yes_gate_on_direct_invocation():
    # covers: BO-4500c-5-v
    # angle: discrimination
    # must_catch: drop the person's yes condition
    # must_catch: run the step before showing the draft
    # must_catch: the gate always allows
    """AC BO-4500c-5-v: on a direct call the draft is shown first and the step command appears
    only after a yes instruction, by position and wording.

    Wrong versions caught (each proven on a sample): no yes condition; the step block placed
    before the draft; a gate with no refusal path (always allows).
    RED TODAY: no step command exists in the template to be gated.
    """
    block_start = GOOD.index("```bash")
    block_end = GOOD.index("```\n", block_start + 7) + 4
    block = GOOD[block_start:block_end]
    interactive_at = GOOD.index("## Interactive path")
    step_first = GOOD[:block_start] + GOOD[block_end:]
    step_first = step_first[:interactive_at] + block + step_first[interactive_at:]
    _controls(yes_gate_problems, {
        "drop the yes condition": _variant(GOOD, "Run the step only after the person says yes.", "Run the step."),
        "step before the draft": step_first,
        "the gate always allows": _variant(GOOD, "If the reply is cancel, no, or ambiguous, do not run the step; stop.", ""),
    })
    assert yes_gate_problems(template_text()) == []


# --- 6. bounded conflict path, no hand push ---------------------------------------------
_GIT_PUSH = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?push\b")


def conflict_problems(text: str) -> list[str]:
    problems = []
    if "step_push_rejected" not in text:
        return ["step_push_rejected is never named"]
    window = text[text.index("step_push_rejected"): text.index("step_push_rejected") + 700]
    if not re.search(r"(?i)at most once", window):
        problems.append("conflict path not bounded to at most once")
    if not re.search(r"(?i)(exactly )?one fresh call", window):
        problems.append("no 'one fresh call of the step'")
    if "earlier_answers" not in window:
        problems.append("earlier answer not put into earlier_answers")
    if any(_GIT_PUSH.search(b) for b in fenced_blocks(text)):
        problems.append("a fenced block holds git push")
    return problems


def test_template_bounds_the_conflict_path_and_never_pushes_by_hand():
    # covers: BO-4500c-5-v
    # angle: criterion
    """AC BO-4500c-5-v: on step_push_rejected the conflict path runs at most once, then one
    fresh step call; the earlier answer goes into earlier_answers; no fenced git push.

    RED TODAY: the template retries "push and gh pr create" itself and has fenced git push.
    """
    _controls(conflict_problems, {
        "unbounded": _variant(GOOD, "at most once, ", ""),
        "no earlier answer kept": _variant(GOOD, " and put the earlier answer into `earlier_answers`", ""),
        "push block": GOOD + "\n```bash\ngit push -u origin <branch>\n```\n",
        "push by git -C": GOOD + "\n```bash\ngit -C /w push\n```\n",
    })
    assert conflict_problems(template_text()) == []


# --- 7. no recipe ----------------------------------------------------------------------
_EXCUSE = re.compile(r"(?i)\b(?:never|do not|don't|must not|does not)\s+(?:\w+\s+){0,6}$")
_STRICT = {  # no prohibition excuses these
    "gh auth switch": re.compile(r"\bgh\s+auth\s+(?:switch|login)\b"),
    "literal account name": re.compile(r"(?i)\b(?:urlmonitor|henzeh(?:_roche)?)\b|--user[ =]+[`'\"]?(?!<)[A-Za-z][\w-]*"),
    "heredoc description": re.compile(r"<<-?\s*['\"]?[A-Za-z_]+['\"]?"),
}
_EXCUSABLE = {  # a same-line prohibition ("never run `git push`") is not a recipe
    "git push": _GIT_PUSH,
    "gh pr create": re.compile(r"\bgh\s+pr\s+create\b"),
    "gh api pulls": re.compile(r"\bgh\s+api\b[^\n]*\bpulls\b|createPullRequest"),
}


def recipe_hits(text: str) -> list[str]:
    hits: list[str] = []
    for line in text.splitlines():
        for name, pat in _STRICT.items():
            if pat.search(line):
                hits.append(name)
        for name, pat in _EXCUSABLE.items():
            for m in pat.finditer(line):
                prefix = re.sub(r"[`'\"]", "", line[: m.start()])
                if not _EXCUSE.search(prefix):
                    hits.append(name)
    return sorted(set(hits))


def test_template_contains_no_switch_account_push_create_or_heredoc_recipe():
    # covers: BO-4500c-5-v
    # angle: discrimination
    # must_catch: revert the fix
    # must_catch: keep the heredoc description
    # must_catch: keep the review-creation command
    # must_catch: keep the push command
    """AC BO-4500c-5-v: no account switch, literal account name, push command, review-creation
    command or heredoc description remains, in blocks, backticks or quotes.

    The detector is proven first on each wrong version in several spellings, and on clean text
    (a step call, gh pr merge / view / list, and a same-line prohibition) it must not flag.
    RED TODAY: the template has git push, gh pr create and a heredoc body.
    """
    wrong = {
        "gh auth switch": ["```bash\ngh auth switch --user someone\n```", "run `gh auth switch` first"],
        "literal account name": ["the account is `urlmonitor`", 'use "henzeh_roche" here', "gh --user octocat"],
        "git push": ["```bash\ngit push -u origin b\n```", "then run `git push`", "then run 'git push'", 'then run "git -C /w push origin b"'],
        "gh pr create": ["```\ngh pr create --title t\n```", "call `gh pr create`", 'call "gh pr create"'],
        "gh api pulls": ["```\ngh api -X POST repos/o/r/pulls -f title=t\n```", "use `gh api repos/o/r/pulls`"],
        "heredoc description": ["gh x --body \"$(cat <<'EOF'\nbody\nEOF\n)\"", "```\ncat <<EOF > f\n```"],
    }
    for name, samples in wrong.items():
        for sample in samples:
            assert name in recipe_hits(sample), f"detector control: {name!r} missed in {sample!r}"
    clean = (
        "```bash\npython3 .leafcutter/scripts/open_pr.py --workspace \"w\" --title-file \"t\" --body-file \"b\"\n```\n"
        "```bash\ngh pr merge 12\ngh pr view 12 --json mergeable\ngh pr list --head b\n```\n"
        "Never run `git push` or `gh pr create` by hand.\n"
    )
    assert recipe_hits(clean) == [], f"detector control: clean sample flagged: {recipe_hits(clean)}"
    assert recipe_hits(GOOD) == []
    assert recipe_hits(template_text()) == []


# --- 8. the step is the only delivery path --------------------------------------------
def delivery_problems(text: str) -> list[str]:
    problems = []
    if not re.search(r"scripts/open_pr\.py", text):
        problems.append("the step's path scripts/open_pr.py is not named")
    if not re.search(r"(?is)only\s+(?:way|path|means)[^.]{0,100}(?:deliver|review)|(?:deliver|review)[^.]{0,100}only\s+(?:through|via|by running)", text):
        problems.append("the step is not named as the only delivery path")
    return problems


def test_template_names_the_step_as_the_only_delivery_path():
    # covers: BO-4500c-5-v
    # angle: criterion
    """AC BO-4500c-5-v: the template names scripts/open_pr.py and says it is the only way the
    agent delivers a branch for review.

    RED TODAY: the template never names the step.
    """
    _controls(delivery_problems, {
        "one way among others": _variant(GOOD, "The only way this agent delivers a branch for review is", "One way to deliver a branch is"),
        "stale path": GOOD.replace("scripts/open_pr.py", "scripts/open_review.py"),
    })
    assert delivery_problems(template_text()) == []


# --- 9. the deployed copy ----------------------------------------------------------------
@pytest.mark.shared_layout_reader
def test_deployed_pull_request_agent_carries_the_step_instruction(shared_reference_layout: Path) -> None:
    # covers: BO-4500c-5-v
    # angle: reachability
    """AC BO-4500c-5-v: the DEPLOYED pull-request agent (shared reference layout, read-only, no
    own build) names the step's deployed path, that path exists in the layout, and the
    template keeps requires_verification true while Edit or Write is in its tools.

    RED TODAY: the deployed agent never names open_pr.py.
    """
    layout = shared_reference_layout
    deployed = layout / ".claude" / "agents" / "pull-request.md"
    assert deployed.is_file(), f"{deployed} is not deployed"
    text = deployed.read_text(encoding="utf-8")
    named = re.findall(r"((?:\.[\w-]+|[\w-]+)/scripts/open_pr\.py)", text)
    assert named, "the deployed pull-request agent never names the step's deployed path (<install>/scripts/open_pr.py)"
    for path in set(named):
        assert (layout / path).is_file(), f"the deployed agent names {path}, which does not exist in the layout"
    # The build strips requires_verification from every deployed agent's frontmatter (the deployed
    # commit.md has only description, model, name and tools), so the flag is read from the template
    # source, which is what registry_validator rule A enforces; tools are read from the same source.
    front = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8").split("---", 2)[1])
    tools = front.get("tools")
    tool_list = [t.strip() for t in tools.split(",")] if isinstance(tools, str) else list(tools or [])
    if "Edit" in tool_list or "Write" in tool_list:
        assert front.get("requires_verification") is True, "Edit/Write in tools needs requires_verification: true"
    assert (layout / ".leafcutter" / "scripts" / "open_pr.py").is_file() or (layout / "scripts" / "open_pr.py").is_file(), (
        "open_pr.py is not deployed in the layout"
    )
