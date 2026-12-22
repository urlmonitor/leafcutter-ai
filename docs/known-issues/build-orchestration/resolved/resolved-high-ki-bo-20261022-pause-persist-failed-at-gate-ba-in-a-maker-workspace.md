---
title: "KI-BO-20261022-pause-persist-failed-at-gate-ba-in-a-maker-workspace — /plan-feature returned pause_persist_failed at gate-ba from a workspace-maker workspace because worktree-agent declined the pause-store write, and the code still carries two more ways to produce it"
description: "high — the BA gate's pause record was reported unwritten, so the run could not be resumed. Not filed as an occurrence of KI-BO-20260928 (enveloped read-back) or KI-BO-20260927 (status-checker refusal): the reply was not kept, and pause-store calls no longer go to status-checker. Three candidate paths are open at origin/main 411b87761: an enveloped read-back, a worktree-agent decline, and an unescaped single quote in the --record argument (inferred)."
type: reference
category: reference
status: active
created: '2026-10-25'
last_updated: '2026-12-21'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/acceptance-criteria/ac-driven-dev/ACD-1300-autonomous-delivery/ACD-1300e-3.yaml
  - docs/architecture/adrs/amendments/ADR-070/amendment-1-pause-store-steps.md
  - docs/known-issues/build-orchestration/resolved/resolved-high-ki-bo-20260928-pause-verify-rejects-an-enveloped-read-back.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20260927-status-checker-runs-workflow-shell-commands.md
  - docs/known-issues/ac-driven-dev/open-high-ki-acd-20261022-rule-check-resolves-the-store-root-against-the-session-cwd.md
  - docs/known-issues/ac-driven-dev/resolved/resolved-high-ki-acd-20261022-plan-feature-entry-omits-the-permission-verdict.md
  - docs/how-to/resume-a-paused-plan-feature-run.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261101-plan-feature-script-steps-declined-by-worktree-agent.md
---

# KI-BO-20261022-pause-persist-failed-at-gate-ba-in-a-maker-workspace — /plan-feature returned pause_persist_failed at gate-ba from a workspace-maker workspace because worktree-agent declined the pause-store write, and the code still carries two more ways to produce it

- **Severity:** high. The run could not be resumed. The user has to commit the stage by hand and
  start a new run, and the drafts are at risk if they do not.
- **Status:** **RESOLVED 2026-12-21** under AC `ACD-1300e-3` and its children ACD-1300e-3-i..vi (PR #1509,
  merge commit `bb586de72`). See the Resolution section at the end. Original line, preserved: open. ACs drafted 2026-11-04: ACD-1300e-3-ii..vi under ACD-1300e-3 (branch
  `ac/plan-feature-entry-and-pause-fixes`). **Mechanism established on the second occurrence (2026-10-25):
  `worktree-agent` declined the write (candidate path 2).** See the section at the end. The first
  occurrence's replies were not kept, so it may or may not have had the same cause.
- **Occurrences:** 4 (`/plan-feature` for KM-400d-4-i..iii, 2026-10-22; `/plan-feature` run
  `finalize-gate-child-1`, 2026-10-25; both at gate `gate-ba`, both from a workspace made by
  `.leafcutter/scripts/worktree.py ensure --kind ac`; run id `pf-entry-pause-20261104`, twice on
  2026-11-04, at `covered-route-gate` and at `gate-ba`)
- **First seen:** 2026-10-22 · **Last seen:** 2026-11-04
- **Where:** `templates/workflows-js/plan-feature.js:1756-1802` (`pauseAtGate()`): the write prompt
  at `:1778-1782`, the write dispatch at `:1783` (its reply is discarded), the read-back at
  `:1785-1787`, the failure return at `:1788-1801`. The read-back helper is
  `readPauseRecordWithRetry()` (`:1570-1589`).

## Symptom

At the BA gate the run returned `status: "pause_persist_failed"`: the pause record "could not be
verified as written, so this run CANNOT be resumed". No resume was possible.

## What the code rules out

- **Not a status-checker refusal.** Every pause-store call now goes to `worktree-agent`
  (`:1758`, `:1579`). `KI-BO-20260927-status-checker-runs-workflow-shell-commands` covers the
  older status-checker path.
- **Not a missing script.** `buildPauseStoreCommand()` (`:1974-1990`) first `cd`s into the
  workspace. A maker workspace is a clone, so `git rev-parse --git-common-dir` is its own `.git`
  and `$REPO_ROOT` is the workspace. The workspace's install has
  `.leafcutter/scripts/pause_store.py` (checked on this clone).

## Candidate paths still open in the code

1. **Enveloped read-back** (`KI-BO-20260928-pause-verify-rejects-an-enveloped-read-back`). The
   read-back now retries three times (`:1574-1588`), but each attempt still accepts only a reply
   whose top-level `exists` is a boolean (`:1583`), and no `schema:` is passed. A `worktree-agent`
   that wraps its answer every time still yields `null`, so `:1788` fails.
2. **worktree-agent declines.** Its template gives it "exactly two actions: **create** and
   **remove**" (`templates/agents/worktree-agent.md:71`). Writing a pause record is neither. A
   decline on the write leaves no record; the read-back then says `exists: false`.
3. **Inferred: a single quote in the record breaks the shell command.** The write passes the record
   as `--record '` + `JSON.stringify(rec)` + `'` (`:1781`). `JSON.stringify` does not escape `'`. The
   mid-gate context includes the stage's rule-check summary (`:2888`). In this run that summary was
   probably a failure: the same session's rule check was resolving the store root outside the
   workspace (see `KI-ACD-20261022-rule-check-resolves-the-store-root-against-the-session-cwd`). A
   summary built from a JSON parse error message (`:2020`) can contain quotes, for example V8's
   `Unexpected token 'X'`. One `'` ends the quoted argument, the write fails, and the read-back
   finds no record. Not reproduced.

## Detection

A `pause_persist_failed` result. Check `<workspace>/.leafcutter/paused_runs/<run_id>.json`. If it
exists, this is path 1: follow the related KI's workaround and resume. If it does not exist, the
write failed (path 2 or 3). Check whether the gate context's `rule_check` text contains a `'`.

## Workaround

Used on 2026-10-22, and it worked:

1. Show the BA drafts to the user.
2. Commit the BA output from the main loop as `plan-feature(BA): <component>`, with `AC IDs:` and
   `run-id:` lines in the body.
3. Start a NEW run (new `run_id`). It crash-resumes past the committed BA stage.

## Fix direction

1. Keep the write's reply and report it. "Write said X, read-back said Y" tells the next reader
   which path fired.
2. Pass the record through a file or stdin, not a single-quoted shell argument. At minimum, escape
   `'` as `'\''`.
3. Pass a `schema:` on the pause-store reads, and move the pause-store calls to `shell-runner`,
   the agent chartered to run one command and relay it (ADR-070). That closes paths 1 and 2.

**Pattern:** a failure that discards its own evidence. The workflow knew what the write returned
and threw it away, so the report cannot say which of three causes it was.

## Occurrence 2026-10-25 — mechanism established: path 2 (worktree-agent declines)

Reproduced on run `finalize-gate-child-1` (workflow run `wf_1133c2f0-d2d`), `/plan-feature` in a
maker workspace (`ac/finalize-merge-gate-person-only`, base `411b87761`). The BA stage wrote its
drafts, then gate-ba ended `pause_persist_failed`. The workflow's journal kept the reply the
workflow itself discards. The `pause-persist` dispatch to `worktree-agent` returned:

```text
{"status":"error","code":"UNSUPPORTED_ACTION","message":"worktree-agent only supports 'create'
 and 'remove'. The requested task is to persist a pause record for gate 'gate-ba' by running a
 compound shell command that calls pause_store.py. That is neither action, so nothing was run and
 no pause record was written.", ...}
```

`pause-persist-verify` then read `{"exists": false, "stale": false, "record": null}`. So the cause
was candidate path 2: the agent declined on its charter. It also gave a second reason: the command
is a compound shell line (`cd`, `||`, `&&`, subshells), which the global shell rules forbid. Path 1
(wrapped read-back) and path 3 (quote in the record) did not fire in this run.

That settles fix direction 3: move the pause-store dispatches to `shell-runner` (ADR-070) and give
it single commands, not a compound line. Fix direction 1 still stands. The journal was the only
place this reply survived.

## Occurrences 2026-11-04 — path 2 twice, and a stale record that hid the second

Run id `pf-entry-pause-20261104`, workspace `ac/plan-feature-entry-and-pause-fixes` (base
`c4bcf1c14`), the run that planned this KI's own fix.

1. **`covered-route-gate`** (workflow run `wf_59d7a401-0f3`). `pause-persist` went to
   `worktree-agent`, which declined: "Persisting a pending question to `.leafcutter/paused_runs`
   is not one of this agent's two actions". `pause-persist-verify` was declined too, its retry read
   `exists: false`, and the run ended `pause_persist_failed`. The main session ran the exact
   command from the declined prompt by hand. It wrote the record (`{"ok": true}`), and the run
   was resumed from it.
2. **`gate-ba`** (workflow run `wf_6207f8a0-8ee`). `pause-persist` was declined again. This time
   the read-back found the covered-route record still on disk (see
   `KI-ACD-20261104-covered-route-answer-dropped-when-the-resume-re-triages`). `exists: true`
   passed the check at `plan-feature.js:1787`, and the run returned `paused_awaiting_input` for
   `gate-ba` with a record that named `covered-route-gate`. A resume at `gate-ba` would have been
   refused as naming a different gate. ACD-1300e-2's it_requirement covers the check that was
   missing here ("the read-back verify confirms the record now names the new gate_id").

The gate-ba record also nearly hit path 3. Its question text is `Interactive gate 'gate-ba'
requires a human decision`, and the single quotes sit inside the single-quoted `--record`
argument. The quotes fell out of the stored text, with no error, only because `gate-ba` has no
space in it. ACD-1300e-3-iii pins this.

## Resolution — 2026-12-21

**Fixed by** AC `ACD-1300e-3` and its children `ACD-1300e-3-i`..`vi` (all `work_status: done`), merged as
PR #1509 (`bb586de72`, "ACD-1300e-3 connected set"). The pause-record machinery moved out of
`plan-feature.js` into the shared block `templates/workflows-js/_shared/pause-store.js`, which the build
copies between the `PAUSE-STORE` markers (`plan-feature.js:1884-1885`). ADR-070 amendment 1
(`docs/architecture/adrs/amendments/ADR-070/amendment-1-pause-store-steps.md`) records the decision.
All three candidate paths are closed in the code:

1. **Enveloped read-back: closed.** Every read (peek, resume read, persist-verify, clear-verify, leftover
   scan) is one `pause_store.py read` command sent to `shell-runner` through `shellStepDispatch`
   (`pause-store.js:117-128`, `:71`), which passes `SHELL_REPLY_SCHEMA` (`_shared/workspace-answer.js:146-153`).
   The `exists` boolean is read from the relayed command's **stdout** (`pause-store.js:74`, `:121`), not
   from the agent's own reply object. A reply that is not a result is classified (`declined`, `none`,
   `unreadable`) and quoted, never read as "absent" (`:73-79`). See
   `KI-BO-20260928-pause-verify-rejects-an-enveloped-read-back`, resolved in the same change.
2. **worktree-agent declines: closed.** No pause-store step goes to `worktree-agent` any more. The write
   (`pause-store.js:249`), the clear (`plan-feature.js:1531`) and every read (`plan-feature.js:1511`,
   `:1535`, `:1995`, `:2061`) go through `pauseStoreStep()` / `readPauseRecordWithRetry()`, whose only
   executor is `shell-runner` (`SHELL_RUNNER_AGENT`, `_shared/workspace-answer.js:5`). Each is one plain
   command with absolute, double-quoted paths and no `cd`, chaining or substitution
   (`pauseStoreCommand()`, `pause-store.js:49-51`), so the 2026-10-25 "compound shell line" reason no
   longer applies. A run id that cannot be made inert is never sent (`pauseArg()`, `:37-41`).
3. **Single quote in `--record`: closed.** The record is carried as one percent-encoded argument,
   `--record-encoded` (`pause-store.js:44-46`, `:246-249`); `'`, `!`, `(`, `)`, `*` and `~` are encoded
   too. `scripts/pause_store.py:312` adds the option and `:359-377` decodes it strictly.

**Fix direction 1 is done as well.** The write's reply is kept and a failed pause states what the write
returned next to what the read-back found (`pausePersistFailureMessage()`, `pause-store.js:191-204`).

**The 2026-11-04 stale-record variant is closed.** The read-back must carry every field the run sent,
with the same value (`pauseRecordDiff()`, `pause-store.js:252-267`). A record still naming
`covered-route-gate` no longer confirms a pause at `gate-ba`. Only after an idempotent write
(`pause_store.py` kept the record already stored for this run and gate) is the check relaxed to
`run_id`, `gate_id` and `status` (`:262-266`).

**Tests** (all added by PR #1509): `unit_tests/workflows/test_acd_1300e_3.py`
(`test_every_pause_record_op_dispatched_to_shell_runner`,
`test_worktree_agent_refusal_symptom_does_not_recur`); `test_acd_1300e_3_ii.py`
(`test_every_pause_store_command_is_one_plain_absolute_command`,
`test_finalize_gate_child_1_compound_line_decline_does_not_recur`); `test_acd_1300e_3_iii.py`
(`test_single_quote_in_record_does_not_break_the_write`,
`test_stale_covered_route_record_read_back_is_not_a_confirmed_pause`); `test_acd_1300e_3_iv.py`
(`test_report_quotes_write_reply_and_read_back_separately`); and
`unit_tests/scripts/test_acd_1300e_3_iii_pause_store.py` for the script.

**Not done here:**

- `finalize-feature.js` keeps its own pause helpers. Its write still passes `--record '` +
  `JSON.stringify(rec)` + `'` (`finalize-feature.js:439`), so the single-quote path is still open
  there. This entry was about `/plan-feature` only.
- The stage-script steps (rule check, design, approval, hand-back) still go to `worktree-agent`
  (`scriptStepAgentId`, `plan-feature.js:1912`). That is
  `KI-BO-20261101-plan-feature-script-steps-declined-by-worktree-agent`, which stays open.
- A `shell-runner` reply that nests its whole answer inside `stdout` still fails the read-back. The
  failure is now reported as an unreadable reply, quoted, not as "no record". That is
  `KI-BO-20261101-shell-reply-schema-admits-a-wrapped-reply`, which stays open.
