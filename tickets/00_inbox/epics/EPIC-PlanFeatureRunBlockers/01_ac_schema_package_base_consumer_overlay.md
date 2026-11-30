---
title: "The AC schema a consumer enforces always carries every field the package agents write"
status: todo
components:
  - ac_store
  - commit_guardian
created: '2026-11-30'
last_updated: '2026-11-30'
depends_on: []
priority: high
roadmap_phase: phase_1
advances_current_outcome: true
change_target: code
risk_surface: contract_boundary
complexity: medium
requires_adr: false
requires_diagram: false
tags:
  - plan-feature
  - ac-store
  - consumer-install
  - schema-drift
files_touched:
  - scripts/ac_store/_ac_schema_merge.py
  - scripts/ac_store/validate_ac_schema.py
  - templates/scripts/commit_guardian/_ac_schema_loader.py
  - scripts/build_phases_ac_store.py
  - unit_tests/ac_store/test_ac_schema_consumer_overlay.py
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

# 01: The AC schema a consumer enforces always carries every field the package agents write

## Actor / Goal
In order to commit the output of the it-po and test-designer agents in a consumer install, we need
both AC validators to enforce the package schema's field set with the consumer's own adaptations
laid over it, so that a consumer's forked `config/ac_store_schema.json` can no longer silently freeze
the field set while the agent templates move on.

## Context
Source: [TICKET-20261130-PlanFeatureRunBlockers.md](./TICKET-20261130-PlanFeatureRunBlockers.md), item 1.
Line numbers verified against `origin/main` `19c9dc77`.

- The agents write the fields: `templates/agents/it-po.md:293` (`declared_files`) and `:472`
  (`test_intent`); `templates/agents/test-designer.md:144` (`test_design_authorship`,
  `test_design_opened_files`) and `:344` (`file_findings`, `file_findings_opened_files`).
- The package schema `config/ac_store_schema.json` defines all seven (with `hold_reason`). Root
  `additionalProperties: false`; root `required` is `[id, title, component, components, status,
  criteria]`; `parent` is `type: string`; `components.items.enum` is leafcutter's own component list.
- Both validators enforce the **repo-local** copy and use the package copy only as a fallback:
  - `scripts/ac_store/validate_ac_schema.py:85` (`_SCHEMA_REL`), `:116-119` (`_repo_schema`) and
    `:509`: `record_schema = schema and (_repo_schema(_infer_repo_root(path)) or schema)`.
    `schema` itself is the package copy, found three parents up from the script
    (`_default_schema_path`, `:104-112`), which on a consumer is `.leafcutter/config/ac_store_schema.json`.
  - `templates/scripts/commit_guardian/_ac_schema_loader.py:22` (`SCHEMA_PATH`) and `:34`: the
    commit hook loads `<repo root>/config/ac_store_schema.json` only; `check_ac_schema.py:637` calls it.
- The build deploys the package copy to `<output_root>/config/` (`scripts/build_phases_ac_store.py:479-504`)
  and never writes or compares the consumer's `config/ac_store_schema.json`.
- DIAGraph forked the schema on 2026-08-18 because the verbatim copy refused 972 of 972 records
  (required `components`, an id pattern refusing `N4J-*`, leafcutter's component enum, non-nullable
  `parent`). The fork never received the seven later fields, so it refuses
  `declared_files` / `test_intent` with `Additional properties are not allowed`.

## Design decision (taken from the code)
The package schema becomes the **base** that owns the field set; the repo-local
`config/ac_store_schema.json` becomes an **overlay**. No build sync: the consumer's file is
consumer-owned, and the build must not overwrite it.

- Merge rule, one function in a new `scripts/ac_store/_ac_schema_merge.py`:
  - start from the base;
  - every property the overlay names **replaces** the base's definition of that property (this is how
    the consumer keeps its component enum, id pattern, nullable `parent` and any extra properties);
  - properties the overlay does not name are **kept from the base** (this is the fix: the seven
    fields arrive without hand-copying);
  - root `required` and root `additionalProperties` come from the overlay when it states them, else
    from the base;
  - when the overlay is the base itself (the package repo self-hosting, or identical content), the
    result equals the base.
- An existing full fork such as DIAGraph's is a valid overlay unchanged: it names every property it
  adapted, and gains the ones it lacks.
- Both validators use the merged schema: `validate_ac_schema.py` at `:509` (replacing the
  `_repo_schema(...) or schema` choice), and the hook through `_ac_schema_loader._load_schema`, which
  reaches the merge module the way `_test_spec_entry_bridge.py` reaches `scripts/ac_store/` (via
  `_ac_store_locator.ensure_ac_store_on_syspath`). One implementation, two callers.
- Both validators print one `WARNING:` line per run when the repo-local file lacks top-level
  properties the base defines, naming them sorted. The warning never changes the exit code.
- Add the new module to the deploy map in `scripts/build_phases_ac_store.py` (next to
  `_ac_components.py`, `:213`).

## Acceptance Criteria
- [ ] AC-1: With a repo-local schema that lacks the seven newer properties, `validate_ac_schema.py`
      accepts a record carrying `declared_files` and `test_intent` (exit 0, no "Additional properties").
- [ ] AC-2: The commit hook `check_ac_schema.py` gives the same verdict as AC-1 on the same record.
- [ ] AC-3: The overlay still wins where it speaks: a component outside the overlay's enum is refused,
      a component inside it is accepted, an overlay id pattern and a nullable `parent` are honoured, by
      both validators.
- [ ] AC-4: Both validators print one warning naming exactly the base properties the repo-local file
      lacks; the exit code is unchanged by it.
- [ ] AC-5: In the package repo itself (overlay identical to base) no drift warning is printed and the
      existing `unit_tests/ac_store` and `unit_tests/commit_guardian/test_check_ac_schema*.py` suites stay green.

## AC Coverage

| AC | Test | Implementation | Validated |
|----|------|----------------|-----------|
| AC-1 | | | |
| AC-2 | | | |
| AC-3 | | | |
| AC-4 | | | |
| AC-5 | | | |

## Test Requirements

Every test builds a throwaway consumer repo under a temp dir: `config/ac_store_schema.json` is the
package schema with the seven properties (`declared_files`, `test_intent`, `test_design_authorship`,
`test_design_opened_files`, `file_findings`, `file_findings_opened_files`, `hold_reason`) deleted,
`components.items.enum` replaced by `["service-intelligence"]` and `parent` widened to
`["string", "null"]`; `docs/components.json` registers `service-intelligence`; the record lives at
`docs/acceptance-criteria/service-intelligence/SVC-9999a-1.yaml` with
`declared_files: [{path: src/x.py, state: to_be_created}]` and one `test_intent` entry. The
validators under test are the in-repo `scripts/ac_store/validate_ac_schema.py` and
`templates/scripts/commit_guardian/check_ac_schema.py` (the hook via its existing
`unit_tests/commit_guardian/test_check_ac_schema.py` harness and `HOOK_ROOT`). Tests 1, 2 and 4 must
be red on `19c9dc77` with the "Additional properties are not allowed ('declared_files', 'test_intent'
were unexpected)" refusal or the missing warning.

```yaml
tests:
- name: test_validator_accepts_package_fields_missing_from_consumer_schema
  file: unit_tests/ac_store/test_ac_schema_consumer_overlay.py
  covers: [AC-1]
  asserts: validate_ac_schema.py run on the fixture record exits 0 and its output contains no "Additional properties" message.
  framework: unittest
  type: integration
  angle: failure
- name: test_commit_hook_accepts_package_fields_missing_from_consumer_schema
  file: unit_tests/ac_store/test_ac_schema_consumer_overlay.py
  covers: [AC-2]
  asserts: check_ac_schema.py with HOOK_ROOT at the fixture repo and the record staged reports no violation for the record.
  framework: unittest
  type: integration
  angle: seam
- name: test_consumer_overlay_still_owns_components_id_pattern_and_parent
  file: unit_tests/ac_store/test_ac_schema_consumer_overlay.py
  covers: [AC-3]
  asserts: Both validators refuse the record when its component is ac_store (in the package enum, not the overlay's) and accept it with service-intelligence; an N4J-1a-1 id allowed only by the overlay pattern and parent null are accepted.
  framework: unittest
  type: integration
  angle: discrimination
- name: test_drift_warning_names_missing_base_properties
  file: unit_tests/ac_store/test_ac_schema_consumer_overlay.py
  covers: [AC-4]
  asserts: Each validator's stderr carries exactly one WARNING line naming the seven missing properties in sorted order; the exit code equals the run without the warning.
  framework: unittest
  type: integration
  angle: criterion
- name: test_self_hosted_package_prints_no_drift_warning
  file: unit_tests/ac_store/test_ac_schema_consumer_overlay.py
  covers: [AC-5]
  asserts: With the repo-local schema identical to the package schema, neither validator prints the drift warning and the merged schema equals the base.
  framework: unittest
  type: unit
  angle: boundary
```

## Implementation Tasks
- [ ] Write `scripts/ac_store/_ac_schema_merge.py` (merge + missing-property list), with module docstring and DECISION HISTORY.
- [ ] `validate_ac_schema.py:509`: validate each record against the merged schema; print the drift warning once.
- [ ] `_ac_schema_loader._load_schema`: return the merged schema through the `_ac_store_locator` bridge; fail loud, as the sibling bridges do, when the merge module cannot be imported.
- [ ] Register the module in the `scripts/build_phases_ac_store.py` deploy map.
- [ ] Make the red tests green; run the `unit_tests/ac_store` and `unit_tests/commit_guardian` suites.

## Out of Scope
- A build-time check that every field an agent template instructs writing is a property of the enforced
  schema (suggested in the source ticket). With the merge in place the enforced schema always holds the
  base's fields; the check can follow as its own ticket.
- DIAGraph's own schema file. DIAGraph removes its hand-copy workaround after the pin bump.

## Risk & Safety
- Touches money? No.
- Touches data? No. AC records are only read.
- Contract: every consumer's commit-time AC verdict changes. For a full fork (which states its own root
  `required`) it can only accept more (base fields the fork lacked), never refuse more, because every
  property the overlay names keeps the overlay's definition.
- `validate_ac_schema.py` (584 lines) and `check_ac_schema.py` (706) are over the file-size limit; keep
  the logic in the new module so their diffs stay at a few lines. Do not edit `check_ac_schema.py`.
- Reversible: revert the commit.

## Comments

_(Append-only log -- leave blank when authoring.)_
