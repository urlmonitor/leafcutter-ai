---
title: "How to change a field of an existing requirement"
description: "Change one field of an existing requirement record through the AC-record writer, from a script or terminal, an agent step or an in-process graph node, and act on each answer, including every refusal."
type: how-to
status: active
created: 2026-12-23
last_updated: 2026-12-23
components:
  - ac_store
related_docs:
  - docs/reference/ac-record-writer.md
  - docs/how-to/prove-ac-done.md
  - docs/reference/ac-schema.md
---

# How to change a field of an existing requirement

You set one top-level field, or add one item to a list field, of an existing requirement record (an AC YAML file) through the AC-record writer, then read its JSON answer and do the right next thing. The writer is the only supported way to change a record: it keeps every other byte of the file, writes atomically, and tells you exactly what landed.

## Prerequisites

- A repository that holds a store at `docs/acceptance-criteria/`, with the writer deployed at `.leafcutter/scripts/ac_store/ac_record.py`.
- A shell whose working directory is the repository root (the writer finds the store from the working directory; it never takes a path).
- The id of an existing record. The writer changes existing records only (see Step 7).
- The reference [AC-record writer](../reference/ac-record-writer.md) open for the full outcome table, the wait limit and the evidence kinds; this guide links to it and does not repeat it.

## Steps

### Step 1 - Set a field from a script or the terminal

Run the `set-field` command with the record id, the field and the new value as JSON:

<!-- expect-outcome: landed -->
```bash
python3 .leafcutter/scripts/ac_store/ac_record.py set-field --id ACS-1100a-4-i --field work_status --value-json '"in_progress"'
```

The command prints exactly one JSON document and exits with a status that agrees with its `outcome`:

```json
{"schema": "ac_record.answer.v1", "outcome": "landed", "operation": "set_field", "id": "ACS-1100a-4-i", "field": "work_status", "store_root": "docs/acceptance-criteria", "record_path": "ac-store/ACS-1100a-4-i.yaml", "value_before": "todo", "value_after": "in_progress", "reason": null, "differing_fields": [], "allowed_values": null, "verdict": null, "parent": null, "stage": []}
```

Exit status 0 is `landed` or `already_set`. The values are JSON, so a string needs its own quotes inside the shell quotes.

### Step 2 - Add one item to a list field

Use `add-item` with `--item-json`:

<!-- expect-outcome: landed -->
```bash
python3 .leafcutter/scripts/ac_store/ac_record.py add-item --id ACS-200e --field covered_by --item-json '"unit_tests/test_acs_200e_proof.py::test_acs_200e_proof"'
```

Answer (`value_before` is the list as it was, `value_after` the list with your item added):

```json
{"schema": "ac_record.answer.v1", "outcome": "landed", "operation": "add_item", "id": "ACS-200e", "field": "covered_by", "store_root": "docs/acceptance-criteria", "record_path": "ac-store/ACS-200e.yaml", "value_before": [], "value_after": ["unit_tests/test_acs_200e_proof.py::test_acs_200e_proof"], "reason": null, "differing_fields": [], "allowed_values": null, "verdict": null, "parent": null, "stage": []}
```

Running the same command again answers `already_set` with exit status 0 and writes nothing: adding an item is idempotent.

### Step 3 - Make the same change from an agent step

An agent step runs the same command as one Bash call and reads the JSON from standard output. It passes no `--evidence-json`: an agent has no person-channel key, so it cannot unlock a protected field (Step 6).

<!-- expect-outcome: landed -->
```bash
python3 .leafcutter/scripts/ac_store/ac_record.py set-field --id ACS-200e --field work_status --value-json '"done"'
```

Setting `work_status` to `done` is the one request the writer checks with a proof. It runs the done-proof check on the record before writing, so the answer carries the verdict:

```json
{"schema": "ac_record.answer.v1", "outcome": "landed", "operation": "set_field", "id": "ACS-200e", "field": "work_status", "store_root": "docs/acceptance-criteria", "record_path": "ac-store/ACS-200e.yaml", "value_before": "todo", "value_after": "done", "reason": null, "differing_fields": [], "allowed_values": null, "verdict": {"eligible": true, "reason": "every test linked to ACS-200e passed: test_acs_200e_proof.py::test_acs_200e_proof", "unfinished_children": []}, "parent": null, "stage": []}
```

The step branches on `outcome`, never on the reason text or on a bare exit status alone.

### Step 4 - Make the change in process from a graph node

A graph node imports the module and calls `set_field` or `add_item`. Both return the same answer as a Python dict and never raise: every outcome, including an internal error, is an answer.

<!-- expect-outcome: landed -->
```bash
python3 -c 'import json, sys; sys.path.insert(0, ".leafcutter/scripts/ac_store"); import ac_record; print(json.dumps(ac_record.add_item("ACS-200e", "covered_by", "unit_tests/test_acs_200e_second.py::test_acs_200e_second", wait_limit_seconds=5)))'
```

The printed answer has the same keys and the same `outcome` as the command would give (`landed` here, with `value_after` listing both items). Inside the node, branch on `answer["outcome"]` and read `answer["value_after"]`.

### Step 5 - Act on the outcome

Read `outcome` first, then follow its row. The complete outcome table, with exit statuses and the answer keys present for each, is in the [reference](../reference/ac-record-writer.md).

| Outcome (exit) | What it means | What you do next |
|---|---|---|
| `landed` (0) | The change is on disk and was read back. | Continue. Read `value_after` if you need the stored value. |
| `already_set` (0) | The record already held that value. Nothing was written. | Continue; treat it as success. |
| `refused_busy` (3) | Another writer held the record for the whole wait limit. The file is unchanged. | Retry after a short pause. Re-read the record first if your request depended on it. Raise `--wait-limit` (0 to 60 seconds) only if the other holder is legitimately slow. |
| `refused_changed_after_read` (2) | The record changed between your read and the write, so nothing was written. | Re-read the record, decide whether your change still applies, then retry once. |
| `not_landed_read_back_mismatch` (5) | The file was replaced but does not read back as the change. It is left as found. | Never retry automatically. Stop and have a person look at the file; `differing_fields`, `value_before` and `value_after` say what disagrees. |
| `refused_no_authority` (2) | The field is protected and the evidence is missing or wrong. | Do not retry the same request. Get evidence from a person channel (Step 6) or stop. |
| `refused_done_proof` (2) | Done was requested without a passing done proof. | Do not retry. Read `verdict.reason` and `verdict.unfinished_children`, fix the test or the children, then ask again. |
| `refused_value_not_allowed` (2) | The value is not one the field accepts. | Do not retry. Pick a value from `allowed_values`. |
| `refused_unknown_id`, `refused_duplicate_id`, `refused_unreadable_record`, `refused_unknown_field`, `refused_duplicate_key`, `refused_not_a_list`, `refused_value_not_storable`, `refused_candidate_check`, `refused_input_not_accepted` (2) | The request or the record is wrong. | Do not retry. Correct the request (id, field, JSON, option) or the record, then send a new request. `reason` names the cause. |
| `failed_write` (4) | The file system refused the write. | Check permissions and disk space, then send the request again as a new request. |
| `internal_error` (1) | The writer hit something it did not expect. | Do not retry blindly. Report `reason`. |

For example, a value outside the field's vocabulary is refused and names the values that are accepted:

<!-- expect-outcome: refused_value_not_allowed -->
```bash
python3 .leafcutter/scripts/ac_store/ac_record.py set-field --id ACS-1100a-4-i --field work_status --value-json '"finished"'
```

```json
{"schema": "ac_record.answer.v1", "outcome": "refused_value_not_allowed", "operation": "set_field", "id": "ACS-1100a-4-i", "field": "work_status", "store_root": null, "record_path": null, "value_before": null, "value_after": null, "reason": "'finished' is not an allowed value of work_status", "differing_fields": [], "allowed_values": ["not_started", "todo", "in_progress", "done"], "verdict": null, "parent": null, "stage": []}
```

The exit status is 2. A done request without proof is refused the same way:

<!-- expect-outcome: refused_done_proof -->
```bash
python3 .leafcutter/scripts/ac_store/ac_record.py set-field --id ACS-1100a-4-i --field work_status --value-json '"done"'
```

```json
{"schema": "ac_record.answer.v1", "outcome": "refused_done_proof", "operation": "set_field", "id": "ACS-1100a-4-i", "field": "work_status", "store_root": "docs/acceptance-criteria", "record_path": "ac-store/ACS-1100a-4-i.yaml", "value_before": null, "value_after": null, "reason": "no linked test found for ACS-1100a-4-i", "differing_fields": [], "allowed_values": null, "verdict": {"eligible": false, "reason": "no linked test found for ACS-1100a-4-i", "unfinished_children": []}, "parent": null, "stage": []}
```

The fix is a test tagged `# covers: ACS-1100a-4-i` that passes (see [How to prove an AC is done](prove-ac-done.md)), not a retry.

### Step 6 - Change a protected field only with evidence

Some fields are protected: the requirement text (`criteria`, `title`, `req_status`, `depends_on`, `test_required`, `test_rationale`) and an approval (`readiness` set to `approved`). The list lives in `config/ac_record_protected_fields.json` next to the writer and no request input can change it. Without evidence the request is refused:

<!-- expect-outcome: refused_no_authority -->
```bash
python3 .leafcutter/scripts/ac_store/ac_record.py set-field --id ACS-1100a-4-i --field title --value-json '"New title"'
```

```json
{"schema": "ac_record.answer.v1", "outcome": "refused_no_authority", "operation": "set_field", "id": "ACS-1100a-4-i", "field": "title", "store_root": "docs/acceptance-criteria", "record_path": "ac-store/ACS-1100a-4-i.yaml", "value_before": null, "value_after": null, "reason": "changing title needs the authority of a requirement-defining role (requirement_defining_role): no evidence was given", "differing_fields": [], "allowed_values": null, "verdict": null, "parent": null, "stage": []}
```

Evidence is a signed grant passed as `--evidence-json` (or `evidence=` in process). Evidence comes only from a person channel (the Atlas or the terminal) or the plan-feature graph. A script, an agent step or a graph node outside those channels cannot produce it, and a bare claim is never accepted. When an agent step gets `refused_no_authority`, it stops and reports to a person. The grant shape, roles and channels are in the [reference](../reference/ac-record-writer.md).

### Step 7 - Create a new requirement through the authoring agents, not the writer

The writer changes existing records only. It has no command that creates a record file, and an unknown id answers `refused_unknown_id`. A new requirement is created by the authoring agents' own file creation through `/plan-feature` (product-owner, business-analyst, it-po), which write the new YAML into the store.

### Step 8 - Hand the changed record to the commit step

The answer has two keys for the commit step: `stage` (the files to stage after a `landed`) and `parent` (the parent record). Read them like this:

<!-- expect-outcome: landed -->
```bash
python3 -c 'import json, sys; sys.path.insert(0, ".leafcutter/scripts/ac_store"); import ac_record; a = ac_record.set_field("ACS-1100a-4-i", "work_status", "todo"); print(a["outcome"], a["stage"], a["parent"])'
```

The commit step stages every path in `stage` (the changed record and its parent) in the same commit, because the commit hooks only check the files in that commit. The writer never runs git: it does not stage or commit.

At the time of writing the writer answers `"stage": []` and `"parent": null` even for `landed` (the parent answer is delivered by ACS-1800f). Until it does, the commit caller derives the parent record itself and stages it with the changed `record_path`; the answer prints `landed [] None` for the command above. Do not treat an empty `stage` after `landed` as "nothing to stage".

### Step 9 - Replace a parse of the old done-marking text line

A caller that ran `mark_ac_done.py` and matched the text `marked <id> work_status=done` should call the writer and read the JSON instead. The text line is a human message that says success even when nothing was written; the JSON `outcome` cannot.

<!-- expect-outcome: already_set -->
```bash
python3 -c '
import json, subprocess, sys
proc = subprocess.run(
    [sys.executable, ".leafcutter/scripts/ac_store/ac_record.py", "set-field",
     "--id", "ACS-200e", "--field", "work_status", "--value-json", "\"done\""],
    capture_output=True, text=True, check=False)
answer = json.loads(proc.stdout)
print(proc.returncode, answer["outcome"], answer["value_after"])
for path in answer["stage"]:
    print("stage:", path)
'
```

Where the old caller tested `"marked ACS-200e work_status=done" in output`, test `answer["outcome"] in ("landed", "already_set")`. Printed here (the record was already done from Step 3): `0 already_set done`. Other callers of the tool, the build-ac and ac-fulfillment-gate agent steps, make the same swap.

## Verification

Confirm the change landed by re-sending it:

<!-- expect-outcome: already_set -->
```bash
python3 .leafcutter/scripts/ac_store/ac_record.py add-item --id ACS-200e --field covered_by --item-json '"unit_tests/test_acs_200e_proof.py::test_acs_200e_proof"'
```

Expected: one JSON document with `"outcome": "already_set"`, `value_before` equal to `value_after`, and exit status 0. A `landed` here means the earlier change did not persist; see Troubleshooting.

## Troubleshooting

1. **`refused_unknown_id` whose reason says "no docs/acceptance-criteria store".** The working directory is not inside a repository with `docs/acceptance-criteria/`. Run the command from the repository root.
2. **`refused_input_not_accepted` naming `--wait-limit`.** The wait limit must be a number of seconds from 0 to 60. Pass a smaller one, or none for the default of 10.
3. **`refused_busy` keeps coming back.** Another process holds the record. Find and finish it; do not raise the wait limit past 60, which the command refuses.
4. **`not_landed_read_back_mismatch`.** Leave the file as it is and show it to a person with the answer's `differing_fields`. Do not send the request again.

## See Also

- [AC-record writer reference](../reference/ac-record-writer.md): every request input, outcome, exit status, answer key, the wait limit, evidence kinds and the parent outcomes.
- [How to prove an AC is done](prove-ac-done.md): tag a test so the done proof passes.
- [AC schema reference](../reference/ac-schema.md): the fields a record has and the values each accepts.
- [Documentation Index](../INDEX.md)
