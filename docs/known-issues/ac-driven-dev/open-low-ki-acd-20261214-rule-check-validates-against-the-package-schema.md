---
title: "KI-ACD-20261214-rule-check-validates-against-the-package-schema — requirement_rule_check.py checks records against the package's config/ac_store_schema.json, not the install's, so fields the consumer's schema declares fail the stage while validate_ac_schema.py and the commit hook pass the same file"
description: "medium — _rule_source_findings (requirement_rule_check.py:192-193) calls load_ac_store_schema(None), which resolves to the package's own schema three parents up from the script (validate_ac_schema.py:104-112). validate_ac_schema.py main reads the record's repo schema first (:509) and the commit hook reads <root>/config/ac_store_schema.json. In DIAGraph, 1,855 of 2,792 records carry a field only the install's schema declares, so any stage that checks them fails on 'Additional properties are not allowed'. Seen 2026-12-14."
type: reference
category: reference
status: active
created: '2026-12-14'
last_updated: '2026-12-14'
components:
  - ac_driven_dev
related_docs:
  - docs/known-issues/ac-driven-dev.md
  - docs/known-issues/README.md
  - docs/known-issues/ac-store/open-high-ki-acs-20260907-the-validator-everyone-runs-is-weaker-than-the-gate-that-blocks.md
  - docs/reference/requirement-rule-check.md
---

# KI-ACD-20261214-rule-check-validates-against-the-package-schema — the rule check uses a different schema from the validator and the commit hook

> Index: [ac-driven-dev.md](../ac-driven-dev.md).
> Filename severity is the three-level index bucket (`low`); the
> original grading is the `**Severity:**` line below.

- **Severity:** medium. A stage fails on records that every other validator in the install
  accepts. The only remedies are a flag that `/plan-feature` does not pass, or deleting
  content the install's own schema allows. Nothing bad lands. But the stage gate cannot pass in
  an install whose schema extends the package's.
- **Status:** open, no AC.
- **Occurrences:** 1 (DIAGraph, the INF-119d and INF-121 stage rule checks, 2026-12-14). ·
  **First seen:** 2026-12-14 · **Last seen:** 2026-12-14
- **Where:** `scripts/ac_store/requirement_rule_check.py` `_rule_source_findings`
  (`:184-203`; schema at `:192-193`). `scripts/ac_store/validate_ac_schema.py`
  `_default_schema_path` (`:104-112`) and `load_ac_store_schema` (`:184`). Deployed under
  `.leafcutter/scripts/ac_store/` with the same line numbers. Verified on origin/main
  `3324a5d54`.

## Mechanism

1. `_rule_source_findings` sets `ctx.schema_path = Path(args.schema) if args.schema else None`
   and calls `load_ac_store_schema(ctx.schema_path)` (`:192-193`).
2. With `None`, `load_ac_store_schema` uses `_default_schema_path()`, which is
   `Path(__file__).resolve().parent.parent.parent / "config/ac_store_schema.json"`. In a consumer
   the script is deployed at `<root>/.leafcutter/scripts/ac_store/`, so that path is
   `<root>/.leafcutter/config/ac_store_schema.json`, the package copy. The install's own
   `<root>/config/ac_store_schema.json` is never read.
3. The other two validators of the same records read the install's schema first:
   - `validate_ac_schema.py` `main()` (`:509`):
     `record_schema = schema and (_repo_schema(_infer_repo_root(path)) or schema)`, where
     `_repo_schema` loads `<record's repo>/config/ac_store_schema.json` (`:116-119`);
   - the commit hook's loader, `templates/scripts/commit_guardian/_ac_schema_loader.py`
     (`SCHEMA_PATH`, `:22`), reads `config/ac_store_schema.json` relative to the repo root.
4. Both schemas set root `additionalProperties: false`. So a field that only the install's
   schema declares is valid for the validator and the hook, and is a `record schema` violation
   with disposition `failed` for the rule check.
5. The inconsistency is inside one script. The components registry in the same function
   defaults to the install's file, `ctx.repo_root / "docs" / "components.json"` (`:196`). Only
   the schema is taken from the package.

## Seen (DIAGraph, 2026-12-14)

DIAGraph's `config/ac_store_schema.json` declares `description`, `children`, `personas` and
`assumptions` as root properties. The package schema does not.

```
$ python .leafcutter/scripts/ac_store/validate_ac_schema.py <...>/INF-121c-1.yaml <...>/INF-111a-4.yaml
OK: all 2 AC YAML files are valid.

$ python .leafcutter/scripts/ac_store/requirement_rule_check.py --stage itpo --changed-since HEAD --before-ref HEAD
... INF-121c-1.yaml: schema violation at <root> — Additional properties are not allowed ('children', 'description' were unexpected)
```

INF-119's records got the same finding with `('assumptions', 'children', 'description')`. To
get the INF-119 stage through, DIAGraph moved `description` into `notes` and dropped `children`
from those records. That threw away content its own schema allows.

How widespread it is: checked against the package schema, 1,855 of DIAGraph's 2,792 records
carry at least one root key the package does not declare. By key: `description` 1,163,
`children` 1,139, `personas` 877, `assumptions` 364, `supersede_rationale` 48, `human_gate` 14,
`children_components` 1. Any stage rule check that includes one of these records fails.

Workaround: pass `--schema config/ac_store_schema.json`. `/plan-feature` does not pass it
(`runRuleCheck`), so the workaround is open only to a hand run.

## Fix direction

- Resolve the schema the way `validate_ac_schema.py` `main()` does: the record's repo
  `config/ac_store_schema.json` first, the package copy as fallback. `ctx.repo_root` is already
  known when `_rule_source_findings` runs, so this is one line:
  `ctx.schema_path = Path(args.schema) if args.schema else _repo_schema_path(ctx.repo_root)`.
- If EPIC-PlanFeatureRunBlockers ticket 01 (package base schema plus consumer overlay) lands
  first, route the rule check through the same merged loader. That ticket names
  `validate_ac_schema.py` and `_ac_schema_loader.py` but not `requirement_rule_check.py`, so the
  third reader would stay behind.
- Add a test with a fixture repo whose `config/ac_store_schema.json` declares one extra root
  property. The validator, the commit hook loader and the rule check must give the same verdict
  for a record that uses it.

**Related.** KI-ACS-20260907 (the validator people run is weaker than the gate that blocks; here
the stage gate is the stricter one, for the wrong reason). EPIC-PlanFeatureRunBlockers/01 (the
schema overlay ticket; it does not cover this reader).
