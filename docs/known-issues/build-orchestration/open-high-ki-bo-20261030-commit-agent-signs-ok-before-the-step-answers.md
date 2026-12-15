---
title: "KI-BO-20261030-commit-agent-signs-ok-before-the-step-answers — the commit phase wrote 'commit (status: ok)' with pre_commit_hooks_pass true into the ticket, and then the commit step answered hook_failed; nothing was committed"
description: "high — on ticket 04 of EPIC-OnceANamedWrongVersionIsPreparedAnd (run wf_421d69d4-549) the commit agent appended a signed-off commit comment, set agents.commit to signed_off and ticked the Sign-offs box before the shared commit step answered. The step then answered hook_failed (check-output-drift), so the ticket read as committed with no commit behind it. The drive itself caught the halt from the step's answer; a reader of the ticket alone would not."
type: reference
category: reference
status: active
created: '2026-10-30'
last_updated: '2026-10-30'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261025-template-ticket-commit-and-redrive-dead-ends.md
---

# KI-BO-20261030-commit-agent-signs-ok-before-the-step-answers

> Filed 2026-10-30. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`high`); the original grading is the
> `**Severity:**` line below.

- **Severity:** high. A phantom-done signature in the ticket record: "commit (status: ok)",
  `pre_commit_hooks_pass: true` and `agents.commit: signed_off`, with no commit.
- **Status:** open, no AC.
- **Occurrences:** 1, run `wf_421d69d4-549`, ticket 04 (TQ-500g-1-xiv), 2026-10-25.
- **First seen:** 2026-10-25 · **Last seen:** 2026-10-25

## Symptom

The ticket's last comment read `### 2026-10-25 23:59 — commit (status: ok)` with
`pre_commit_hooks_pass: true`, a commit subject and a file list. `git log` held no such commit. The
drive's journal shows the commit step's own answer: `{"status": "hook_failed", "reason_code":
"check_failed", "hook_name": "Check Output Drift (leafcutter Direction B)", ...}`, and the drive
halted with "Phase 'commit' returned a 'halt' blocker".

## Mechanism (inferred, not traced in the agent's transcript)

The commit agent wrote its sign-off (comment, frontmatter, checkbox) as part of preparing the
commit, so that the ticket file it stages already carries the sign-off, and then ran the step. When
the step refused, the agent's blocker reply reached the drive, but the ticket edits it had already
made were left in place.

## Workaround used

The coordinator appended a correction comment to the ticket and made the commit from the main loop.

## Fix direction (not decided)

The commit agent writes the "ok" sign-off only after the step answers `committed`, or rewrites it
to a blocker entry when the step refuses. A check could refuse a ticket whose latest commit entry
reads ok while `git log` holds no commit naming the ticket.
