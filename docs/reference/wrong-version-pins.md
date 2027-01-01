---
title: "Reference: Wrong-Version Pins"
description: "Lookup for the wrong-version pin store: when a name goes back to the preparer, the checks every pin passes before it is used, what each verdict row names, the kept manifests, and how a pin is cleared."
type: reference
status: active
created: 2026-10-29
last_updated: 2027-01-01
components:
  - testing_quality
  - build_orchestration
related_docs:
  - docs/reference/wrong-version-runs.md
  - docs/architecture/adrs/ADR-081-wrong-version-pins-replay-replacements-per-work.md
  - docs/analysis/2026-10-23-the-wrong-version-gate-tests-a-different-guess-each-run.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261023-test-breaker-no-op-alterations.md
---

# Wrong-Version Pins

A pin is the replacement (`{path, old, new}`) a named wrong version was prepared with for one
piece of work. Later runs of that work apply the same replacement to the code as it then stands
instead of asking the preparer again (ADR-081). This page lists the checks a pin must pass before
it is used, and how a pin is cleared. Where pins live and why is in ADR-081; the result words of a
run are in [wrong-version-runs.md](wrong-version-runs.md). The problem pins solve is measured in
the [analysis page](../analysis/2026-10-23-the-wrong-version-gate-tests-a-different-guess-each-run.md).

## When a name goes back to the preparer (TQ-500g-1-xii)

`list --work-key` sends a name to the preparer only when one of three things is true; every other
owed name is rebuilt from its pin and its decision reads `pinned`:

| Trigger | Decision on the row |
|---|---|
| The work holds no pin for the name (a new name) | `prepared: not pinned` |
| The pinned old text no longer occurs exactly once in the current file | `re-prepared: target changed` (or another failed check below) |
| The name's wording changed beyond trim and case | treated as a new name: `prepared: not pinned` |

- **Lookup is by trim and case-fold only** (`_wvr_scope.norm_name`). A change of case or of
  surrounding spaces keeps the pin; a change of inner wording or punctuation does not. A name is
  never matched to a pin by entry position or similarity.
- **The row and the manifest carry the name as the requirement now spells it**, not as the pin
  stored it.
- **A pin no run owes any more is left in the store untouched.** Nothing but the reset command
  removes a pin.
- **A pin with several replacements** is judged in order, each against the result of the one
  before.

## Checks before a pin is used (TQ-500g-1-xiii)

Every pinned candidate is checked against the code as now written, in the plan step
(`scripts/build_orchestration/_wvp_plan.py`, checks in `_wvp_checks.py`), before the preparer is
dispatched and before any wrong version runs. The first failure wins, in this order:

| Order | Check | Reason on the row |
|---|---|---|
| 1 | Paths: the file is still in scope for that name, and passes the writer's path rules | `not in scope`, or the writer's own refusal wording |
| 2 | Old text occurs exactly once, each replacement against the result of the one before | `old text found N times`, or `target changed` when not found |
| 3 | The applied result differs from the file as written | `changes nothing` |
| 4 | The altered `.py` file executes as a module in a child interpreter | `did not load` |
| 5 | A test whose own entry names the candidate runs a changed line (one traced pytest run, at most) | `changes no line the tests naming it run` |

- **A pin that fails is neither applied nor dropped.** Its decision reads `re-prepared: <reason>`,
  the name goes to the preparer, and the earlier pin stays byte for byte as it was until a
  re-preparation passes every check and replaces it.
- **A re-preparation that cannot be made or also fails** reports the name unfinished with the
  failed check named first in its reason, never as caught or survived.
- **Check 4 never uses `git stash`.** It applies and puts back through the runner's journalled
  apply-and-put-back, so the file is byte for byte as written afterwards.
- **A pin that only fails in the run** (`did_not_load`, `not_applied`, `not_executed`) records
  `failed_check: {check, files_sha256}`. The next plan treats it as failing that check until the
  bytes of its files change.
- **A fresh preparation** (a name with no pin) is held to the same checks and becomes its pin only
  when it passes all of them. This is what refuses a pinned no-op, the round-III naive-chain
  survivor in the analysis page: checks 3 and 5.

## What each verdict row names, and the kept manifests (TQ-500g-1-xv)

Every verdict row carries three keys beside `test`, `wrong_version`, `result`, `blocking` and
`detail`, copied by the runner from that wrong version's own manifest entry (never derived):

| Key | Value |
|---|---|
| `alteration_id` | `sha256:` and 16 hex digits over the replacements alone, so a change elsewhere in the file keeps it and a different `new` text changes it; for "the fix undone", a hash over the base content it puts back |
| `source` | `prepared: not pinned`, `pinned`, `re-prepared: <check>`, or `fix undone` |
| `replacements` | the applied `{path, old, new}` list (null for "the fix undone") |

Rows of two runs of the same work compare directly: the same `alteration_id` means the same
alteration was judged.

**Earlier manifests are kept.** The write step's first action moves the manifest and copies an
earlier run left into `<git-dir>/leafcutter/work/<work-key>/history/<NNNN>/` (one more than the
highest number there), manifest first. A move that fails stops the step with no new manifest, and
never leaves the earlier manifest at the current path. The runner reads only the current path; it
never falls back to `history/`.

## Clearing a pin (TQ-500g-1-xvi)

```
python scripts/build_orchestration/wrong_version_writer.py reset --work-key <key> [--name "<must_catch name>"] [--trigger operator|build-run] --test-root <root>
```

- **With `--name`**, only that name's pin of that work is cleared, matched by trim and case-fold
  (the plan's own lookup). **Without it**, every pin of that work is cleared.
- **Clearing leaves a reset marker** (`reset: true`, `cleared_alteration_id`) in place of the pin,
  written atomically. Only `<git-dir>/leafcutter/pins/<work-key>.json` of the named work changes:
  no other work's pins, no kept manifests, current manifest, copies or working tree.
- **The next plan sends the name to the preparer** with the decision
  `re-prepared: pin reset by the operator` (`... by the build run` after a build run's reset); a re-preparation that passes every check replaces the
  marker.
- **Output:** one JSON object `{work_key, cleared: [{name, alteration_id}], not_pinned: [name], error}`.
  A name the work holds no pin for clears nothing and is listed under `not_pinned`. Exit 0 whenever
  the step ran; exit 1 when the work key, git directory or pin file cannot be used.
- **Nothing else clears a pin**, with the one exception below: not list, write, pin or finish, not `wrong_version_runner.py
  recover` or the put-back after a cut-short run, not a new or resumed workflow, not a code change.
  A reset made while a gate run of the same work is in progress takes effect from the next run.

### The one exception: a build run (DK-900b-1-xvi)

The Python build run may clear one stored wrong version itself, with `reset --name` and
`--trigger build-run` (the default is `operator`). All of these must hold:

- The preparer prepared that replacement in this run. A declared replacement, a pin from another
  run and a pin someone else put there are never cleared.
- No test noticed this same alteration at two checks under different drafts of the tests, and the
  run is about to give the tests back to the test writer. Another alteration of the same name
  starts the count again.
- The run has not cleared this wrong version before. The limit is one per wrong version and run,
  also after the run is continued.

The marker of such a reset also holds `triggered_by: build-run`; the operator's marker and the
command's output are unchanged. The run then asks the preparer again, tells it for that name the
earlier alteration and that the tests passed with it, and checks the new one as usual. A further
name without a stored form at that moment is asked for in the same reply. If the
reset or the preparation fails, the run stops, the name does not count as noticed, and a continued
run takes up the same step. A question about a wrong version prepared this way shows both
alterations.

## Declared replacements (TQ-500g-1-xvii)

A `test_spec` entry may carry an optional `declared_replacements` field: the exact replacement for
a wrong version named in its own `must_catch`. The decision and its alternatives: ADR-082. (The
field belongs in the `test_spec` table of [ac-schema.md](ac-schema.md); that page is over its
length limit, so the field is described here.)

**Shape.** An object whose keys are `must_catch` names of **the same entry**, spelled exactly as
that entry spells them; each value is a **non-empty** list of `{path, old, new}` objects. `path`
and `old` need at least one non-whitespace character; `new` may be empty; no other key is allowed
inside a replacement, and any other unknown `test_spec` key is still refused. Replacements apply
in list order, each against the result of the one before. A key the entry's `must_catch` does not
list is refused, and the `check-ac-schema` error names the entry and the name. The checks live in
`scripts/ac_store/_ac_schema_test_spec_validators.py` (run by `validate_ac_schema.py` and the
hook); `config/ac_store_schema.json` carries the property too, but the hook does not enforce that
file alone.

- **Precedence is declared > pinned > prepared.** A declared name is never sent to the preparer
  (`list` decides it `declared`); its pin is neither applied, changed nor cleared while the
  declaration exists, and the declaration is never written to the pin store. Once the declaration
  is removed, the pin is planned again through every pin check.
- **A declaration is checked like a pin** (the checks above) and by the writer's path refusals. A
  failure makes the name unfinished (`could_not_prepare`) with the reason
  `declared on <ac_id>, entry <entry name>: <failed check>`, with no fallback to the pin or the
  preparer. Two entries declaring different replacements for one name make it unfinished;
  identical declarations count as one.
- **Rows say so.** The manifest entry and every result row for the name carry source `declared`
  and `declared_by` (`[{ac_id, entry}]`).
- `generate_ticket_from_ac.py` does not copy the field onto the ticket.
