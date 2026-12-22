---
title: "KI-BO-20261222-wrong-versions-of-security-code-cannot-reach-the-gate — when the work under test is a security guard, every wrong version removes that guard, the platform flags test-breaker's reply as a security weakening, and command-step-runner declines the finish step that carries it, so the fast lane cannot ship any change to security code"
description: "high — run wf_7d736c0d-ece (BO-4500c-2, templates/scripts/open_pr.py), 2026-12-22: test-breaker prepared 16 wrong versions that each drop a guard (skip the account check, stop clearing GH_TOKEN/GITHUB_TOKEN, push before the account check); its output was flagged '[Security Weaken]' and command-step-runner declined fastlane-wv-finish, whose heredoc inlines that reply (fast-lane-ship.js:1758-1763). The run halted and released its claims. Not intermittent: any work whose subject is a security guard produces this content by design."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261104-wrong-version-finish-fails-in-the-command-runner.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261030-wrong-version-gate-stops-under-auto-mode-and-on-slow-test-files.md
---

# KI-BO-20261222-wrong-versions-of-security-code-cannot-reach-the-gate — security work cannot pass the fast lane's wrong-version step

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`high`); the original grading is the
> `**Severity:**` line below.

- **Severity:** high. A whole class of work (any change whose subject is a security guard) cannot
  ship through the fast lane. The halt comes after code and tests are done and green. No wrong
  verdict: the step fails closed.
- **Status:** open, no AC.
- **Occurrences:** 1. `wf_7d736c0d-ece`, `BO-4500c-2` (shared review step,
  `templates/scripts/open_pr.py`).
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where** (`templates/workflows-js/fast-lane-ship.js` at `origin/main` `e50387fe0`; the
  deployed copy has other line numbers, about `:2130`):
  - `:1753` — test-breaker is dispatched; its whole reply becomes `wvReply`.
  - `:1758-1763` — `fastlane-wv-finish`:
    `wrong_version_gate.py finish ... --reply - ... <<'WV_REPLY_EOF'` with `wvReply` inline.
  - `:1733-1738` — `wvStep()` sends that command to `command-step-runner`.

## Symptom

test-breaker prepared 16 wrong versions of `open_pr.py`. Each removes one guard: skip the account
check, stop clearing `GH_TOKEN`/`GITHUB_TOKEN`, push before the account check. That is what a
wrong version of guard code must be. The platform flagged test-breaker's output `[Security
Weaken]`. command-step-runner then declined `fastlane-wv-finish`, the command whose heredoc
carries that text, and the lane halted at `wrong_version_step: finish` and released its claims.

## How it differs from the earlier entries

`KI-BO-20261104-wrong-version-finish-fails-in-the-command-runner` (failure c) and
`KI-BO-20261030-wrong-version-gate-stops-under-auto-mode-and-on-slow-test-files` (symptom 1)
record the same decline as an occasional runner failure on scorer and test code. This entry
is the case where it is **certain**: when the code under test is a security guard, every
wrong version weakens security, so no rerun can pass. Fixing the earlier entries' quoting and
timeout parts does not help here; only fix 1 of `KI-BO-20261104` (reply in a file) addresses
it.

## Detection

A halt with `failing_phase: wrong-version`, `wrong_version_step: finish`, a decline or
`unparseable reply` in the detail, on work whose declared files are auth, token or permission
code. The journal shows the `[Security Weaken]` flag on the test-breaker step.

## Workaround

Apply the wrong versions by hand to a copy outside the workspace and run the guarding tests
against each. Done for this run: 17 wrong versions (the 16 test-breaker prepared, plus one
that reverts a review fix), all caught (PR #1545). Then commit and open
the PR by hand.

## Fix direction (not a decision)

Apply the wrong versions deterministically, so the mutant text never passes through an LLM
command step: write test-breaker's reply to a file in the run's scratch area and have
`wrong_version_gate.py finish` read it from that path. The command the runner sees is then a
short line with no code edits in it. Do **not** fix this by telling the runner to ignore safety
warnings. Size ratchet: see `KI-BO-20260930-fast-lane-ship-is-649-lines-over-and-cannot-grow`.

**Pattern:** a gate whose input is, by design, harmful-looking text, routed through a step that is
screened for harmful-looking text.
