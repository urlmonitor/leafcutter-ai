---
title: "KI-ACD-20261214-contract-symmetry-reads-only-the-ac-id-key — the rule check's contract-symmetry family finds the producer in expects_from only under an `ac_id` key, so the {agent, contract} shape the schema documents is skipped by rule 1 and makes rule 2 report a consumer that exists as missing"
description: "high — _rc_contracts._normalise(expects_from, \"ac_id\") (:60, :69) returns nothing for an expects_from entry keyed any other way. The schema documents expects_from as {agent, contract}. The templates and the generator use {ac_id, contract}. Nothing validates the key. For {agent, contract}, rule 1 checks nothing and rule 2 fails the stage with 'no python-coder record in the checked folder expects from X' while that record exists. The generator and the epic sequencer drop the same edge without a warning. Seen in DIAGraph's IT PO stage on 2026-12-14."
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
  - docs/known-issues/ac-store/open-high-ki-acs-013.md
  - docs/known-issues/ac-driven-dev/open-high-ki-acd-20260921-1615.md
  - docs/reference/requirement-rule-check.md
---

# KI-ACD-20261214-contract-symmetry-reads-only-the-ac-id-key — contract symmetry ignores every expects_from not keyed `ac_id`

> Index: [ac-driven-dev.md](../ac-driven-dev.md).
> Filename severity is the three-level index bucket (`high`); the
> original grading is the `**Severity:**` line below.

- **Severity:** high. The check gives the wrong answer in both directions, and gives no sign of it.
  Rule 1 passes records it never checked. Rule 2 fails an authoring stage on a contract pair that
  is complete. The stage's only way out is to rewrite the consumer's `expects_from` by hand. The
  same blind spot drops the producer edge from generated tickets and from the epic sequencer
  without a warning.
- **Status:** open, no AC.
- **Occurrences:** 1 (DIAGraph, `/plan-feature` IT PO stage for INF-121, 2026-12-14). ·
  **First seen:** 2026-12-14 · **Last seen:** 2026-12-14
- **Where:** `scripts/ac_store/_rc_contracts.py` `_normalise` (`:31-39`), `_has_consumer`
  (`:55-62`, the `"ac_id"` key at `:60`), `evaluate_record` rule 1 (`:69`). Deployed flat as
  `.leafcutter/scripts/ac_store/_rc_contracts.py` in a consumer, with the same line numbers.
  Also `scripts/ac_store/_gtfa_store.py` `_expects_from_ac_ids` (`:240-274`) and
  `_prerequisite_ac_ids` (`:277-306`). The schema text is `config/ac_store_schema.json:297-315`.
  Verified on origin/main `3324a5d54`.

## Mechanism

1. The schema describes `expects_from` (`config/ac_store_schema.json:298`) as "null ..., a
   free-form string AC ID, a structured object {agent, contract}, or a list of such objects". It
   accepts any object (`"additionalProperties": true`, `:308`), so no key is required or refused.
   `delivers_to` (`:278-296`) is described the same way, and there `agent` is the right key.
2. `_normalise(value, key)` takes `item.get(key)` from each mapping and keeps only non-empty
   strings. An entry that lacks `key` is dropped without a message.
3. Rule 1 (`:69`) runs `_normalise(record["expects_from"], "ac_id")`. An `{agent, contract}`
   entry yields no id, so the rule never asks whether the producer exists or delivers anything.
4. Rule 2 (`:73-79`) takes each agent in the producer's `delivers_to` and calls
   `_has_consumer`. That looks for a record in the checked folder that is assigned that agent and
   whose `expects_from`, read through `"ac_id"` (`:60`), names the producer. A consumer that
   wrote `{agent: python-coder, contract: "..."}` matches nothing, so the producer gets
   `X delivers to python-coder, but no python-coder record in the checked folder expects from X`
   with disposition `needs a decision`. That fails the stage verdict.
5. The generator's reader has the same blind spot, plus one more. `_expects_from_ac_ids`
   (`_gtfa_store.py:240-274`) also reads only `entry["ac_id"]`, and it ignores a plain string,
   which the schema calls an AC id and `_rc_contracts` reads as one (module docstring, `:9-11`).
   `_prerequisite_ac_ids` (`:277-306`) feeds both the generated ticket's `depends_on`
   (`_build_ticket_depends_on`) and the epic dependency index (`epic_dependencies`). So an
   `{agent, contract}` or plain-string `expects_from` gives no ticket edge and no epic ordering
   edge. Unlike other dropped edges, this drop is not warned about.
6. The three sources disagree, and nothing reconciles them:
   - the schema description says `{agent, contract}`;
   - the templates say `{ac_id, contract}`: `templates/agents/it-po.md` §2.5 (`:440-445`) and the
     pair example at `:678`, and `templates/agents/business-analyst.md:760` and `:797`. They have
     said so since `eb6180439` (2026-06-10);
   - both readers accept only `ac_id`, and they disagree with each other about a plain string.

   An author who follows the schema writes a shape that every reader ignores. An author who
   invents a key (`source`, see below) gets the same result. KI-ACS-013 already reports that
   nothing validates these two fields; this entry is the rule-check and generator consequence.

## Seen (DIAGraph, 2026-12-14)

The IT PO stage rule check, run as the stage runs it:

```
requirement_rule_check.py --stage itpo --changed-since HEAD --before-ref HEAD
verdict: failed   records_checked: 3
INF-121a-5 delivers to python-coder, but no python-coder record in the checked folder expects from INF-121a-5
INF-121c-1 delivers to python-coder, but ... (same finding)
```

The consumer existed. Before the workaround, INF-121a-6 held:

```yaml
assigned_agent: python-coder
expects_from:
  agent: python-coder
  contract: "INF-121a-3's census/compare and INF-121a-4's reset_owned_scope."
```

INF-121a-5's `delivers_to` contract names INF-121a-6, and INF-121a-6's `it_requirements` names
INF-121a-5. A person sees a complete pair. The check sees none.

The workaround was a hand edit. The user converted the 13 INF-121 records to the list form
`[{ac_id: ..., contract: ...}]`, with an `amended_by` entry on each, and the stage then passed.

Shapes in DIAGraph's store after that edit (2,792 records; each `expects_from` entry counted by
its key set):

| Keys | Entries | Read by the rule check and the generator? |
|------|---------|-------------------------------------------|
| `{ac_id, contract}` | 1,344 | yes |
| `{ac_id, contract, shape}` | 3 | yes |
| `{contract, source}` (the AC id sits under `source`, e.g. AGR-100a-2 `source: PRC-100a-2`) | 379 | no |
| `{agent, contract}` | 17 | no |

So about 400 entries, nearly a quarter, are invisible to both rule 1 and the generator today.
They fail rule 2 for their producers only if a stage rule check happens to include both records.
KI-ACS-013 counted 46 `[agent, contract]` entries in leafcutter's own store in August.

Not established: which stage wrote the `{agent, contract}` entries. The DIAGraph session put it
down to the IT PO, but the records' `origin_agent` is `business-analyst`, and the IT PO template
asks for `{ac_id, contract}`. The defect does not depend on who wrote them. The schema allows
the shape, and the checks misread it.

## Reproduce

In a scratch store, write two L2 records in one feature folder:

- `X-100a-1`: `assigned_agent: python-coder`,
  `delivers_to: [{agent: python-coder, contract: "..."}]`;
- `X-100a-2`: `assigned_agent: python-coder`,
  `expects_from: {agent: python-coder, contract: "uses X-100a-1's output"}`.

Run `requirement_rule_check.py --stage itpo --location <folder> --before-ref HEAD`. Expected
today: verdict `failed`, with `X-100a-1 delivers to python-coder, but no python-coder record in
the checked folder expects from X-100a-1`. Also expected: no rule-1 finding for X-100a-2, even
if X-100a-1 is deleted. Change X-100a-2 to `expects_from: [{ac_id: X-100a-1, contract: "..."}]`
and both findings behave correctly.

These steps come from reading the code and were not run as a scratch repro. The evidence is the
real stage run above.

## Fix direction

- Pick one key for the producer in `expects_from` and make the schema require it. The templates
  and both readers already use `ac_id`, so the cheapest fix is to correct the schema description
  and give the object form `required: ["ac_id"]` (or `anyOf` with a legacy key during
  migration). An entry the schema refuses can then never reach the rule check.
- Until then, make `_rc_contracts` report an `expects_from` entry it cannot read, rather than
  drop it. For example, a `needs a decision` finding "INF-121a-6 expects_from entry has no ac_id
  key (keys: agent, contract)". Make rule 2's message say when the folder holds a record assigned
  the agent whose `expects_from` could not be read, so the author is pointed at the consumer
  rather than told it is absent.
- Make `_expects_from_ac_ids` and `_normalise` share one reader, or at least agree on the plain
  string form. The `_rc_contracts` docstring's "Deliberately does not reuse
  `_gtfa_store._expects_from_ac_ids`" left the two to drift apart.
- Ship a one-off migration that rewrites `{agent, contract}` and `{contract, source}` entries to
  `{ac_id, contract}` where the AC id can be recovered (from `source`, or an id named in
  `contract`), and lists the rest for a person. A consumer can run it once.

**Related.** KI-ACS-013 (`delivers_to` and `expects_from` keyed on different things, nothing
validates either), KI-ACD-20260921-1615 (the generator dropped the `expects_from` edge;
`_expects_from_ac_ids` was the fix, and it has this blind spot).
