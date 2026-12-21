---
title: "ADR-070 Amendment 1 — How /plan-feature's pause-store steps apply the reply rule"
description: "Full text of Amendment 1 (2026-11-05) to ADR-070. It is part of ADR-070, not a separate ADR. /plan-feature's pause-store steps go to shell-runner as one plain command each. Reads keep a bounded retry, the write is always read back, a failed pause ends pause_persist_failed or pause_record_unreadable rather than error, and a failed clear is stated in the run's result instead of ending the run."
type: "adr"
status: "active"
created: "2026-11-05"
last_updated: "2026-11-05"
deciders:
  - BrainCandy
components:
  - build_orchestration
  - ac_driven_dev
related_docs:
  - docs/architecture/adrs/ADR-070-shell-runner-runs-workflow-shell-commands.md
  - docs/architecture/adrs/ADR-024-interactive-pause-resume.md
  - docs/acceptance-criteria/ac-driven-dev/ACD-1300-autonomous-delivery/ACD-1300e-3.yaml
  - docs/acceptance-criteria/ac-driven-dev/ACD-1300-autonomous-delivery/ACD-1300e-3-ii.yaml
  - docs/acceptance-criteria/ac-driven-dev/ACD-1300-autonomous-delivery/ACD-1300e-3-iii.yaml
  - docs/acceptance-criteria/ac-driven-dev/ACD-1300-autonomous-delivery/ACD-1300e-3-iv.yaml
  - docs/acceptance-criteria/ac-driven-dev/ACD-1300-autonomous-delivery/ACD-1300e-3-v.yaml
  - docs/acceptance-criteria/ac-driven-dev/ACD-1300-autonomous-delivery/ACD-1300e-3-vi.yaml
  - docs/acceptance-criteria/ac-driven-dev/ACD-2100-entry-point-unblocked/ACD-2100c-3-ii.yaml
  - docs/acceptance-criteria/ac-driven-dev/ACD-2100-entry-point-unblocked/ACD-2100a-4.yaml
  - docs/known-issues/build-orchestration/resolved/resolved-high-ki-bo-20261022-pause-persist-failed-at-gate-ba-in-a-maker-workspace.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261101-plan-feature-script-steps-declined-by-worktree-agent.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261104-shell-runner-yields-to-the-relayed-user-request.md
related_code:
  - templates/workflows-js/_shared/pause-store.js
  - templates/workflows-js/_shared/workspace-answer.js
  - templates/workflows-js/plan-feature.js
  - scripts/pause_store.py
  - scripts/build_shared_blocks.py
---

# ADR-070 Amendment 1 — 2026-11-05 — How /plan-feature's pause-store steps apply the reply rule

> This is the full text of an amendment to
> [ADR-070: One Narrow shell-runner Runs Workflow Shell Commands, and a Reply That Is Not a Result Ends the Run](../../ADR-070-shell-runner-runs-workflow-shell-commands.md).
> It is part of ADR-070, not a separate ADR, and has no ADR number of its own. It is kept in
> its own file so that ADR-070 stays within the doc-length limit.

| Field | Value |
|---|---|
| Amends | §5.2 and §5.3 (a reply that is not a result ends the run), for `/plan-feature`'s pause-store steps only. §1–§4, §5.1, §5.4 and §6 are unchanged. |
| Status | Proposed. BrainCandy decided to record these refinements as an amendment; promoting it to Accepted is BrainCandy's step. |
| Date | 2026-11-05 (decided 2026-11-04) |
| Deciders | BrainCandy, at the final gate of `/plan-feature` run `pf-entry-pause-20261104` (2026-11-04): record the four refinements the IT PO flagged as an ADR-070 amendment |
| Driven by | [`ACD-1300e-3`](../../../../acceptance-criteria/ac-driven-dev/ACD-1300-autonomous-delivery/ACD-1300e-3.yaml) and its children `ACD-1300e-3-ii` to `-vi`. Related: KI-BO-20261022, KI-BO-20261101, KI-BO-20261104-shell-runner-yields-to-the-relayed-user-request |
| Supersedes this ADR? | No. `shell-runner` stays the executor (§2.3), no charter changes (§3), and every other workflow shell step keeps §5 as written. |

## Context

ADR-070 sends every workflow shell step outside the fast lane to `shell-runner` (§2.3). It
ends the run on any reply that is not a result (§5.2), and after such a reply it allows no
later step and no second attempt (§5.3). `ACD-1300e-3` applies this to the pause record of
`/plan-feature`. Those steps used to go to `worktree-agent`, which declines them because its
charter covers creating and removing workspaces only. The results were a pause that ended
`pause_persist_failed` and could not be resumed
([KI-BO-20261022](../../../../known-issues/build-orchestration/resolved/resolved-high-ki-bo-20261022-pause-persist-failed-at-gate-ba-in-a-maker-workspace.md)),
a declined look-up that only a retry rescued, and a declined clear that left a stale record
with only a log line
([KI-BO-20261101](../../../../known-issues/build-orchestration/open-low-ki-bo-20261101-plan-feature-script-steps-declined-by-worktree-agent.md)).

`ACD-1300e-3` first chose `command-step-runner` plus a charter change (2026-10-16). It was
amended to `shell-runner` on 2026-11-04, because §2.2 reserves `command-step-runner` for the
fast lane's own command steps and §3 changes no charter. `shell-runner` is the executor §2.3
names, so no charter changes.

There are seven pause-store steps: the write (`pause-persist`) and its read-back
(`pause-persist-verify`), the look-up (`peek-pause-record`), the resume read
(`read-pause-record`), the leftover-record scan (`orphan-scan-pause-record`), the clear
(`clear-pause-record`) and its read-back (`clear-pause-record-verify`). Applying §5.2–§5.3 to
them word for word would undo four things the route already relies on:

1. [`ACD-2100c-3-ii`](../../../../acceptance-criteria/ac-driven-dev/ACD-2100-entry-point-unblocked/ACD-2100c-3-ii.yaml)
   retries a read that returns no readable record. §5.3 forbids sending the same command again.
2. [`ACD-2100a-4`](../../../../acceptance-criteria/ac-driven-dev/ACD-2100-entry-point-unblocked/ACD-2100a-4.yaml)
   makes the read-back decide whether a pause exists. §5.3 forbids that read-back after a
   declined write.
3. The route ends a failed pause with its own statuses, `pause_persist_failed` and
   `pause_record_unreadable`, both in its `TERMINAL_GATE_STATUSES`. §5.2 says `error`.
4. The clear runs inside the gate resolver, before the caller commits the stage the person
   has just approved. Ending the run there would leave that approved stage uncommitted, the
   outcome KI-BO-20261101 records for another declined step.

The IT PO proposed four refinements in the ACs and flagged each one for the person.
[KI-BO-20261104-shell-runner-yields-to-the-relayed-user-request](../../../../known-issues/build-orchestration/open-low-ki-bo-20261104-shell-runner-yields-to-the-relayed-user-request.md)
shows that `shell-runner` also declines, intermittently, so the refinements matter in practice.

## Decision

**A1.1 — Scope.** This amendment applies only to the pause-store steps of
`templates/workflows-js/plan-feature.js`. They MUST go to `shell-runner`. §5.1 applies to them
unchanged: every reply MUST pass `shellStepReply()` before any of its fields is used. A1.3 to
A1.6 replace §5.2–§5.3 for these steps only. Out of scope, and unchanged by this amendment: the
pause-store calls of `finalize-feature.js`, which still go to `status-checker`, and the
stage-end script steps of `plan-feature.js` (rule check, test design, approval holds,
hand-back findings), which still go to `worktree-agent` through `scriptStepAgentId`
(`tickets/00_inbox/TICKET-20261021-PlanFeatureScriptStepsToShellRunner.md`).

**A1.2 — Mechanism.**

- *One plain command per step.* Each step MUST be one `shellStepDispatch()` call to
  `shell-runner` with the shared reply schema. It carries one command:
  `python "<ws>/.leafcutter/scripts/pause_store.py" --store-dir "<ws>/.leafcutter/paused_runs" <subcommand> --run-id <run_id> ...`.
  `<ws>` is the accepted maker answer's `workspace_path`, computed in the workflow body, with
  forward slashes and no trailing slash. Both paths are absolute and double-quoted. The command
  has no `cd`, chaining, substitution or inline variable (§1.3). The run id is passed as a bare
  word when it holds only letters, digits, `.`, `_` and `-`. Otherwise it is double-quoted, with
  `"`, `$`, backtick and `\` escaped. When no workspace is known, nothing is sent.
- *The record as one encoded argument (`ACD-1300e-3-iii`).* `pauseAtGate()` MUST pass the
  record, which keeps the request text, as one `--record-encoded` argument. It applies
  `JSON.stringify`, then `encodeURIComponent`, then percent-escapes `!`, `'`, `(`, `)`, `*` and
  `~`. The argument holds only letters, digits, `-`, `_`, `.` and `%`. `pause_store.py write`
  MUST decode it strictly. A `%` not followed by two hex digits, or invalid UTF-8, exits 1 with
  `{"ok": false, "error": ...}` on stdout and the reason on stderr, and stores nothing.
  `--record` (raw JSON) stays for other callers. A record that cannot be encoded ends the pause
  `pause_persist_failed`, and nothing is sent.
- *One shared block.* The code MUST live in one tracked source,
  `templates/workflows-js/_shared/pause-store.js`. `scripts/build_shared_blocks.py` fills it in
  between the `// PAUSE-STORE-START` and `// PAUSE-STORE-END` markers of `plan-feature.js`,
  after the WORKSPACE-ANSWER block whose helpers it calls. §6.4 applies to this pair: the build
  fills it from the source and fails on a pair that already holds text. `resolveGateInner()`,
  which applies the answer, stays in `plan-feature.js`.

**A1.3 — Reads keep the bounded retry, even after a decline (refinement a).** Every read of
the pause store (the look-up, the resume read, the leftover-record scan and both read-backs)
MUST go through `readPauseRecordWithRetry()`. It sends `pause_store.py read` up to three times,
labelled `<base>`, `<base>-retry-1` and `<base>-retry-2`. Each time it sends the same command
to `shell-runner`. It retries any reply whose stdout does not parse to an object with a boolean
`exists`, a decline included. No attempt goes to another agent or runs another command. This
departs from §5.3 for these reads only. The write and the clear MUST each be sent once.

**A1.4 — The write is always read back (refinement b).** `pauseAtGate()` MUST send the
read-back (`pause-persist-verify`, retried as in A1.3) after every write reply: a result, a
failed result, a decline or an unreadable reply. The read-back decides (`ACD-2100a-4`). The
run reports `paused_awaiting_input` when the read-back returns `exists: true`, and
`pause_persist_failed` otherwise. This departs from §5.3 for this one read. A write whose reply
was lost but whose record is on disk therefore ends as waiting.

**A1.5 — A failed pause keeps the route's statuses (refinement c).** A failed pause MUST end
with `pause_persist_failed` (the read-back did not find the record) or
`pause_record_unreadable` (a look-up, resume read or leftover-record scan got no readable
record after its attempts). It MUST NOT end with §5.2's `error`.

- The `pause_persist_failed` message (`ACD-1300e-3-iv`) names the run id and the gate. It
  quotes the write's own reply, up to 2 KB, as exactly one of four causes: exit 0 (the write
  reported success, with its stdout), a non-zero exit (the store write failed, with stderr and
  stdout), a decline (the step `pause-persist`, the declining agent, its quoted reason, and that
  the write was not run), or anything else (the reply as received). It then states the
  read-back separately: no record was found, or its reply could not be read. It says the
  drafted criteria are on disk, not committed and unchanged, and that the run cannot be resumed
  until a pause is recorded.
- The `pause_record_unreadable` message after a declined look-up (`ACD-1300e-3-v`) names the
  declined step and the agent, and quotes its reason. It says the record was not examined and
  is still on disk, that the answer was not applied and nothing was re-authored or recorded,
  and that the resume can be started again with the same answer. Any other failure gets the
  route's "could not be read" text, which does not quote the reply.

**A1.6 — A failed clear does not end the run (refinement d).** When a resumed run moves past a
gate with any answer except `edit`, `resolveGateInner()` MUST send `clear-pause-record` once.
It sends `clear-pause-record-verify` only when the clear returned exit 0 and `{"ok": true}`.
The record counts as cleared only when that read-back returns `exists: false`. In every other
case (a declined clear, a non-zero exit, an unreadable reply, or a read-back that still finds
the record or cannot be read) the run MUST continue past the gate as it would after a
confirmed clear. The clear MUST NOT be sent to another agent, and nothing else deletes the
record. This departs from §5.2–§5.3 for this one housekeeping step.

The run's result MUST state that the record was not cleared (`ACD-1300e-3-vi`). The statement
names the run and says what went wrong: the step and the declining agent with its quoted
reason, the clear's exit status and output, the unreadable reply, or what the read-back found.
It gives the record's location, `<ws>/.leafcutter/paused_runs/<run_id>.json`.
It says the record still names a gate the run has passed, and that it can be deleted once
nothing is waiting on the run. The code logs the statement as a `[plan-feature][WARNING]`
line. The `resolveGate()` wrapper adds it, as `pause_record_note` and to `message`, to every
later result it returns with a `TERMINAL_GATE_STATUSES` status. Gaps 1 and 2 below say where
this falls short of the run's result.

## Consequences

**Positive.** The pause-store steps reach an executor whose charter covers them, and no
charter changes. A read that is declined once is tried again, so one intermittent decline no
longer ends a resume. A write whose reply was lost, but whose record is on disk, ends as
waiting. A failed pause names which of four causes it was, instead of discarding the write's
reply. A failed clear no longer costs the person an approved stage.

**Negative.** §5.2–§5.3 now have an exception that a reader of §5 alone will not see. The
Status row and the note under §5.3 in ADR-070 point here. A read can cost three dispatches. A
declined write or clear is not retried, so an intermittent decline still ends a pause as
`pause_persist_failed`, or leaves a stale record that names a passed gate until someone deletes
it.

**Open gaps in the code.** These are differences found on 2026-11-05 between the code in the
`fastlane/acd-1300e-3` working tree and the refinements above or their driving ACs. None of them
is decided here.

1. *(d)* The not-cleared statement reaches only results that `resolveGate()` returns with a
   terminal gate status. A run that then finishes with the final gate's `ok` result, or ends
   `error`, `undetermined` or cancelled, carries it only in the log line. A resume at
   `final-gate` whose clear is declined is such a run. The `_clearVerifyFailed` flag set on the
   gate decision does not reach the run's result either.
2. *(d)* A later pause of the same run overwrites the record (`pause_store.py write` replaces a
   record whose `gate_id` differs), but the statement is not withdrawn. The later
   `paused_awaiting_input` result still says the record names the passed gate.
   `ACD-1300e-3-vi` says a later pause withdraws it.
3. *(b)* The read-back checks only `exists === true`. It does not check that the record is the
   one just sent (`ACD-1300e-3-iii` asks for every field, with the same value), that it is not
   stale, or its `gate_id`. So when a clear has failed (A1.6) and a later write of the same run
   is declined, the read-back finds the leftover record and reports `paused_awaiting_input` at
   the new gate, which that record does not name.
4. *(c)* When the read-back is the step that was declined, the `pause_persist_failed` message
   says only that its reply could not be read. It does not name that step, the agent or the
   reason.
5. *(a, c)* `readPauseRecordWithRetry()` keeps only the last attempt's failure. The declined
   form appears only when the last attempt was declined. `ACD-1300e-3-v` asks that a message
   for attempts that returned different kinds of reply report what each one returned.
6. No `[plan-feature][WARNING]` line is logged for a failed pause or a failed look-up, which
   `ACD-1300e-3-iv` and `-v` ask for. Only the clear logs one.
7. *(mechanism)* The paths hard-code `.leafcutter`, where `ACD-1300e-3-ii` names
   `<output_root>`. An unsafe run id is escaped, where `ACD-1300e-3-ii` says a value that
   cannot be made inert stops the step with a named error.

**Operational.** The deployed `.claude/workflows/plan-feature.js` is rebuilt by
`python scripts/build.py` and never hand-edited. A hand-filled PAUSE-STORE pair fails the
build. The tests are `unit_tests/workflows/test_acd_1300e_3*.py` and
`unit_tests/scripts/test_acd_1300e_3_iii_pause_store.py`. A stale record named by the
not-cleared statement is removed by a person once nothing is waiting on the run.

## Alternatives

- **Retry the write and the clear as well.** Not taken, and left open as a possible
  follow-up. Both are idempotent: a write for the same run and gate is a no-op, and clearing an
  absent record is success. A retry would ride out intermittent declines such as
  KI-BO-20261104's. It needs a further change to §5.3, which this decision does not make.
- **Apply §5.2–§5.3 as written.** Rejected. A declined read would end a resume on its first
  attempt, undoing `ACD-2100c-3-ii`. A declined write would end the run before its read-back
  could find a record that is on disk (`ACD-2100a-4`). A declined clear would end the run
  before the caller commits the stage the person approved (KI-BO-20261101). The route's callers
  would get `error` instead of the two statuses they act on.
- **`command-step-runner` plus a charter change** (`ACD-1300e-3`'s choice of 2026-10-16).
  Rejected on 2026-11-04. §2.2 keeps `command-step-runner` for the fast lane's own command
  steps, and §3 changes no charter.
- **Record this as a new ADR.** Not chosen. BrainCandy decided on 2026-11-04 to record the
  refinements as an amendment. They set how ADR-070's reply rule applies to one route's steps
  and do not compete with it, so a separate record would leave readers two ADRs to reconcile.
