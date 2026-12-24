---
title: "KI-BO-20261222-claim-parses-the-whole-store-twice-and-outruns-the-step-limit — the fast lane's claim step walks and parses all ~6,000 AC records twice, so on a loaded host it runs past command-step-runner's 120 s foreground limit and comes back with no exit status, leaving the claimed ids in_progress"
description: "medium — `fast_lane.py claim` calls filter_already_claimed and then claim_build_set (scripts/build_orchestration/_fl_lifecycle.py), and each builds _build_ac_id_to_path_index by parsing every AC YAML with the pure-Python SafeLoader. One walk of the 6,028-record store measured 113.2 s on 2026-12-22, so a claim needs about four minutes, while fast-lane-ship.js dispatches it to command-step-runner, whose Bash call moves anything past 120 s to the background. Three of 25 claims on ac/tq-700-run-tests (2026-12-22) came back that way, with no exit status; the claim had already flipped the ids to in_progress, so the next run's claim refused them until they were reset by hand."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-24'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/README.md
  - docs/known-issues/build-orchestration/open-high-ki-bo-20261104-wrong-version-finish-fails-in-the-command-runner.md
---

# KI-BO-20261222-claim-parses-the-whole-store-twice-and-outruns-the-step-limit — the claim step outruns the command runner

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).

- **Severity:** medium. The lane halts fail-closed and commits nothing. But each halt leaves the
  build set `in_progress`. The next run's claim refuses an `in_progress` target, so an operator
  must reset `work_status` by hand before relaunching.
- **Status:** open, no AC.
- **Occurrences:** 3 claims out of 25 on `ac/tq-700-run-tests`, all on 2026-12-22.
  One `select_connected` on 2026-12-24, the lane's resolve step, with the same cause.
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-24
- **Where:**
  - `scripts/build_orchestration/fast_lane.py`:552-575, the `claim` subcommand. It calls
    `filter_already_claimed`, then `claim_build_set`.
  - `scripts/build_orchestration/_fl_lifecycle.py`. `_build_ac_id_to_path_index` (:38-62) walks
    every YAML under the store and parses each one with `_load_ac`. `filter_already_claimed`
    (:441) and `claim_build_set` (:294) each build that index, so one claim parses the whole
    store **twice** to look up two or three ids.
  - `templates/workflows-js/fast-lane-ship.js`:1062-1142. The claim command goes to
    `command-step-runner` (`CLAIM_EXECUTOR_AGENT_TYPE`) with `CLAIM_RUNNER_SCHEMA`. That agent's
    Bash call moves a command past 120 s into the background.

## Measurement

On 2026-12-22, one `_build_ac_id_to_path_index` over the workspace's store (6,028 records) took
**113.2 s**. The host was loaded at the time: a fast-lane run, a CI watcher, and under 2 GB free
on the disk. Two walks make a claim of about four minutes. A claim that ran just after that
measurement finished within the limit, which fits a warm file cache. The 22 claims that passed
earlier the same day presumably ran on a less loaded host.

## Occurrences

| Run | Build set | What came back |
|---|---|---|
| `wf_6dd85ef5-d33` (~11:48) | TQ-700f-1, -i, -ii | "exceeded the 120s foreground timeout and was moved to background task"; output empty, no exit status |
| `wf_55240d85-1ae` (~11:55) | TQ-700f-1, -i, -ii | `exit_status: -1` (the runner's sentinel); background task still not exited after about 20 minutes of checks |
| `wf_10e88b67-8fb` (22:25-22:27) | TQ-700f-2, -i | the runner backgrounded the claim and was polling it with `sleep 90` when the session ended; both ids were already `in_progress` |

| `wf_5adb2d5f-ee9` (2026-12-24) | TQ-500g-1-xxxvii | the resolve step, `fast_lane.py select_connected`, ran past 120 s; `exit_status: -1` |

The last row is another step with the same cause: `select_connected` also parses the whole store.
By hand in the same workspace it took 108 s. In a new workspace the first call took about four
minutes and the next one 37 s. Nothing was claimed yet, so nothing had to be reset. Running
`select_connected` once by hand before starting the lane avoids it.

Two walks account for about four minutes. They do not explain the 20-minute non-exit in
`wf_55240d85-1ae`, which this measurement leaves open.

## Recovery used

Check that the only change in the workspace is the `work_status` flip (`git diff`). Restore the
claimed AC files (`git checkout -- <files>`). Then relaunch, or resume the run: the resolve and
producibility steps replay from cache and the claim runs again.

## Fix direction

Not implemented.

1. **Do not parse the store to find a record.** AC files are named `<id>.yaml`, so a glob for
   the named ids finds them without parsing the other ~6,000. Or build the index once in the
   `claim` subcommand and pass it to both functions.
2. **Make the step survive a slow host anyway.** This is the same runner limit as failure (b) in
   [KI-BO-20261104-wrong-version-finish-fails-in-the-command-runner](open-high-ki-bo-20261104-wrong-version-finish-fails-in-the-command-runner.md)
   and the same fix applies: run the command with an explicit long timeout, or as a job with a
   result file the runner reads back.
3. **Release on a lost answer.** When the claim reply has no exit status, the lane should check
   which ids are `in_progress` and release the ones this run claimed, instead of leaving them for
   a person.

**Pattern:** a step that looks up a handful of records by reading all of them, run under a fixed
time limit that holds only while the collection is small and the host is idle.
