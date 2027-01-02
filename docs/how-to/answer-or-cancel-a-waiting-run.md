---
title: "How to answer or cancel a waiting run"
description: "Answer a run's question or cancel a waiting run from your own terminal with leafcutter answer, have an agent session pass your answer on, the way in for Atlas, what each refusal means and what this protection does not cover."
type: how-to
status: active
created: 2026-12-25
last_updated: 2027-01-02
components:
  - decision_kernel
related_docs:
  - docs/how-to/run-the-decision-kernel.md
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
  - docs/architecture/adrs/amendments/ADR-085/amendment-3-passed-on-answers.md
related_code:
  - kernel/graphs/answering/commands.py
  - kernel/graphs/answering/operations.py
  - kernel/graphs/answering/relaying.py
  - kernel/interaction/channel_proof.py
  - kernel/graphs/planning/answer.py
  - kernel/graphs/build_run/answer.py
---

# How to answer or cancel a waiting run

A run that asks a person waits until you answer. Atlas does not have to be running.

## Answer at your terminal

Run `leafcutter answer` in your own terminal. It lists every waiting question of the project with
its run id, then asks for a run id and your answer:

- a choice id, for example `approve`
- a choice id with a note: `approve -- priority: high`
- any other text, where the question allows free text
- `:cancel` to cancel the run. It asks once; only `y` or `yes` cancels.

Enter each answer as one line. A pasted text with line breaks is refused as `input_incomplete`:
the command takes the rest off the terminal, so nothing of it reaches your shell, and the question
stays open. A Linux terminal keeps at most 4095 bytes of one line (macOS 1023); a longer line is
refused the same way, so no cut text is ever recorded. A Windows console keeps the whole line.

Enter, `q`, end of input or Ctrl-C leave everything as it was. The text for you goes to stderr;
stdout carries one JSON object `{questions, answered, cancelled}`.

The command refuses before it asks anything when it runs inside an agent session
(`agent_session`) or its input is not a real terminal (`input_not_interactive`). In Git Bash's
own window on Windows the input is a pipe: use Windows Terminal, PowerShell or `winpty`.

Control characters in a question, except newline and tab, are shown as escapes. The recorded
text and the JSON are unchanged.

A decision run is listed but cannot be answered here yet.

## Answer a planning run

An accepted answer continues the same `plan-feature` run by itself. What a gate takes:

| Gate | Type |
|---|---|
| a stage (mock data, mockup, flow, PO, BA, IT PO) | `approve`, `edit -- <what to change>` or `cancel` |
| the IT PO stage, when a requirement lacks its files | `edit -- <the files>` (later `redraft -- <the files>`) or `cancel` |
| the last stage (test design) | `approve -- priority: high` (`critical`, `high`, `medium` or `low`), `edit -- <what to change>` or `cancel` |
| a request triage found covered | `force` or `cancel` |

When the role that drafted left notes, the question shows them below the files, for example what it
could not find. A long note is shortened and says so; when there are too many, the question says how
many are left out. The record of the step in the run folder holds them all.

The technical planner (IT PO) has to name the files each requirement changes. If its answer names
none, or an existing file that is not there, it is asked once more by itself. If that answer has the
same fault, the run waits at the IT PO gate and the question says which requirement it is. There is
no `approve` then: name the files with `edit`, and the planner drafts again.

An answer the run cannot take is refused and nothing is recorded. Correct it and answer again.

- `semantic_invalid`: a choice the gate does not offer, or a note where the gate takes none.
- `answer_refused`: an `edit` or `redraft` without a text, an `approve` of a stage with a text, a
  last approval without a priority, or an approval while the files or the
  branch differ from what the gate showed. The refusal names what to type, the run's branch or the
  changed file.

## Hand a draft back

`edit -- <what to change>` sends the stage back to its author. The author starts again from the
run's recorded state, the current drafts and your text, without the earlier conversation. The same
run then waits at the same gate with the revised draft, under a new question. Nothing is saved or
committed until you approve. Both model calls count in the run's usage.

A gate takes `edit` once. After that it offers `approve`, `redraft -- <what to change>` and
`cancel`. `redraft` works like `edit` and stays offered. The limit is `edits_per_gate` (default 1,
0 offers `redraft` at once) in `kernel/graphs/model_steps.json`, or in the model step settings file
a run was started with.

The revising author is sent your text and the drafts, each file once. Where the step already reads
the stored file or record, only the changes are sent, each named by its path and the entry's id. A revising step is measured against its
`revision_allowance_tokens` (160,000 as shipped; a first draft keeps `allowance_tokens`). Of the
two values of one level the larger counts, so lowering only `allowance_tokens` does not lower a
revision's. If the
revision is still more than that, the run stops as `failed`, restartable, before any model call, and `leafcutter cancel`
is refused for it. Raise `allowance_tokens` of the step named in the failure in
`kernel/graphs/model_steps.json` (or the run's settings file), then `leafcutter resume <run-id>`;
your text is kept.

The covered gate takes no `edit`. A question asked before these choices existed keeps the choices
it was asked with; the run's later gates offer `edit`.

## When a check refuses a draft

After an author step the run checks the drafts. When the check refuses them, the run gives the
findings back to the author by itself, at most two times per stage. You are not asked and have
nothing to do. Your text of an `edit` or `redraft` and the drafts go along each time. Each of these
is a paid model call and counts in the run's usage; the refused attempts stand with their findings
in the run folder, as failed runs of the step `check_<stage>`.

If the third draft of a stage is refused too, the run stops as `failed`, restartable. Read the
failure first. `leafcutter resume <run-id>` asks the author once more, with the findings, and stops
again if that draft is refused.

Only a verdict on the draft goes to the author, without the paths of your machine. A check that broke
or could not give an answer stops the run at once; `resume` repeats the check alone. You see it by the
code `rule_check_unanswered`, `product_truth_check_unanswered` or `tree_limit_check_failed`. Repair what
the failure names first, for example a missing package or a damaged `docs/components.json`.

If the draft itself makes the script crash, `resume` ends the same way each time, and a failed run cannot
be cancelled. Start a new run instead: `leafcutter run plan-feature` with the same request, also in the
same workspace. It gets its own id, begins with the first step and asks and pays for every stage again.
The failed run stays in the list; leave it and do not `resume` it any more. The new run does not take
over what the failed one had already saved: those records stay committed on the branch, and the new run
can draft the same content a second time under new ids. Take the failed run's stage commits back with
`git revert` first, or start in a new workspace.

## If a planning run stops after your answer

| The run shows | What happened | What to do |
|---|---|---|
| failed, restartable | a step or the run's process failed | continue the run |
| running, but no process works on it | the process was killed | continue the run |
| waiting, but your question is gone | the command died right after recording the answer | continue the run |

To continue a failed or a stopped run, call `leafcutter resume <run-id>`. It applies a recorded
answer, repeats only the unfinished step, and puts a run that had already reached its next gate
back to waiting there. A run that a process still works on is refused. `status` shows a run whose
process was killed with `process_alive: false`.

`resume` refuses a run that says it waits. For one that waits although its question is answered,
give the same answer again from Atlas, or call `continue_planning_run` in
`kernel/graphs/plan_feature.py` (`continue_build_run` in `kernel/graphs/build_run/api.py` for a
build run). An agent session can also start it by passing the same answer on again with
`leafcutter relay` ([below](#have-an-agent-session-pass-your-answer-on)); the recorded answer stays
as it is. `leafcutter answer` no longer lists an answered question, and `leafcutter submit` needs a
proof.

## Answer a build run

An accepted answer continues the same `build-feature` run by itself. A build run asks when a gate
still fails after the run's own attempts; every one of these gates takes `retry`, `redraft` or
`cancel`.

| Gate | `retry` | `redraft` |
|---|---|---|
| red gate | the same test files are checked again, without a model call | the test writer drafts the tests again |
| green gate | the gate runs again | the coder drafts the code again; when only test files have type errors, the test writer drafts the tests again |
| wrong-version check | the runs are repeated on the same files and nothing is sent back | the coder drafts the code again |
| code review | the green gate and the review run again on the same files | the serious findings go back once more: to the test writer for its tests, to the coder for everything else |

When a wrong version survives the wrong-version check, the run first gives the tests back to the
test writer, without asking you. It does so at most three times a run, for all reasons together,
and only then asks at this gate. The red gate can ask earlier, when the new tests are not red.

The code review answers every line of the requirement: each outcome (C1, ...), technical requirement
(T1, ...) and declared file the change left alone (F1, ...). It says whether the line is met and where,
for an outcome also which test proves it. A list with a gap, a contradiction or a place that does not
exist is asked for once more; then the run stops at the review and can be resumed. A line not met is a
serious mistake. The pull request shows the list. The run checks only that places and tests exist.

When the code review finds serious mistakes, the run sends them back by itself, word for word. A
finding on a test file goes to the test writer, every other finding to the coder, also
one that names no file. Then the gates and the review run again on the new change. If a gate sends
the work back before that review, the author gets its findings again with the gate's answer. This
happens at most twice a run and does not count towards the three returns above. If the next review
still has serious findings, the run asks at the code review gate and the question holds all of them.
You cannot accept a finding there: `retry` has the same files reviewed again. Medium findings never
stop the run; they stand in the pull request.

The red and the green gate also run the commit's lint check on the Python files the run drafted. A
finding fails the gate: the author of the file drafts again, within the same number of attempts, and
a question at that gate names the first finding. If the lint check gives no verdict, the run stops
with the code `lint_not_checked`; repair what the failure names, then `leafcutter resume <run-id>`.

The green gate also runs the type check of your pull requests (`scripts/ci/mypy_ratchet.py`) on the
drafted code and tests; the red gate does not, because a test may name code written only afterwards.
Only errors and ignore comments the change adds count. An error goes word for word to the author of
its file: the coder first, within its one redraft, then the test writer, within the three returns
above. Without that check or mypy the run goes on, and the pull request says why types were not
checked. If the check gives no verdict, the run stops with `types_not_checked`; repair the cause, then
`leafcutter resume <run-id>`. GitHub's Python or mypy may differ and still find another error.

When the green gate passes, the run also runs the existing tests that use the changed code. The pull
request names the ones that broke, each with its error, how many had failed before, and the files
that were not run or cannot run on this machine. This only reports: whatever the tests show, and also
when they cannot be run, the run goes on and asks you nothing. A test is found through its imports;
one that reads a file by its path or starts a program is not. Testing takes up to 15 minutes for one
draft, and up to as long again to check the failed files at the last commit; once the drafts of a
run have used up half an hour, a further draft is not tested and the pull request says so.

`cancel` ends the run, removes its own files and releases the claim. A file of the run that you
changed meanwhile is left in place; in the requirement record only the claim line is set back to
`todo`. The run record names what was left, and says so if the claim could not be released. A retry or redraft that does
not get past the gate asks a new question. There is no limit on how often.

An answer the run cannot take is refused and nothing is recorded:

- `semantic_invalid`: a choice the gate does not offer, or a note.
- `answer_refused`: the workspace is on another branch, or somebody committed on the branch, or
  (for `retry` and `redraft`) it holds changes the run did not make. The refusal names the branch or
  the files and how to go back without losing work. Set files of your own aside with the
  `git stash push -u -- <paths>` it names, and do not commit them on the run's branch. If you changed
  a file the run wrote, the run's version is stored nowhere you can reach: `retry` and `redraft` work
  only if your editor still has it, otherwise answer `cancel`, which keeps your version (run
  `git stash pop` first if you stashed it). `cancel` is accepted despite changes and leaves them in
  place. Also refused while another process still drives the run (try again).

`leafcutter cancel` (or `:cancel`) is different from the gate's `cancel`: it only marks the run
cancelled and keeps its files and the claim.

## If a build run stops after your answer

The table above for planning runs applies too, and so does `leafcutter resume <run-id>`. It applies
a recorded answer, finishes a question the process died while asking, and repeats no finished
commit, push, pull request, changelog entry or model call.

## Have an agent session pass your answer on

When you have no terminal, tell a Claude Code or Codex session your decision in the chat. The
session passes it on, for one question per call. In Bash:

```bash
leafcutter relay <run-id> <interaction-id> <state-revision> <<'JSON'
{"answer": {"choice_id": "approve", "free_text": "priority: high"},
 "words": "Ja, passt so, Priorit\u00e4t hoch.",
 "said_at": "2026-12-30T14:05:00+01:00"}
JSON
```

In PowerShell:

```powershell
@'
{"answer": {"choice_id": "approve", "free_text": "priority: high"},
 "words": "Ja, passt so, Priorit\u00e4t hoch.",
 "said_at": "2026-12-30T14:05:00+01:00"}
'@ | leafcutter relay <run-id> <interaction-id> <state-revision>
```

**Write every character outside ASCII as a JSON escape**, as `\u00e4` for `ä` above (an emoji takes
two: `\ud83d\udc4d`). That works from every shell, and the real characters are recorded. Windows
PowerShell 5.1 otherwise sends `f?r` or `fÃ¼r` for `für`; the command cannot tell that from what you
said and would record it for good.

- The ids, the revision and the choices stand in `pending_interactions` of
  `leafcutter status <run-id>`.
- `answer` is what `submit` takes: a choice with its text, or `free_text` alone.
- `words` is what you said, word for word, at most 4000 characters. `said_at` is when you said it, to
  the second and with its offset.
- Words you said before the question was asked count too, except for a merge: `merge` needs words
  said after that merge question was asked, and new ones each time it is asked again.

The run goes on as after your answer at the terminal, and at the merge question that includes the
merge. The answer is recorded with the channel `relayed`, you as the one who decided, the kind of
session, your words and their time. `list`, `status` and `result` show all of it under
`relayed_answers` for good.

What is refused, besides the refusals above; nothing is recorded then:

- `person_words_missing`: no words of yours.
- `said_at_invalid`: no time, one without an offset or one in the future.
- `words_before_question`: `merge` with words older than the merge question. `asked_at` says when it
  was asked.
- `relay_text_damaged`: the input is not UTF-8 or holds a replaced character (U+FFFD). Use escapes.
- `relay_invalid`: not exactly one answer, an unknown field or words that are too long.
- `cancel_not_relayed`: a gate's `cancel`. Cancelling a run cannot be passed on either.
- `not_an_agent_session`: called outside an agent session. Use `leafcutter answer`.
- `run_not_answerable_here`: a decision run.

An older install that shares the run folder lists a run with such an answer as unreadable. Update it.

## The way in for Atlas

```
leafcutter submit <run-id> <interaction-id> <state-revision> --channel atlas --proof HEX
leafcutter cancel <run-id> --channel atlas --proof HEX
```

`submit` reads the answer object (`{"choice_id": ...}`, `{"free_text": ...}`) on stdin. The proof
is computed with the key of your user account; `kernel/interaction/channel_proof.py` documents the
exact form. Without a valid proof the call is refused as `channel_unverified`, and an answer
attempt is noted in the run's events. Exit code 0 means served, 2 refused with
`{"reason": {"code", "text"}}`.

The first recorded answer wins. A different second answer is refused as `not_pending` and names
the channel and time of the first. The identical answer again reports `replayed`. It does nothing,
except when the run still waits on exactly that answer, because the command died right after
recording it: then it starts the run.

Only a run that waits can be cancelled. Cancelling deletes and commits no file.

## The key

The key is `leafcutter/answer.key` in your user configuration folder (Windows:
`AppData\Roaming` of your profile; macOS: `~/Library/Application Support`; Linux: `~/.config`).
It is created on first use, readable by you alone, and refused if that folder lies in the
project, a workspace or the run folder. `HOME`, `APPDATA` and `XDG_CONFIG_HOME` do not move it.

## What this does not protect against

This stops mistakes and honest agents. It does not stop a hostile program running under the same
account: such a program can read the key, so it can make a proof (ADR-085 section 3.7).

A passed-on answer is a record, not a proof. Nothing checks that you said the words: a dishonest agent
could invent them, and an honest one could misread you. Compare `words` in `relayed_answers` with what
you said (ADR-085 section 9).
