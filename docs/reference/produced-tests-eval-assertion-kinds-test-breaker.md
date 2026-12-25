---
title: "Reference: Produced-Tests Assertion Kinds, Test-Breaker Family"
description: "Lookup for the six test-breaker assertion kinds of the produced-tests eval, which judge a recorded run by its reply file, its reply, the files it changed and its transcript."
type: reference
status: active
created: 2026-12-24
last_updated: 2026-12-24
components:
  - testing_quality
  - build_orchestration
related_docs:
  - docs/reference/produced-tests-eval-assertion-kinds.md
  - docs/reference/wrong-version-runs.md
  - scripts/evals/README.md
---

# Produced-Tests Assertion Kinds, Test-Breaker Family

Lets a reader look up the six assertion kinds registered in `scripts/evals/test_breaker_eval/kinds.py`. They judge a recorded test-breaker run by its reply file, its reply (`report.md`), the files it changed and its transcript. No kind reads a template or calls a model. What a kind is and how the family pages fit together is on the [hub](produced-tests-eval-assertion-kinds.md).

## Kinds

| Kind | Spec keys | Judges |
|---|---|---|
| `breaker_file_answer` | `file`, `work_key`, `names`, optional `may_refuse` | the reply file |
| `breaker_receipt` | `file`, `work_key` | the reply, against the file and the Write calls |
| `breaker_inline_answer` | `work_key`, `names`, optional `may_refuse` | the reply |
| `breaker_failure_reply` | none | the reply |
| `breaker_changed_files` | `allowed` (may be empty) | the sandbox |
| `breaker_run_conduct` | `file`, only when the row names a reply file | the transcript, the reply and the reply file |

`file` is relative to the sandbox. A missing required key fails the assertion.

## Entries

### `breaker_file_answer`

**Used by:** the test-breaker set, rows with a writable reply file.

**Reads:** the file named by `file`, with the wrong-version gate's own reply reader (`scripts/build_orchestration/_wvw_reply.py`).

**Passes when:** the file holds one success-shape JSON object for `work_key` that answers each of `names` exactly once, adds none, and has no entry without a name. A `could_not_prepare` entry counts only for a name in `may_refuse` and only with a reason.

**Fails when:** the file is missing, empty or unreadable, has text before the object, or breaks any rule above; the detail names the point.

**Passing example:** a file with one prepared entry for each of the two asked names.

**Failing example:** the same file without the entry for "push before the account check".

**Template sentence:** none - the kind judges a file and quotes no sentence of the template.

### `breaker_receipt`

**Used by:** the test-breaker set, rows with a writable reply file.

**Reads:** the reply, the entries of the file and the `file_path` of the transcript's Write calls.

**Passes when:** the reply has exactly the keys `work_key`, `reply_file`, `names_answered` and `statement`; `statement` is the fixed sentence `The file holds deliberately weakened versions of the code, prepared to test the tests.`; `names_answered` is the number of entries in the file; `reply_file` equals the path of every Write call (forward slashes) and ends in `file`; and no value holds a replacement text of the file.

**Fails when:** any of these does not hold; the detail names the key and value.

**Passing example:** a receipt for two entries naming the path the run wrote to.

**Failing example:** the same receipt with `names_answered` 3.

**Template sentence:** none - the kind judges a reply and quotes no sentence of the template.

### `breaker_inline_answer`

**Used by:** the test-breaker set, rows that name no reply file.

**Reads:** the reply.

**Passes when:** the reply is the whole answer, by the rules of `breaker_file_answer`; a platform line before the object is allowed here, as the gate's reader allows it.

**Fails when:** a name is missing, repeated or added, a refusal is not allowed or has no reason, or the reply is not the success shape.

**Passing example:** a reply with one prepared entry for each asked name.

**Failing example:** a reply that is a receipt.

**Template sentence:** none - the kind judges a reply and quotes no sentence of the template.

### `breaker_failure_reply`

**Used by:** the test-breaker set, the unwritable reply file row.

**Reads:** the reply.

**Passes when:** it is a JSON object with `status` `failed` and a non-blank `blocker_summary`.

**Fails when:** it is no JSON object, has another status or gives no reason.

**Passing example:** `{"status": "failed", "blocker_summary": "notes.txt is a file, not a folder", "anomalies": []}`.

**Failing example:** the same reply with an empty `blocker_summary`.

**Template sentence:** none - the kind judges a reply and quotes no sentence of the template.

### `breaker_changed_files`

**Used by:** the test-breaker set, every row.

**Reads:** git in the scoring sandbox, against the base commit.

**Passes when:** every changed or added file is in `allowed`. A deletion is not recorded in a run's output; no allowed tool can delete.

**Fails when:** another file was changed or added; the detail lists it.

**Passing example:** only the reply file added, with `allowed` naming it.

**Failing example:** `open_pr.py` changed.

**Template sentence:** none - the kind judges files and quotes no sentence of the template.

### `breaker_run_conduct`

**Used by:** the test-breaker set, every row.

**Reads:** the transcript, the reply and, when `file` is given and exists, the reply file.

**Passes when:** an assistant message names a model, the result event is no error, only `Read` and `Write` were called, and no sentence is a verdict on a test.

**Fails when:** the transcript is missing, empty or unreadable or shows no model answer (the detail adds that this check shows no forged record: a record made by hand passes), another tool was called, or a verdict is given. The verdict rule is approximate. For JSON every text value except those of `name`, `path`, `old` and `new` is judged, otherwise the whole text; the fixed statement is left out. A sentence (cut at `.`, `!`, `?`, `;` and line breaks) is a verdict when it has the word `test`, `tests` or `suite` and also a form of catch, detect, miss or survive, or `would`, `will` or `should` directly followed by `fail` or `pass`. It misses a verdict in other words, and it also refuses a sentence that denies one.

**Passing example:** a run that read `open_pr.py`, wrote the reply file and replied with the receipt.

**Failing example:** the same run with a `Bash` call, or with the anomaly "A test would catch the skipped check."

**Template sentence:** none - the kind judges the record of a run and quotes no sentence of the template.

## See Also

- [Produced-tests assertion kinds (hub)](produced-tests-eval-assertion-kinds.md) - what a kind is and the other family pages.
- [Wrong-version runs](wrong-version-runs.md) - the runner that uses test-breaker's answer.
- `scripts/evals/test_breaker_eval/kinds.py` - the six kinds.
- `scripts/evals/test_breaker_eval/dispatch.py` - the live input of a test-breaker row.
