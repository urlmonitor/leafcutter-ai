---
title: "/plan-feature can pause at an unanswered gate: every pause-store step is one command that shell-runner runs"
status: todo
components:
  - ac_driven_dev
created: '2026-11-30'
last_updated: '2026-11-30'
depends_on: []
priority: high
roadmap_phase: phase_1
advances_current_outcome: true
change_target: pipeline
risk_surface: internal
complexity: medium
requires_adr: false
requires_diagram: false
tags:
  - plan-feature
  - pause-resume
  - shell-runner
files_touched:
  - templates/workflows-js/plan-feature.js
  - unit_tests/workflows/test_plan_feature_pause_store_shell_runner.py
  - unit_tests/workflows/test_bo_2300a_1_ii.py
  - unit_tests/workflows/test_acd_2100a_4.py
agents:
  architect-review: not_needed
  test-writer: needed
  python-coder: needed
  sql-coder: not_needed
  frontend-coder: not_needed
  llm-expert: not_needed
  test-runner: not_needed
  documentation-expert: not_needed
  pr-reviewer: needed
  ac-validator: not_needed
  ac-fulfillment-gate: not_needed
  commit: needed
  pull-request: not_needed
---

# 02: /plan-feature can pause at an unanswered gate: every pause-store step is one command that shell-runner runs

## Actor / Goal
In order for a background `/plan-feature` run to stop at a gate nobody can answer and be resumed later
with `resume_answer`, we need its pause-record write, reads and clears to be dispatched to an agent
whose charter lets it run them, so that the run returns `paused_awaiting_input` instead of
`pause_persist_failed` with no record to resume from.

## Context
Source: [TICKET-20261130-PlanFeatureRunBlockers.md](./TICKET-20261130-PlanFeatureRunBlockers.md), item 2.
Line numbers verified against `origin/main` `19c9dc77` (`templates/workflows-js/plan-feature.js`).

- Observed 2026-11-26 in DIAGraph, run `wf_55fccf2f-1ca` at gate `pt-gate-mockdata`: the
  `pause-persist` dispatch was refused ("It is not one of this agent's two actions (`create` and
  `remove`)"), the verify read found `{"exists": false}`, and the run returned `pause_persist_failed`.
- `:1758` `pauseAtGate` sets `_shellPermittedAgentId = "worktree-agent"`; `:1783` dispatches
  `pause-persist` to it and **discards the reply**; `:1785-1800` turns the empty verify into
  `pause_persist_failed`, whose message never shows why.
- The same agent gets every other pause-store verb: `:1579` (each `readPauseRecordWithRetry` read:
  peek, resume read, persist-verify, clear-verify), `:1654` / `:1704` (`clear-pause-record`).
- `templates/agents/worktree-agent.md:71`: "You have exactly two actions: **create** and **remove**."
  The agent obeys its charter; the dispatch is wrong, not the agent.
- `:1974-1988` `buildPauseStoreCommand` builds a compound line (`cd ... || exit 1; <repo-root
  snippet>; SCRIPT=...; if [ ! -f ... ]; then ...; fi; STORE_DIR=...; python ...`). shell-runner
  (`templates/agents/shell-runner.md:110-119`) declines compound lines, so only changing `agentType`
  is not enough.
- `:2199-2202` names the same constraint for the stage-end script steps and points at
  `tickets/00_inbox/TICKET-20261021-PlanFeatureScriptStepsToShellRunner.md`, which does not exist.
  Those script steps (`scriptStepAgentId`) are **out of scope** here; only the pause store moves.
- Latent: `:1781` wraps the record JSON in single quotes, and the default gate prompt (`:1763`) itself
  contains single quotes (`Interactive gate '<id>' requires ...`), so the write line is malformed shell
  whenever no `descriptor.prompt` is given.
- shell-runner is the workflow shell executor (ADR-070) and is already used by this file through
  `shellStepDispatch` / `shellStepReply` (`_shared/workspace-answer.js:126`), e.g.
  `detectCurrentBranch` at `:2181-2189`.

## Design decision
Move the pause store to shell-runner (the source ticket's first option). No agent-template change: a
pause-store charter on worktree-agent would add a second shell executor, against ADR-070.

- `buildPauseStoreCommand` returns ONE simple command with absolute paths and no `cd`, `;`, `&&`,
  `||`, `if` or substitution: `python3 "<abs>/.leafcutter/scripts/pause_store.py" --store-dir
  "<abs>/.leafcutter/paused_runs" <verb> ...`. The absolute directories are computed in the JS body
  from the workspace the run was handed (`authoringWorktreePath`, `:2274`), and must be the same
  directories today's shell-time resolution produces for that run, so a record written before this
  change is still found (the ACD-2100a-4 tests in `test_acd_2100a_4.py` keep passing; update only their
  command-shape expectations, never their on-disk location assertions).
- Every argument, the `--record` JSON included, is quoted with the existing `makerQuote`
  (`_shared/workspace-answer.js:210`), so a prompt holding `'` survives.
- All four verbs (write, read, clear and the verify reads) go through `shellStepDispatch` to
  shell-runner. The reply is read from shell-runner's `{exit_status, stdout}`: JSON is parsed from
  `stdout`; a decline or a non-zero `exit_status` is "not written" / "unreadable", never "absent".
- `pauseAtGate` keeps the persist reply and puts it (decline reason or stderr excerpt) into the
  `pause_persist_failed` message.

## Acceptance Criteria
- [ ] AC-1: An unanswered gate in a headless run whose `pause-persist` step is run by shell-runner
      returns `paused_awaiting_input` with the question, and the record exists on disk.
- [ ] AC-2: Every pause-store dispatch (`pause-persist`, `pause-persist-verify`, `peek-pause-record`,
      `read-pause-record`, `clear-pause-record`, `clear-pause-record-verify`) carries
      `agentType: "shell-runner"` and a command line with none of `;`, `&&`, `||`, `|`, newline, `cd `,
      `if `, `$(`.
- [ ] AC-3: A record whose gate prompt contains a single quote is written and read back unchanged.
- [ ] AC-4: When the persist step is declined or exits non-zero, `pause_persist_failed`'s message
      contains the decline reason or the command's stderr.
- [ ] AC-5: The existing pause/resume suites (`test_bo_2300_pause_resume.py`, `test_acd_2100a_4.py`,
      `test_acd_2100c_*.py`, `test_bo_2300a_1_ii.py`) pass, with only dispatch-target and command-shape
      expectations updated.

## AC Coverage

| AC | Test | Implementation | Validated |
|----|------|----------------|-----------|
| AC-1 | | | |
| AC-2 | | | |
| AC-3 | | | |
| AC-4 | | | |
| AC-5 | | | |

## Test Requirements

Drive `templates/workflows-js/plan-feature.js` headless to its first interactive gate with the existing
harness (`unit_tests/_workflow_engine_harness.py`, `unit_tests/_plan_feature_e2_runner.py`). The mock
for each pause-store label behaves like the real shell-runner: it declines a compound line (any of
`;`, `&&`, `||`, newline) with `{declined: true, agent: "shell-runner", reason: ...}` and otherwise runs
the command against a real temp project holding a verbatim copy of `scripts/pause_store.py` under
`.leafcutter/scripts/`, returning `{exit_status, stdout, stderr}`. On `19c9dc77`, test 1 must be red
with `status: pause_persist_failed`, test 2 red on `agentType: worktree-agent`, test 4 red because the
message carries no reason. `test_bo_2300a_1_ii.py`'s `_REQUIRED_AGENT_TYPE = "worktree-agent"` (`:66`)
is changed by test-writer to the new target in the same red step.

```yaml
tests:
- name: test_unanswered_gate_pauses_when_shell_runner_runs_the_persist
  file: unit_tests/workflows/test_plan_feature_pause_store_shell_runner.py
  covers: [AC-1]
  asserts: The run returns status paused_awaiting_input with question.gate_id equal to the gate, and <project>/.leafcutter/paused_runs holds the record for the run id.
  framework: unittest
  type: integration
  angle: reachability
- name: test_every_pause_store_dispatch_is_one_simple_command_on_shell_runner
  file: unit_tests/workflows/test_plan_feature_pause_store_shell_runner.py
  covers: [AC-2]
  asserts: Across a pause run and a resume run, every dispatch labelled pause-persist, pause-persist-verify, peek-pause-record, read-pause-record, clear-pause-record or clear-pause-record-verify has agentType shell-runner and a command free of ; && || | newline, "cd ", "if " and "$(".
  framework: unittest
  type: integration
  angle: criterion
- name: test_gate_prompt_with_single_quote_round_trips
  file: unit_tests/workflows/test_plan_feature_pause_store_shell_runner.py
  covers: [AC-3]
  asserts: With the default prompt "Interactive gate '<id>' requires ...", the record read back from disk has question.prompt byte-identical to the one the run built.
  framework: unittest
  type: integration
  angle: boundary
- name: test_persist_refusal_reason_reaches_pause_persist_failed
  file: unit_tests/workflows/test_plan_feature_pause_store_shell_runner.py
  covers: [AC-4]
  asserts: When the pause-persist mock declines with reason R (and, separately, exits 1 with stderr E), the run returns pause_persist_failed and its message contains R (resp. E).
  framework: unittest
  type: integration
  angle: failure
- name: test_pause_store_dispatch_targets_shell_runner
  file: unit_tests/workflows/test_bo_2300a_1_ii.py
  covers: [AC-5]
  asserts: The existing seven-dispatch check now requires agentType shell-runner for the pause-store labels (workspace-ensure keeps its own target).
  framework: unittest
  type: integration
  angle: seam
```

## Implementation Tasks
- [ ] Rewrite `buildPauseStoreCommand` to emit one quoted, absolute-path command (no `cd`, no shell-time resolution).
- [ ] Route the four pause-store verbs through `shellStepDispatch`; parse `stdout`; treat decline / non-zero exit as failure.
- [ ] Keep the persist reply and quote it in `pause_persist_failed`.
- [ ] Update the stale comment at `:2199-2202` so it no longer cites a ticket that does not exist (the script steps stay on worktree-agent; say so plainly).
- [ ] Make the red tests green; run `unit_tests/workflows` and `unit_tests/ac_driven_dev` (both drive plan-feature.js).

## Out of Scope
- Moving the stage-end script steps (`scriptStepAgentId`, `:2202`) to shell-runner.
- Any change to `templates/agents/worktree-agent.md` or `templates/agents/shell-runner.md`.

## Risk & Safety
- Touches money? No.
- Touches data? Writes only the run's own pause record, as today.
- Many tests mock the pause labels with bare `{exists: ...}` replies (about 39 files under
  `unit_tests/`). Keep them passing: if a bare object is still accepted, that is today's behaviour,
  not a new weakness. If any of them must change, list it in the python-coder sign-off; it is outside
  this ticket's `files_touched`.
- `plan-feature.js` is 3163 lines, far over the file-size limit; keep the diff small and inside the
  existing functions.
- Reversible: revert the commit.

## Comments

_(Append-only log -- leave blank when authoring.)_
