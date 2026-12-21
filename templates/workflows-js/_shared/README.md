# `_shared/` -- single sources inlined into workflows

Files here are not deployed as workflows (the workflow glob is shallow). Each is the single
tracked source of a block that `scripts/build_phases_workflows.py` copies between a marker pair
in every consuming workflow template, because E2 workflow bodies cannot `require` (ADR-030).

| File | Markers | What it holds |
|---|---|---|
| `workspace-answer.js` | `// WORKSPACE-ANSWER-START` / `// WORKSPACE-ANSWER-END` | The acceptance predicate for the workspace maker's answer, the one shell-step reply check (`shellStepReply`), and the single dispatch helpers that send the maker command to `shell-runner` (BO-4300c-3, ADR-070) |
| `commit-answer.js` | `// COMMIT-ANSWER-START` / `// COMMIT-ANSWER-END` | `decideCommitAnswer(reply, history)`: a pure decision (continue / retry / engage / stop / report) for every commit-step reply; the configured retry ceiling and reason-code families are filled from `config/commit_step.json` at install; engages a specialist at most once and only for an `engage-specialist` remedy with a usable demand (BO-4500b-3). Awaiting adoption by routes: see `awaiting-adoption.json` |
| `wrong-version-steps.js` | `// WRONG-VERSION-STEPS-START` / `// WRONG-VERSION-STEPS-END` | The heavy routes' wrong-version steps (recover, list with `--work-key`, test-breaker only for the list's `to_prepare` (TQ-500g-1-xi), finish) with the one-retry relay rule (TQ-500g-1-xx), the sweep hand-back to test-writer (TQ-500g-3-vii), and `/build-feature`'s leftover reader for epic runs (TQ-500g-3-vi). Consumers: `build-feature.js`, `build-ticket.js`; each declares `const WV` above the pair |
| `prerequisite-gate.js` | `// PREREQUISITE-GATE-START` / `// PREREQUISITE-GATE-END` | `prerequisiteGate(entries, ticketPath, worktreePath, readRecord)`: the single-ticket route's depends_on gate (BO-100e-1-ii). Resolves each entry beside the dependant's own ticket as `build-feature.js`'s `resolveDependsOnPath()` does, releases only on prerequisites whose record reads `status: done`, and reports an entry that resolves to no file as `unresolved_reference`. Consumer: `build-ticket.js` |
| `pause-store.js` | `// PAUSE-STORE-START` / `// PAUSE-STORE-END` | The pause-record machinery of `plan-feature.js`: the one-command pause-store step (`pauseStoreStep`), the retried read (`readPauseRecordWithRetry`), `peekPausedGateId`, the uncleared-record note (`noteClear`, `pauseClearNote`), `resolveGate` and `pauseAtGate` (ACD-1300e-3). Sits after the WORKSPACE-ANSWER block and uses its shell-step helpers; `resolveGateInner` stays in the workflow |

Rules:
- Edit the source here, never a copy inside a workflow. A template whose marker pair already
  holds text fails the build; a second build writes nothing.
- A decline, prose, non-JSON or result-less reply ends the run quoting it (up to 2 KB); no
  fallback to the current checkout, epic folder or start folder.
- Related: [ADR-070](../../../docs/architecture/adrs/ADR-070-shell-runner-runs-workflow-shell-commands.md),
  [shell-runner reference](../../../docs/agents/utility/shell-runner.md).
