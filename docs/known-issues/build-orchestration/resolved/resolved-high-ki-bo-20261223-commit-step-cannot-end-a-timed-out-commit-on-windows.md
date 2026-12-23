---
title: "KI-BO-20261223-commit-step-cannot-end-a-timed-out-commit-on-windows — when a supervised commit passes its time limit on Windows, the shared commit step crashes on os.killpg instead of answering step_timed_out, and the git commit and its checks keep running unattended"
description: "high on Windows (Linux and macOS have os.killpg) — observed 2026-12-23 when the checks passed the 1800 s limit, and reproduced with a stand-in child process. Cited on origin/main 7060fdb9e."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-23'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/README.md
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500a-4-vii.yaml
---

# KI-BO-20261223-commit-step-cannot-end-a-timed-out-commit-on-windows — the time limit crashes the step and leaves the commit running

> Filed 2026-12-23. Index: [build-orchestration.md](../../build-orchestration.md).

- **Severity:** high, Windows only. The caller gets a traceback instead of an answer, while the
  commit it believes ended is still running and can still write to the workspace.
- **Status:** **RESOLVED 2026-12-23** by `BO-4500a-4-x`: on Windows the step now ends the whole
  process tree with `taskkill /F /T`, falls back to `proc.kill()` when that does not succeed, and
  answers `step_timed_out`. Covered by
  `unit_tests/build_orchestration/test_bo_4500a_4_x_timed_out_commit_process_tree.py`. The fix does
  not explain the missing files described under "Seen at the same time"; that cause stays unknown.
  Original line, preserved: open. BO-4500a-4-vii is `done` and requires the step to end "the commit and every
  process it started" and answer with a timed-out reason code. Neither happens on Windows.
- **Occurrences:** 1
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-23
- **Where:** cited on `origin/main` `7060fdb9e`:
  - `templates/scripts/commit_step_base.py:194` (`_kill_group`): `os.killpg(proc.pid, signal.SIGKILL)`.
    Windows Python has no `os.killpg`, so this raises `AttributeError`. The function catches only
    `OSError`, so its `proc.kill()` fallback is never reached.
  - `templates/scripts/commit_step_base.py:210` (`run_without_input`): `start_new_session=True`,
    which creates a process group on POSIX only.

## Symptom

A supervised commit on a busy Windows 11 machine ran past `commit_time_limit_seconds` (1800). The
step ended with `AttributeError: module 'os' has no attribute 'killpg'`. The `git commit` it had
started was still running afterwards, with its checks. No commit was recorded.

## Reproduction

On Windows, call `run_without_input` with a limit of 1 second and a child that sleeps 6 seconds and
then writes a marker file. Measured 2026-12-23: `AttributeError` after 1.0 s, no marker at that
moment, and the marker present 8 seconds later. The child outlived the step.

## Seen at the same time, cause not known

About two and a half minutes after that crash, some 17,300 tracked files disappeared from the
workspace's disk within 90 seconds, in list order. Untracked files, `.git`, the index and HEAD were
untouched, and `git checkout-index -a` brought everything back. The commit left running is a
suspect, because `commit_changes.py:498` removes the private index folder when the step ends, also
after a crash, and the running commit still uses that index. This was not reproduced and no
command was caught deleting the files, so do not treat it as established.

## Workaround

After such a crash, check for a `git commit` or `pre-commit` process of the same workspace and let it
end before trying again. If tracked files are missing, compare `git write-tree` with the expected
staged content first, then run `git checkout-index -a`, which overwrites no existing file.

## Fix direction

1. End the whole process tree on Windows too, for example with a job object, or `taskkill /T /F` on
   the child's process id. `proc.kill()` alone ends only `git` and leaves the checks running.
2. Answer `step_timed_out` on every platform.
3. Remove the private index folder only once the commit has really ended.
4. **Test, run on Windows:** a child that starts its own child and outlasts the limit. The answer is
   `step_timed_out`, and neither process is alive afterwards.
