---
title: "Reference: Wrong-Version Runs"
description: "Lookup for the wrong-version runs every build route makes before it commits: which tests are in scope, which wrong versions run, every result word and stop reason, the put-back, the routes and the /build-epic backstop."
type: reference
status: active
created: 2026-10-23
last_updated: 2026-12-25
components:
  - testing_quality
  - build_orchestration
related_docs:
  - docs/reference/wrong-version-progress-lines.md
  - docs/reference/consumer-test-sweep.md
  - docs/testing/test-angles.md
  - docs/how-to/write-a-test-that-catches-the-wrong-version.md
  - docs/architecture/components/build-orchestration.md
  - docs/architecture/diagrams/c3-035-wrong-version-runner-components.md
  - docs/architecture/diagrams/c3-036-wrong-version-run-sequence.md
---

# Wrong-Version Runs

Lets a reader whose work was stopped with a report such as "drop the retry_due condition survived test_refresh_gate" look up what ran, what each result word means, whether it stops the work, and what to change.

A **wrong version** is a copy of the finished code altered in one plausible way, for example "drop the `retry_due` condition"; it is applied only in a [throwaway copy](#put-back) outside the workspace. A guarding test is **caught** when it fails under that wrong version and passes on the code as written. The runs are real `pytest` runs (vitest runs for TypeScript tests); no agent's claim about a result is read.

Terms used below. A **route** is one of the four ways a build runs (the fast lane, `/build-feature`, a single ticket, `/build-epic`); a **drive** is one run of a route. `--ac-ids` are the acceptance criteria (ACs) the work builds; their records are described in [AC schema](ac-schema.md). The **work key** names the work folder the writer fills. The **base ref** is the git ref the work began from. Components and diagrams: [component diagram](../architecture/diagrams/c3-035-wrong-version-runner-components.md), [run sequence](../architecture/diagrams/c3-036-wrong-version-run-sequence.md). What a run says while it is under way: [progress lines](wrong-version-progress-lines.md).

## Scope: which tests are in scope

The runs cover the tests tagged `# covers: <ac-id>` (Python) or `// covers: <ac-id>` (`.ts` / `.tsx`) for the `--ac-ids` given. Scope comes from each test's own `test_spec` entry in the [AC record](ac-schema.md), matched by test function name. Criteria, title and notes prose are never read.

A TypeScript tag names the `it(...)` / `test(...)` call it sits in, or the call directly below the `//` comment block it sits in, by that call's title. The title must be a plain string literal: `'...'`, `"..."`, or `` `...` `` without `${}`. A tag anywhere else, or in a call whose title is not a plain literal, names no test, so a `test_spec` entry relying on it is `declared test not found`. Two calls in one file with the same title resolve to `<title> resolves to 2 tests, not one`.

| Case | Row | Detail or reason |
|---|---|---|
| Entry carries `must_catch` or `angle: discrimination` | In scope. | Runs as described below. |
| Any other covering test | `not_in_scope` | `not in scope for the runs: its test_spec entry names no wrong version and does not declare the discrimination angle` |
| Declared entry, no covering test of that name | `invalid` | `declared test not found: <name> is declared in test_spec but no covers-tagged test of that name exists` |
| A test whose node cannot be resolved | `invalid` | `the test file cannot be read: <error>` or `<function> resolves to <n> tests, not one` |
| An AC record cannot be read | Run stops. | reason `declared_ac_record_unavailable: <ids>` |
| No in-scope test and none declared | Not applicable. | outcome `wrong-version runs not applicable: no covering test declares a wrong version or the discrimination angle` |

Only in-scope tests run, selected by node id: one `pytest` run per wrong version (plus an extra run when in doubt, see [Result words](#result-words)), never the whole suite. In-scope TypeScript tests run in the same step under vitest, from the nearest directory holding `vitest.config.ts` or `package.json`, selected with `--testNamePattern` on their titles. A vitest failure counts as an assertion unless every failure message is a missing-name error (`is not defined`, `Cannot find module`, `Failed to resolve import` and the like), which reads `did_not_load`, as does a spec file that fails with no test of that title. When vitest cannot judge (no `node_modules`, no vitest binary, a launch error, a [time limit](#time-limits) or no JSON report), the run is cut short and every test is `not_run` with that cause. Before any wrong version, the in-scope tests run once on the code as written, in the copy. A test that is not `PASSED` there is `not_run` with `failing on the code as written (outcome <X>)`, and the verdict reason is `failing on the code as written`; when ignored folders were left out of the copy, the detail ends `(ignored folders left out of the copy: <folders>)`. With no source requirement (`--ac-ids` empty) the outcome is `wrong-version runs not applicable: no source requirement`.

## Which wrong versions run

| Wrong version | Runs for | Notes |
|---|---|---|
| Each `must_catch` name of a test's own entry | That test. | Declaration order. Names compare after trimming and case-folding. |
| A to-run-later extra | The test it names. | After the named versions. Never blocks; see [To-run-later extras](#to-run-later-extras). |
| `the fix undone` | Every in-scope test. | Always runs, last. |

The constant `ALIASES` in `_wvr_scope.py` is `{"revert the fix", "the fix undone"}`. An alias means the fix undone and is never sent to `test-breaker`. A test with `angle: discrimination` and no `must_catch` answers only for the fix undone.

**The fix undone** is prepared from git, never by an agent. The non-test files changed against `--base-ref` (`git diff --name-status --no-renames`) go back, in the copy, to their base content:

| Status | Handling |
|---|---|
| `M`, `D` | The path is restored to its base content. |
| `A` (created by the work) | Left in place, because deleting it would be a failure by absence. |
| Any other status | `invalid`: `wrong version could not be prepared: the change of <path> has status <S>, which cannot be undone` |
| No file to restore | `not_applicable`: `every changed non-test file is new (<n> created); the fix undone does not apply`. The same text, with `(0 created)`, appears when no non-test file changed at all. |

Files of the AC store are excluded. Test files are never altered by any wrong version. A path is a test file when it lies under the test root or a `tests/`, `unit_tests/`, `test/` or `__tests__/` folder, is named `*.test.ts`, `*.test.tsx`, `*.spec.ts` or `*.spec.tsx`, or is `conftest.py`. A file named `test_*` or `*_test.py` counts only when a folder above it has the word `test` or `tests` in its name (such as `integration_tests/`) or when it lies at the top of the repository, so `scripts/ac_store/test_enforcement.py` is production code. A Python test beside its code in any other folder does not count.

## Each test answers for its own names

A named version is held per test: a sibling's catch never covers another test. The fix undone runs every in-scope test and also carries a group rule: when no test fails under it, a row with test `""` is `survived` with `no test in scope failed under 'the fix undone'`. A test whose entry names an alias also answers for the fix undone on its own. **Caught** means the test failed under that wrong version by an assertion (the kind rule of `done_proof_kind_support` and `_kind_plugin`) and was `PASSED` on the code as written.

## Preparation

| Step | Command and output |
|---|---|
| 1. List | `wrong_version_writer.py list --ac-ids --ac-root --test-root --base-ref` prints `{owed: [{name, files, scope}], to_prepare, decisions, error, reply_file}`. With `--work-key`, `reply_file` is the absolute path (forward slashes) of a new, empty file for this round, `<workspace>/.leafcutter/wrong-version/<work-key>/<round>/reply.json`; that folder ignores itself, so change status never shows it. Without `--work-key`, or when the step failed, it is `null`. `scope` is `declared` or `derived`. A to-run-later extra also carries `blocking: false` and `origin: "to_run_later"`. |
| 2. Prepare | Agent `test-breaker` (tool `Read` only; never runs tests, never says what would be caught) replies `{work_key, entries: [{name, status: prepared or could_not_prepare, reason, replacements: [{path, old, new}]}], anomalies}`. |
| 3. Write | `wrong_version_writer.py write --work-key --reply -` writes `<git-dir>/leafcutter/work/<work-key>/alterations.json` and `copies/`, and prints `{written, manifest_path, error, entries, ignored_reply_names, preparer_anomalies, preparer_notice}`. `preparer_notice` is the text that stood before the reply's one JSON object (for example a platform warning), word for word, or `null` when there was none or the step stopped before it read the reply; it never passes or fails the work. A second whole object stops the step (`two answers were found`). Exit 1 when it stops. |

Scope per name: `declared` is the union of `in_scope_files` over the entries naming it, minus test files. `derived` is the `A` and `M` paths plus untracked, non-ignored files against the base ref, minus test files and the AC store, sorted. A missing base ref stops the list with `the base ref "<ref>" does not exist, so the files the work changed cannot be worked out`. The work key must be one plain path segment.

Reasons the writer gives for a name it could not prepare (manifest `reason`): `no alteration returned`; `more than one alteration returned`; `old text found <n> times in <file>`; `old text not found in <file>`; `old text is empty in <file>`; `<path> is a test file`; `<path> is outside the repository`; `<path> is inside the version-control folder`; `<path> is not in scope for "<name>"`; `<path> not found`; `<path> is not UTF-8 text`; `malformed reply entry: <field>`; `no reason given`; or the preparer's own reason. One refused replacement refuses the whole name.

Reasons the writer stops (`error`): `the preparer's reply could not be read: <detail>` `the preparer reported failure: <blocker_summary>`, `the reply is empty` (inside the first), `the work key '<key>' is not one plain path segment`, and `internal error: <error>`.

## Result words

Each row of `results` is `{test, wrong_version, result, blocking, detail}`. `blocking` is false for `caught`, `not_in_scope` and `not_applicable`, true otherwise. `unfinished` marks results that leave the work unfinished.

| `result` | Blocking | Unfinished | Meaning and fixed detail text |
|---|---|---|---|
| `caught` | No | No | Failed by an assertion after reaching the code: `failed under '<wv>' by an assertion, after reaching the code`. |
| `survived` | Yes | No | `passed under '<wv>': the test did not notice it`. Stops the work. |
| `did_not_load` | Yes | Yes | `wrong version did not load: not a valid run`, suffixed `(the test file failed to collect)` or `(the failure was an import, name or attribute lookup)`. |
| `not_applied` | Yes | Yes | `wrong version not applied: it changes nothing`. The run is not made. |
| `invalid` | Yes | Yes | The run is not a valid test of the wrong version. Causes below. |
| `not_run` | Yes | Yes | No valid result: `the run was cut short (<timeout, crash, interrupted or unreadable>): <detail>`, `the test produced no result in this run`, `the test ended <OUTCOME>, neither passed nor failed`, the baseline row `the run on the code as written was cut short (<status>): <detail>` (reason `unfinished`), and the database, no-copy and put-back rows. |
| `not_executed` | Yes | Yes | `not executed: the test runs none of the changed lines`. The test never ran a line the wrong version changes on the run on the code as written, so the wrong version could not reach it. It is not a survivor and does not mean the test is weak. See [Reached or not executed](#reached-or-not-executed). |
| `not_in_scope` | No | No | A test outside scope, or an unusable to-run-later note. |
| `not_applicable` | No | No | The fix undone has nothing to restore. |

`could_not_prepare` is not a row result. It appears only as the `result` of an `unfinished[]` entry (`{wrong_version, result, detail}`) whose detail starts with `wrong version could not be prepared`.

**Causes of `invalid`:**

| Cause | Detail |
|---|---|
| Manifest entry not prepared | `wrong version could not be prepared: <reason>` |
| Name without manifest entry | `wrong version could not be prepared: no entry in the alterations manifest`, plus ` (the alterations manifest is unreadable: <error>)` when the file could not be read. |
| Manifest file outside the name's scope | `not prepared: <path> is not in scope for "<name>"` |
| Manifest cannot be applied | `wrong version could not be prepared:` then `the manifest names a path outside the repository`, `the alteration would change a test file: <path>`, `the altered file does not exist as written: <path>`, `the altered copy of <path> cannot be read: <error>`, `the manifest entry names no file`, or `a file to alter cannot be read (<error>); nothing was altered`. |
| Fix undone cannot be undone | See the status table above, or `the fix undone could not be prepared from git: <error>`. |
| Derived scope cannot be worked out | `not prepared: <git or base-ref error>` |
| An AC record cannot be read | `declared_ac_record_unavailable: <ids>` (test `""`). |
| Test not found or not resolved | See [Scope](#scope-which-tests-are-in-scope). |
| Failure kind unknown | `the kind of the failure could not be determined from the run` |
| The suite put the correct code back | `the suite put the correct code back before the tests ran: <object> held the code as written`. See [Database tests](#database-tests). |
| The test read the workspace, or was not shown to read the copy | `invalid run: the test ran the workspace's code and not the altered copy` (it, or a Python process it started, opened or imported the workspace's own file of an altered one; a read at collection counts for the whole module). Or `invalid run: the test was not shown to read the altered copy (it may read the workspace's code)` plus `: it still passed with the altered file made unloadable in the copy` or `: the extra run was cut short (<status>)`. That extra run repeats the wrong version's tests when one passed and either runs under vitest or the run read the workspace or started a process; `.sql` files are not made unloadable. |
| Bad `--record` key (runner CLI) | `record: ticket key '<key>' is not one plain path segment` |

## Reached or not executed

The baseline run on the code as written is traced (standard library only, no coverage dependency) for the files the named wrong versions alter. The trace plugin `_wvr_trace_plugin.py` joins the same single pytest run as the kind and database plugins. `_wvr_effect.changed_lines` gives the as-written line numbers a wrong version changes (every as-written line of a replace or delete; for a pure insert, the line before the insertion point, or line 1 at the top). `_wvr_effect.reached` then answers per test:

| Answer | When | Row |
|---|---|---|
| reached | The test ran at least one changed line of a traceable file. | Decided by its run, as before. |
| not reached | Every altered file is traceable and the test ran none of the changed lines. | `not_executed`, whatever its outcome under the wrong version. |
| not traceable | An altered file is not traceable. | Decided by its run; the detail gains `; run-or-not-run could not be traced for <file>`. |

Rules:

- A line run inside a test counts for that test only when that test ran it; another test running it does not count.
- A line run at import or collection time, before any test starts (a module-level constant), counts as run by every test of the run.
- A file is traceable only when it ends in `.py` and lies inside the repository. SQL, JS and YAML files are not traceable, so such a wrong version is never `not_executed` for that reason alone.
- A missing or unreadable trace output makes every file of that run not traceable (verdicts come from the run as before) and is logged at WARNING.
- The fix undone is never `not_executed`; its group rule applies as before.
- A to-run-later extra's `not_executed` row is non-blocking like its other rows.

Source: TQ-500g-1-xiv.

## Verdict and stop reasons

A drive ended by the [overall time limit](#time-limits) has `outcome` and `reason` `timed out: the gate's overall time limit was reached in the step '<step>'`, a `timed_out` key, and in `results` the decided rows plus one `not_run` row with test `""`. The runner prints one JSON object and exits 0 if and only if `gate_passed` is true: `{gate_passed, applicable, verified, outcome, reason, results, survivors, unfinished, non_blocking_survivors}`. `survivors` and `non_blocking_survivors` list `{test, wrong_version}`. `verified` means every owed run was validly made; it can be true while survivors stop the work, and it is not "passed". It can also be true on a not-applicable verdict that lists `not_in_scope` rows.

| `outcome` | When |
|---|---|
| `wrong-version runs passed: every wrong version was caught` | `reason` is null. |
| `wrong-version runs stopped the work: <reason>` | Any reason below except a stop message. |
| `wrong-version runs not applicable: no source requirement` | `--ac-ids` empty. `applicable` false, `gate_passed` true. |
| `wrong-version runs not applicable: no covering test declares a wrong version or the discrimination angle` | Nothing in scope. `applicable` false, `gate_passed` true. |

| `reason` | Stops the work because |
|---|---|
| `null` | Nothing stops it. |
| `survivor` | A blocking row is `survived`. Outranks `unfinished`. |
| `unfinished` | A blocking row is `did_not_load`, `not_applied`, `invalid`, `not_run` or `not_executed`. A survivor outranks it. |
| `failing on the code as written` | The baseline run failed. |
| `the code may still be altered: <path> <why>; the copy of the code as written is kept at <absolute path>` | The put-back failed. The outcome carries the same text. |
| `the database was not put back: <objects> still differs from the code as written` | The database put-back failed (`... could not be verified against the code as written` when unverifiable). |
| `declared_ac_record_unavailable: <ids>` | An AC record cannot be read. |
| `the copy of the code as written could not be made: <why>`, `the copy was not made: <why>`, `the files to copy could not be listed: <why>` (or `read`) | No copy, so no wrong version runs; a `not_run` row and the outcome carry the same text. The writer's `list` and `write` give it as `error`. |
| `internal error: <error>` | The runner failed; recovery text is appended when the code may be altered. The outcome carries the same text, with no prefix. |
| `record: <error>` | With `--record`, the verdict record could not be written; `gate_passed` becomes false. The outcome is left as the runner printed it. |

## The finish command

`wrong_version_gate.py finish --work-key --reply <path or -> [--ac-ids] --ac-root --test-root --base-ref [--record]` is the one command a route runs before commit. `--reply -` reads the reply from stdin; a path reads that file, which is never changed. A path that does not exist, is a folder or cannot be read is refused by name on stderr. An empty file is an empty reply. It prints `{gate_passed, stopped_at, sweep, writer, verdict, pins, outcome, limit_seconds, timed_out, statement, prepared_versions, kept}` and exits 0 if and only if `gate_passed` is true. The step runs deliberately weakened copies of the code, to test the tests: the first stderr line and `statement` say so, and `--statement` accepts exactly the text `runs deliberately weakened copies of the code, to test the tests` (it changes nothing). `prepared_versions` lists `{name, files, source}` of each prepared wrong version, without replacement text. `kept` is `{reply, versions, error}`: absolute paths under `<git-dir>/leafcutter/kept/<work-key>/<round>/` to the reply as received and to the manifest and altered copies (`null` when that thing does not exist, so `versions` is `null` when no version was prepared). `error` is `null`, or says why the reply or the versions could not be kept; `gate_passed` is then false (`stopped_at` is `write` when the run got that far, and no wrong version is run). Nothing removes them before the workspace is cleared. Order: `consumer_sweep.py check`, then the writer's `write`, then the runner's `run`, then the writer's `pin` step, which records the work's proven replacements for the next run ([wrong-version-pins.md](wrong-version-pins.md)).

| Case | `gate_passed` | `stopped_at` | `sweep` / `writer` / `verdict` |
|---|---|---|---|
| Sweep check did not pass | false | `"sweep"` | sweep object / null / null. Neither writer nor runner is called. |
| Writer did not write a manifest | false | `"write"` | sweep / writer object / null. The runner is not called. |
| Runner ran, but the pins could not be written | false | `"pin"` | all three objects; `pins` is the pin step's answer or null. A pin-write failure fails the gate (TQ-500g-1-xi). |
| Runner ran and the pins were written | the verdict's `gate_passed` | `null` | all three objects, plus `pins`. |
| With `--record`: invalid ticket key, the earlier `wrong_version.json` cannot be removed, or a `--reply` path that cannot be read (also without `--record`) | false | `null` | all three null. |

### Time limits

`--limit-seconds <n>` (default 3600) is one limit for all of `finish`, counted from its start, the copy included; every test run and inner step gets only what is left. Each sweep side and the run on the code as written may use all of it. One wrong-version run gets the larger of 30 seconds plus 300 per test file (330 for one) and twice the time the whole run on the code as written took; a hanging one is stopped and `not_run` (the detail names its limit), its code is put back, the next wrong version runs and the work does not pass. A positive `LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS` replaces the limit of every test run, sweep included, never the overall one. A database wrong version's run is cut 120 seconds early, so that the put-back fits.

Every answer adds `limit_seconds`, `outcome` (`passed`, `refused` or `timed_out`) and `timed_out` (`null`, or `{step, wrong_version, number, of, test_file, rows}`; all but `rows` may be `null`). A step that waits on `finish` reads `limit_seconds` and waits longer: at the limit the answer may take up to 30 more seconds. It then has `gate_passed` false, `outcome` `timed_out`, exit 1, `stopped_at` `"sweep"`, `"write"`, `"pin"` or `null`, and the objects of what had finished; with `--record`, no verdict record stays. `step` is `sweep`, `preparation`, `run on the code as written`, `wrong version` (`number` `of` `of` says which), `wrong-version runs` or `recording of the proven replacements`; `rows` holds the rows already decided. It is neither a survivor nor a weakening.

The step cut off stops its own run and reports; if it is still silent 20 seconds after the limit, `finish` stops it and answers itself. That answer adds `timed_out.note` (`the test database may still hold the wrong version`) when a database wrong version had not been reported as put back. Each inner step and test run starts through `_wvg_guard.py`, which stops its whole process tree (also when `finish` is killed), so no test process is left running.

**Route halts.** A halt payload carries `gate: "wrong_version_gate"`, `wrong_version_step` and `wrong_version_detail` (the parsed reply verbatim), and a message that starts `Wrong-version <step> step did not pass: <json>` and ends with a route-specific note (for example `No PR is opened.`, `No ticket was dispatched.`, `No phase agent was spawned.`). Two steps use their own message: `batch-serial-check` reads `This ticket owes wrong-version runs but its batch ran in parallel; no wrong-version step ran.`, and the `input-check` at the drive head of `/build-feature` and the single-ticket route reads `Wrong-version inputs are not plain values, no command was run: <json>`. Steps: `input-check` (not on the fast lane), `recover`, `list`, `finish`, and `batch-serial-check` (`/build-feature` and `/build-epic`). `/build-epic` also halts with `gate: "gate_verdict_marker"` and `marker_step` `input-check` or `open`, message `Gate-verdict marker <step> did not pass for <ticket path>: <json>. The ticket-supervisor was not dispatched.` The fast lane releases its claimed ACs on a halt.

**Relay failures (`/build-feature`, single-ticket route; TQ-500g-1-xx).** A command-step reply with no readable JSON answer on stdout (empty, prose, a decline, a failed dispatch) is the relay failing, not the step: the same command is dispatched once more under the same label. If the second reply is no better, the halt carries `wrong_version_relay_failure: true`, `wrong_version_detail` holds the executor's `exit_status`, `stdout`, `stderr`, `declined` and `reason`, and the message reads `Wrong-version <step> step: no readable answer came back from the command runner, twice (relay failure, not a gate refusal) ...`. A readable refusal is never retried.

**Sweep hand-back (`/build-feature`, single-ticket route; TQ-500g-3-vii).** When finish stops at the sweep with reason `unlisted` or `sweep list missing`, the route dispatches `test-writer` once (label `bf-wv-sweep-handback` / `bt-wv-sweep-handback`) with the unlisted edits, to record each strengthening and undo or hand back each weakening; on `ok` it runs finish once more. Any other answer halts with `wrong_version_step: "sweep-handback"` and `wrong_version_sweep_handback: {status, message, handoff_target}`. Other sweep reasons are not handed back.

**Leftovers in an epic run (`/build-feature`; TQ-500g-3-vi).** A batch of tickets that owe runs runs one ticket per chunk in the one worktree. After a chunk whose ticket halted, when a later ticket of the batch owes runs, `consumer_sweep.py unlisted` names the edits to existing tests no recorded list names (label `bf-wv-leftovers`); after every halting batch the dirty state is read once, as before, and the same question is asked when modified files remain. Any such edit, or an unreadable answer, withholds every later ticket of the run before a phase agent is dispatched: its `unbuilt` entry carries `withheld_by_leftover_test_edits` and the return carries `leftover_test_edits`, because each later ticket's sweep check reads the whole working tree and would stop on them. Other leftovers keep the files_touched-overlap rule; staged leftovers or an unreadable dirty state stop the run at the end of the batch, as before (the ask between chunks only looks for test edits, and same-batch siblings are never overlap-withheld). These route rules are one source, `templates/workflows-js/_shared/wrong-version-steps.js`, filled into both heavy routes at build.

## Put-back

| Topic | Rule |
|---|---|
| The copy | Altered code is applied, run and put back only in a throwaway copy outside the workspace: no run applies an alteration to a workspace file, also not when no copy can be made. `run` makes one when it has a test to run; the writer's `list` and `write` only for the load check. The workspace's interpreter runs it, with the copy's `src/` and root first on the import path. |
| Contents | Every tracked and every untracked, not ignored file as now written (a deleted one stays absent); ignored files and folders, `.env` included; its own git repository, borrowing the workspace's objects, with its refs, HEAD, index, local settings and a remote that reaches nothing. Left out of the ignored ones: virtual environments (`.venv`, `venv`, folders with `pyvenv.cfg`), `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.leafcutter/wrong-version/`, `.leafcutter/paused_runs/`, and `node_modules` except in or above the project folder of a vitest test in scope. The ignored files may total 2048 MB (2 GB), or the whole number of megabytes in `LEAFCUTTER_WRONG_VERSION_COPY_LIMIT_MB` (any other value is refused); above that no copy is made and the reason names the largest ignored folder and its size. |
| Environment | For the test processes, a value that is an absolute path into the workspace, a list of paths, or a URL naming such a path points to the copy instead; `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_COMMON_DIR` and `GIT_OBJECT_DIRECTORY` are removed. Unchanged: paths into a left-out virtual environment, the `wrong-version-runs/` folder itself and the progress-file variable. |
| Put-back | In the copy. `<git-dir>/leafcutter/wrong-version-runs/<run-id>/` (`<YYYYMMDDTHHMMSS>-<pid>`) holds the as-written files (`copy-<n>-<file name>`) and `journal.json`, written durably before a file is altered. Each file is put back and byte-compared, the journal renamed `journal.done`, the folder cleared; `git stash`, `checkout` and `restore` are never used. A timeout, crash or interruption gives `not_run`; a failed put-back stops the run. |
| Left behind | The copy is removed however the step ends. A killed run, or one `finish` stopped at its time limit, can leave it (the workspace stays as written); the next `run` (with `--ac-ids`), `recover` or new copy removes it. A copy that cannot be removed changes no verdict and is named: `; the throwaway copy could not be removed: <path>` in the runner's `outcome` and `recover`'s `detail`, and `copy_not_removed` (paths) in a writer answer such as `list`'s. |
| Recovery | `wrong_version_runner.py recover` prints `{restored, ok, copy_dir, detail}`; a `run` with `--ac-ids` starts with the same recovery. It removes left-over copies and puts code back only from an open journal that names the workspace (left by an older version); a closed run folder is never restored. **`the code may still be altered`** after a wrong version, or in the writer's `error`, means a file in the copy. From the recovery (row with empty `wrong_version`) it means a workspace file: commit nothing, run `python <scripts>/build_orchestration/wrong_version_runner.py recover` from the worktree, and while `ok` is false compare the file with the copy at the path given and keep that run folder; then re-drive. |

## Database tests

A test is a database test only when its `test_spec` entry says `requires_db: true`. The runner calls `check_test_db(<repo root>)` once per run, and only when some in-scope test is a database test.

| Status | Rows of the database tests |
|---|---|
| `reachable` | Run. |
| `not_configured`, `invalid`, `config_error`, `check_failed` | `not_run` with `<status>: <message>`. |
| `unreachable` | `not_run` with `unreachable: the configured database could not be reached (testing_context.db_connection_test)`. |

Non-database tests still run. The catalogue check applies only when an alteration changes a `.sql` file and an in-scope database test runs. The plugin `_wvr_db_plugin`, loaded into the same single `pytest` run, installs the altered `CREATE [OR REPLACE] FUNCTION` / `PROCEDURE` definitions at session start, before any `setUpClass`. After each database test's call phase it reads `pg_proc.prosrc` on its own connection and compares the whitespace-normalised body.

| Catalogue held | Row |
|---|---|
| The wrong version | The row stands. |
| The code as written | `invalid`: the suite re-installed the correct code before the tests ran. Install from the source files the work changes. |
| Neither, unreadable, or no capture | `not_run` (`the catalogue held neither version of <objects>`, `the catalogue could not be read (<error>)`). |
| No difference | `not_run`: `the wrong version and the code as written are indistinguishable in the catalogue` |
| Objects not identifiable | `not_run`: `the database objects of <file> cannot be identified unambiguously` |
| No driver | `not_run`: `no PostgreSQL driver importable in the test interpreter (tried psycopg2, psycopg, pg8000)` |

The baseline installs the as-written definitions; when that fails the rows read `the code as written was not installed in the test database for this run: <why>`. Stop messages name objects, never an address. The address comes only from `resolve_test_db_address`; any address in a doc is the placeholder `postgresql://<user>:<password>@<host>:<port>/<database>`.

## To-run-later extras

The file `<git-dir>/leafcutter/to-run-later/<ac-id>.json`, written by `sql-test-writer`, has the shape `{ac_id, to_run_later: [{test, wrong_version, reason}]}`. Extras run and are reported, but every row has `blocking` false and a surviving extra goes into `non_blocking_survivors`, never `survivors`. An extra spelled like a `must_catch` name of the same test, or like the fix undone, stays the blocking named version. An unreadable file or entry, or an extra whose test is not a resolved in-scope test, gives one non-blocking `not_in_scope` row; nothing is dropped silently.

## Reading of runs

One reader, `pytest_outcome_reader`, is shared by done proof, the red-baseline reader, the runner (`_wvr_pytest`) and the sweep's runs. A `SUBFAILED` line makes its test `FAILED`; a test that failed in any sub-case is failed. Exit 1 with no parsed failing test is **inconclusive**. The runner folds parametrised cases per test; the worst wins.

| Reader | Inconclusive becomes |
|---|---|
| Wrong-version runner | `not_run`: `the run was cut short (unreadable): ...` (unfinished). |
| Done proof | The AC is not eligible: `could not verify <ac-id>: the run did not finish -- ...` |
| Red baseline | Neither red nor green. |
| Sweep | Reason `inconclusive`. |

## Routes

Every route calls the same CLIs with `--base-ref HEAD` through the executor `command-step-runner`, except the `/build-epic` list and finish steps, which the `ticket-supervisor` runs as its own Bash calls. The rule lives once, in Python; the workflow files and the skill copy only a thin dispatch.

| Route | File | Labels | Where it runs |
|---|---|---|---|
| Fast lane | `fast-lane-ship.js` | `fastlane-wv-recover`, `fastlane-wv-list`, `fastlane-wv-test-breaker`, `fastlane-wv-finish` | Phase `Wrong-Version Runs`, after Review, Changelog and Knowledge Routing, before Commit. Recover only when the workspace was reused. Work key is the target AC id. |
| `/build-feature` | `build-feature.js` | `bf-wv-recover`, `bf-wv-list`, `bf-wv-test-breaker`, `bf-wv-finish` | Recover once at the drive head when the worktree was reused. List, `test-breaker` and finish run before every commit dispatch. One ticket per chunk unless every ticket has an empty `source_ac`. |
| Single ticket | `build-ticket.js` | `bt-wv-*` (same four steps) | Recover on every drive, after the Worktree Guard. The sequence runs before every commit dispatch. |
| `/build-epic` | `build-epic.js`, skill `building-epics` §5.10 | `be-wv-recover`, `be-gate-marker-close-all`, `be-gate-marker-open`, `be-gate-marker-close` | Recover and close-all at the drive head; open and close around each `ticket-supervisor`. The supervisor runs list, `test-breaker` and `finish ... --record "<ticket_key>"` (§5.10.2) inside the commit lock before every commit spawn. One ticket per chunk when any ticket owes runs or its `source_ac` cannot be read. |

## The /build-epic backstop

Records live in `<git-dir>/leafcutter/gate-verdicts/<ticket-key>/`: `open.json` (the marker, with a `source_ac` snapshot), `red_baseline.json` and `wrong_version.json`. They are written only by the gate CLIs (`gate_verdict_records.py open` / `close`, and `--record`). The pre-commit hook `check-build-epic-gate-verdicts` blocks, with these words:

| Block message |
|---|
| `<key>: red-baseline verdict is missing` / `unreadable` (and `wrong-version verdict is ...`) |
| `<key>: <label> verdict did not pass: <why>` |
| `<key>: <label> verdict says not applicable but the ticket has a source_ac` |
| `<key>: <label> verdict says passed but its rows show a surviving wrong version: <names>` |
| `<key>: <label> record is for [ids] but the ticket's source_ac is [ids]` |
| `<key>: wrong-version verdict is out of date for the code as it now stands (<path>)` |
| `<key>: the marker has no readable source_ac, so the verdicts cannot be tied to the ticket` |
| `code is staged but no ticket file of an open marker is (<keys>); stage the ticket file being committed. ...` |

Remedy: re-run the gate, or stage the marked ticket file. Records and markers are never edited by hand. `git commit --no-verify` bypasses the hook.

## Consumer-test sweep

Before the runs, `finish` calls `consumer_sweep.py check` on every route, also with no `--ac-ids`. Full tables: [Consumer-test sweep](consumer-test-sweep.md).

- **Must be listed:** every edit to an existing test, fixture, helper, constant, import, top-level call, block or mark in an existing test file or `conftest.py`. The `test-writer` records the list once, after its last edit: `consumer_sweep.py record --work-key --test-root --base-ref HEAD`.
- **Counts as weakening:** a test that passed at the base and is now skipped, expected to fail (`XFAIL` or `XPASS`) or removed (`weakened`); fewer assertions, a looser comparison, a wider tolerance or an assertion made conditional or cut off by an early exit (`loosened`).
- **The one exit:** a `removed` entry with a note, for a test deleted with the code it tested. It excuses absence only, never a skip or an expected failure.
- **Reasons, in precedence order:** `unlisted`, `sweep list missing`, `weakened`, `loosened`, `inconclusive`. An internal error sets `error` and `passed` is false. A check cut by the [overall limit](#time-limits) reads reason `timed out`, with `timed_out`.

## If a run stops the work

No flag turns the runs off. Deleting `must_catch` names, narrowing `in_scope_files`, adding `skip` or `xfail` marks, and editing a manifest, list or record are weakenings, never fixes. On `timed_out`, look at `timed_out.step` and `test_file` for the slow or hanging test; fix it, or run again with a larger `--limit-seconds`.

| Stop | What to do |
|---|---|
| `survived` | Strengthen the named test so it fails under that wrong version: assert the distinguishing value, use distinct fixture values (`retry_due` distinct from `refresh_due`), add a control row. Then re-drive. |
| `not_executed` | The test never ran a line the wrong version changes. Make the test run the changed code (call the function the name describes), or, if the wrong version alters the wrong line, re-drive so it is prepared again. Do not weaken the name. |
| `could_not_prepare` | The name describes code that does not exist or is too vague. Amend the AC's `must_catch` name or `in_scope_files` through the AC authoring path. |
| `did_not_load` | Re-drive so the version is prepared again. If it recurs, see Known limits. |
| `failing on the code as written` | Fix the code or the test first; if the detail names left-out folders, the test may need one of them. |
| Database `not_run` | Configure `testing_context.db_connection_test` or install a driver. |
| Re-deploy `invalid` | Install the database objects from the source files the work changes. |
| Sweep stop | Undo the weakening, or hand the test back. |

## Known limits

| Limit | Source AC |
|---|---|
| The kind rule classifies by exception type, so a wrong version that makes a test raise `AttributeError` reads `did_not_load`. This errs safe. | TQ-500g-1-i |
| A re-deploy inside a test's own uncommitted transaction cannot be seen from the plugin's separate connection. | TQ-500g-2-i |
| A wrong version caught only in `setUpClass` or setup has no call-phase capture and reads `not_run`. | TQ-500g-2-i |
| The real PostgreSQL catalogue query is tested only against stand-in drivers, not in CI. Only `CREATE FUNCTION` / `PROCEDURE` objects are identified. | TQ-500g-2-i |
| Run-or-not-run is traced for `.py` files inside the repository only; other files keep their run-decided verdict. | TQ-500g-1-xiv |
| `verified` can read true together with `applicable: false` when covering tests exist but none is in scope (known issue, filed). | — |
| In a shared-worktree parallel batch, a sibling's unlisted edit can stop another ticket's finish. | TQ-500g-3 |
| On `/build-epic` the backstop is bypassed by `--no-verify`. | TQ-500g-1-viii |
| A tracked relative link that points outside the workspace is remade with an absolute target, so git in the copy shows it as changed. | TQ-500g-1-xxvii |
| No route yet takes its own wait from `limit_seconds`, so a command runner with a shorter limit can end before `finish` answers. | TQ-500g-1-xxxi |

Sweep gaps left to `pr-reviewer` are listed on the [sweep page](consumer-test-sweep.md#known-limits).

## See Also

- [Consumer-test sweep](consumer-test-sweep.md) — the sweep's lists, checks and tables.
- [How to write a test that catches the plausible wrong version](../how-to/write-a-test-that-catches-the-wrong-version.md) — writing the guarding test.
- [Test angles](../testing/test-angles.md) — the discrimination angle.
- [AC schema](ac-schema.md) — `test_spec`, `must_catch`, `in_scope_files`, `requires_db`.
- [Build orchestration](../architecture/components/build-orchestration.md) — owner of the runner, writer, gate and sweep.
- `scripts/build_orchestration/wrong_version_runner.py`, `wrong_version_writer.py`, `wrong_version_gate.py`, `gate_verdict_records.py` — implementation.
- `templates/skills/building-epics/SKILL.md` §5.10 — the `/build-epic` instructions.
