---
title: "How to see how much of the backlog can be built"
description: "Produce the buildability report with one command and read each of its figures: buildable versus startable requirements, the unbuildable reason groups, the blockers, and the report's own date and duration."
type: how-to
status: active
created: 2026-12-22
last_updated: 2026-12-22
components:
  - build_orchestration
  - documentation_system
related_docs:
  - docs/how-to/fast-lane-build.md
  - docs/acceptance-criteria/build-orchestration/BO-3500-buildable-by-any-craft/BO-3500d.yaml
related_code:
  - scripts/build_orchestration/_fl_backlog_report.py
  - scripts/build_orchestration/_fl_starting_points.py
  - scripts/build_orchestration/_fl_producibility.py
---

# How to see how much of the backlog can be built

Produce the buildability report to see, right now, how many not-yet-done requirements the fast lane can build, how many it cannot, and why.

## Prerequisites

- A checkout (or workspace) of this repository, with the shell started at its root.
- `python` on the path, and the acceptance-criteria store at `docs/acceptance-criteria/`.
- Background on the promise the report measures: [How to build with the fast lane](fast-lane-build.md), section 6 (which craft builds each requirement).

## Steps

### Step 1 — Produce the report

```bash
python scripts/build_orchestration/fast_lane.py buildability-report > /tmp/buildability-report.json
```

This is the whole command: it takes no component, craft or requirement id, and it counts the entire backlog. It prints one JSON object to stdout, so the redirect keeps it out of the terminal. (The only optional flag, `--ac-root DIR`, moves the store location; the default is `docs/acceptance-criteria`.)

The report reads the whole store once and states its own cost in `duration_seconds`. Expect it to take around a minute on the real store; the figure grows with the store, so measure it rather than trusting any number quoted here.

### Step 2 — Print the figures

```bash
python3 -I -c "import json; d=json.load(open('/tmp/buildability-report.json')); [print(k, d[k]) for k in ('produced_at','backlog_counted','buildable','buildable_records','startable','unbuildable','operator_facing_figure','duration_seconds')]; [print(g['count'], g['reason_code'], g['subject']) for g in d['groups']]; print(d['blockers'][:3])"
```

Output on 2026-12-22 (your numbers will differ; the shape will not):

```text
produced_at 2026-12-22T21:25:44+00:00
backlog_counted 4217
buildable {'count': 3235, 'share': 0.7671330329618212}
buildable_records {'count': 3235, 'share': 0.7671330329618212}
startable {'count': 945, 'share': 0.2240929570784918}
unbuildable {'count': 982, 'share': 0.2328669670381788}
operator_facing_figure startable
duration_seconds 84.6997754590011
406 capability_gap llm-expert
227 capability_gap documentation-expert
153 capability_gap architecture-diagram-author
104 capability_gap frontend-coder
25 capability_gap workflow-architect
19 capability_gap test_required: false
16 capability_gap reference-author
12 unresolvable_craft finalize-feature-workflow
6 capability_gap business-analyst
5 capability_gap how-to-author
2 capability_gap test-runner
1 capability_gap adr-author
1 capability_gap flow-author
1 capability_gap mock-data-author
1 capability_gap mockup-author
1 capability_gap research-agent
1 capability_gap test-failure-triage
1 unresolvable_craft create-ticket
[{'ac_id': 'DK-900e-4', 'starting_points_blocked': 86}, {'ac_id': 'DK-900f-3', 'starting_points_blocked': 86}, {'ac_id': 'DK-900f-4', 'starting_points_blocked': 86}]
```

### Step 3 — Read the figures

Every `{count, share}` figure is a count of requirements plus its share (a fraction between 0 and 1, so `0.2241` is 22.4%) of `backlog_counted`.

| Field | What it says |
|---|---|
| `produced_at` | When the report was produced (UTC). A report describes the backlog at that moment only; re-run it rather than reusing an old one. |
| `backlog_counted` | How many requirements were counted: every record in the store whose `work_status` is not `done`. Every share below is relative to this number. |
| `buildable` / `buildable_records` | Not-done records whose own declaration the roster can produce. The two fields hold the same figure; `buildable_records` is the name that distinguishes it from `startable`. |
| `unbuildable` | Not-done records whose own declaration the roster cannot produce. `buildable` + `unbuildable` = `backlog_counted`. |
| `startable` | Records you can point the fast lane at and get a build from. See Step 4. |
| `operator_facing_figure` | Names the field that describes what an operator experiences. Today it reads `startable`. |
| `groups` | Why the unbuildable records are unbuildable. See Step 5. |
| `blockers` | Which unbuildable records cost the most starting points. See Step 6. |
| `duration_seconds` | How long the report took to produce, measured by the report itself. |

### Step 4 — Quote `startable`, not `buildable`

`buildable_records` counts each record on its own. But pointing the fast lane at a requirement builds its whole connected set: the unfinished leaves beneath it, plus every unfinished requirement they depend on. If any one of those is unbuildable, the lane refuses the whole set. A buildable record that sits in such a set is counted in `buildable_records` yet cannot be started.

`startable` counts only the buildable records whose entire connected set is buildable. That is the number of requirements an operator can actually point at and get a pull request from, so it is the operator-facing figure and the one to quote. In the sample output, 3,235 records are buildable but only 945 are startable; the 2,290 others are held back by an unbuildable requirement in their set.

### Step 5 — Work through the unbuildable groups

`groups` lists every unbuildable record in exactly one group, keyed by `reason_code` and `subject`, largest first (ties break on `reason_code`, then `subject`). The group counts add up to `unbuildable.count`: `406 + 227 + ... + 1` is 982 in the sample output. Each group also carries the `ac_ids` of its members, which the Step 2 command leaves out; read them from the JSON file.

| `reason_code` | Meaning | `subject` is | Fix |
|---|---|---|---|
| `capability_gap` | The record names a craft that exists but is not on the run's roster, or declares `test_required: false` (the lane proves work with a passing covering test only). | The craft name, or `test_required: false`. | Add the craft to the roster (`config/fast_lane_roster.json` or a `--roster` file). Leave the record alone. A `test_required: false` record stays refused until the lane can prove work without a test. |
| `unresolvable_craft` | The record names a craft that exists nowhere in the agent registry. | The declared name. | Correct `assigned_agent` in the record. Waiting or configuring will not help. |
| `unclassifiable` | The record's declaration could not be read: `assigned_agent` is not a string, or `test_required` is not true or false. It is refused rather than guessed at. | `malformed_declaration` | Open each record in the group's `ac_ids` and fix the two fields' types (`remedy: fix-record`). |

The `unclassifiable` group is the "could not be classified" bucket. It appears only when such records exist; the 2026-12-22 sample has none. To clear one: take its `ac_ids`, fix each record's declaration, and re-run Step 1. The group shrinks by the records you fixed, and they move into `buildable` or into a more specific group.

The two refusals behind `capability_gap` and `unresolvable_craft` are described in full in [Check a set before building](fast-lane-build.md#check-a-set-before-building-the-two-refusals).

### Step 6 — Read the blockers

`blockers` is a list of `{ac_id, starting_points_blocked}`, largest first. Each `ac_id` is an unbuildable requirement, and `starting_points_blocked` is how many otherwise-buildable records cannot start because that requirement is in their connected set.

The counts overlap. One buildable record can be held back by several unbuildable requirements, so it counts against each of them. The blocker counts therefore need not sum to the gap between `buildable_records` and `startable`. Read the list as a ranking: fixing the top entry frees the most starting points, but never expect the numbers to add up.

### Step 7 — Know what the report does not do

The report is a view. It writes nothing: it reads the store once and prints. No build, commit, check or gate reads it, so a poor figure never blocks anything and a good one never unlocks anything. An individual build is still judged by the producibility check at the moment you point the lane at a requirement; the report and that check use the same verdict, so they cannot disagree.

## Verification

```bash
python3 -I -c "import json; d=json.load(open('/tmp/buildability-report.json')); print(d['buildable']['count'] + d['unbuildable']['count'] == d['backlog_counted'], sum(g['count'] for g in d['groups']) == d['unbuildable']['count'], d['operator_facing_figure'])"
```

Expected output: `True True startable`. The first `True` says buildable plus unbuildable equals the backlog; the second says the groups add up to the unbuildable count.

## Troubleshooting

1. **The command prints nothing to the terminal.** The JSON went to the file you redirected to in Step 1. Run Step 2 to read it.
2. **`No such file or directory` for `docs/acceptance-criteria`.** The shell is not at the repository root. Change to the root, or pass `--ac-root <absolute path to the store>`.
3. **The report is slow.** It reads and classifies the whole store in one pass. Check `duration_seconds` in the output instead of assuming a figure; a store that has grown takes longer.

## See Also

- [How to build with the fast lane](fast-lane-build.md) — the promise this report measures, and the two refusals behind the reason groups.
- [Build orchestration component](../architecture/components/build-orchestration.md) — architecture reference for the component.
- [Documentation Index](../INDEX.md) — navigation entry point.
