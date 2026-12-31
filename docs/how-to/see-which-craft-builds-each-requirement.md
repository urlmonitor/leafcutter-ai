---
title: "How to see which craft builds each requirement"
description: "Ask which crafts a fast-lane run can produce, see the per-member dispatch plan for a build set, and tell the two refusals (unresolvable_craft, capability_gap) apart before building."
type: how-to
category: how-to
status: active
created: 2026-12-22
last_updated: 2026-12-23
components:
  - build_orchestration
related_docs:
  - docs/how-to/fast-lane-build.md
  - docs/architecture/adrs/ADR-086-moving-every-route-onto-langgraph.md
  - docs/architecture/diagrams/c3-042-build-set-craft-routing-sequence.md
  - docs/architecture/components/build-orchestration.md
---

# How to see which craft builds each requirement

Each requirement in a fast-lane build set is handed to the **craft** (agent) that
its AC record declares in `assigned_agent`. The crafts a run can dispatch are not
hard-coded: they are read from one declared roster, `config/fast_lane_roster.json`
(or a run-scoped roster file you pass with `--roster`). Today that roster lists
`python-coder` and `test-writer`.

This guide covers:

1. [What exists today](#what-exists-today-and-what-does-not)
2. [Ask which crafts a run can produce](#ask-which-crafts-a-run-can-produce)
3. [See the plan for a set of requirements](#see-the-plan-for-a-set-of-requirements)
4. [Check a set before building: the two refusals](#check-a-set-before-building-the-two-refusals)

For the build loop itself, see [How to run the fast-lane build loop](fast-lane-build.md).

---

## What exists today, and what does not

The per-member plan, the roster query and the two refusals below are
framework-neutral Python steps (CLI subcommands of
`scripts/build_orchestration/fast_lane.py`, per
[ADR-086](../architecture/adrs/ADR-086-moving-every-route-onto-langgraph.md)
section 4.1). The running `fast-lane-ship.js` route is unchanged: it still
dispatches only `test-writer` and `python-coder`. Routing other crafts (for
example documentation or diagram crafts) inside one run arrives with the
ADR-086 graph route. Do not expect a mixed-craft run from `/fast-lane-build`
yet; use the commands below to see how a set would be routed and why a member
is refused.

---

## Ask which crafts a run can produce

Run this before starting a build. It reads the roster and builds nothing:

```bash
python scripts/build_orchestration/fast_lane.py roster
```

Output: `{"crafts": ["python-coder", "test-writer"]}`. Pass
`--roster <file>` to ask about a run-scoped roster instead of the shipped one.

---

## See the plan for a set of requirements

Pass the resolved build set (the ids `select_connected` prints) as a
comma-separated list:

```bash
python scripts/build_orchestration/fast_lane.py dispatch_plan \
  --ac-ids BO-2400f-1 --ac-root docs/acceptance-criteria
```

Output (one entry per member, in the order given):

```json
{"roster": ["python-coder", "test-writer"], "default_producer": "python-coder", "members": [{"ac_id": "BO-2400f-1", "craft": "python-coder", "source": "default"}]}
```

**A requirement that declares no craft** (no `assigned_agent`) is routed by the
standing default, the roster's `default_producer` (`python-coder` today), and its
entry carries `"source": "default"`. A requirement that names a craft carries
`"source": "declared"`, so the two stay distinguishable. The plan only reads the
AC store; it never writes it.

---

## Check a set before building: the two refusals

Run the producibility check on the same set. It exits 0 when every member can be
produced and 1 otherwise, naming each member that cannot:

```bash
python scripts/build_orchestration/fast_lane.py check_producibility \
  --ac-ids BO-3500a-4 --ac-root docs/acceptance-criteria
```

Each refusal entry carries a `reason_code` and a `remedy`. Two different
situations are kept apart so you can match the refusal you meet to the right fix.

### Refusal 1: the declared name is no craft here (`unresolvable_craft`)

- **Cause.** The requirement's `assigned_agent` names something that no agent in
  the project's agent registry (`config/agent_registry.json`) has, usually a typo
  or a retired name. No amount of waiting or configuration makes it buildable.
- **Reason code / remedy.** `reason_code: "unresolvable_craft"`,
  `remedy: "fix-record"`.
- **Fix.** Correct `assigned_agent` in the AC record to a real craft.

Example: a record declaring `documentaton-expert` (misspelled) gives
`"reason_code": "unresolvable_craft", "remedy": "fix-record"`.

### Refusal 2: the craft exists but this run lacks it (`capability_gap`)

- **Cause.** The requirement names a craft the project has (it is in the agent
  registry) but the run's roster does not include it. For example
  `BO-3500a-4` declares `documentation-expert`, which is registered but not on
  the shipped roster. A requirement declaring `test_required: false` also gets
  this refusal, because the roster proves work with a passing covering test only.
- **Reason code / remedy.** `reason_code: "capability_gap"`,
  `remedy: "add-capability"`.
- **Fix.** Add the craft to the run's roster (a roster file passed with
  `--roster`, or `config/fast_lane_roster.json`). Do not edit the record: its
  declaration is correct. Re-run the check with `--roster <file>` to confirm the
  craft reason is gone. A member that also declares `test_required: false` (as
  `BO-3500a-4` does) stays refused for that second reason until the lane can prove
  work without a test.

Both refusals happen before anything is claimed or dispatched, and nothing is
substituted: a refused member is never quietly handed to a different craft.

**`dispatch_plan` refuses the same way.** `dispatch_plan` also refuses (exit 1)
when a member's craft is not on the roster, and it labels the refusal by the same
rule: a registered craft gives `capability_gap` / `add-capability`, an unknown name
gives `unresolvable_craft` / `fix-record`. Its refusal entry carries `ac_id`,
`declared_producer`, `reason_code` and `remedy`.

---

## See Also

- [How to run the fast-lane build loop](fast-lane-build.md) — the lean
  test-writer → coder loop these crafts feed.
- [C3 sequence — routing a build set to its declared crafts](../architecture/diagrams/c3-042-build-set-craft-routing-sequence.md) —
  the plan, the roster and the refusals as a sequence.
- [Build orchestration component](../architecture/components/build-orchestration.md) —
  architecture reference for the `build_orchestration` component.
