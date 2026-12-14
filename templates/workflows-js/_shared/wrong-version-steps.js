// --- Wrong-Version Runs (TQ-500g-1-vi): thin dispatch, fail-closed parses; the rules live in Python. ONE source for
// build-feature.js and build-ticket.js (formerly a hand-kept twin copy); each route declares `WV` ("bf" / "bt") and
// `WV_OUT` (its output root; a shared block holds no config placeholder) just above its marker pair.
const WV_RUNNER_SCHEMA = { type: "object", properties: { command: { type: "string" }, workspace: { type: "string" }, exit_status: { type: "integer" },
  stdout: { type: "string" }, stderr: { type: "string" }, declined: { type: "boolean" }, step: { type: "string" }, agent: { type: "string" }, reason: { type: "string" } } };
const wvRoot = () => String(resolvedTarget.worktree_path).replace(/\\/g, "/");
const wvPy = (script, args) => `python "${wvRoot()}"/${WV_OUT}/scripts/build_orchestration/${script}.py ${args}`;
const wvBad = (...vals) => vals.flat().filter((s) => typeof s !== "string" || !/^[A-Za-z0-9._-]+$/.test(s)).concat(/["$`\n\r]/.test(wvRoot()) ? [wvRoot()] : []);
// TQ-500g-1-xx: a reply carrying no readable JSON answer is the RELAY failing, not the step: it is asked once
// more, and a second unreadable reply is a relay failure (relay_failure: true) -- never a gate refusal.
const wvClip = (s) => (typeof s === "string" && s.length > 2000 ? `${s.slice(0, 2000)}...[truncated]` : s);
async function wvStepOnce(label, command, workKey) {
  try {
    const reply = await agent(JSON.stringify({ step: label, command, target: { workspace: resolvedTarget.worktree_path, run_id: workKey } }),
      { agentType: "command-step-runner", schema: WV_RUNNER_SCHEMA, label, phase: "Wrong-Version Runs" });
    const parsed = reply ? parseStepJson(reply.stdout) : null;
    if (parsed) return parsed;
    const r = reply && typeof reply === "object" ? reply : {};
    return { relay_failure: true, exit_status: Number.isInteger(r.exit_status) ? r.exit_status : null, stdout: wvClip(typeof r.stdout === "string" ? r.stdout : null),
      stderr: wvClip(typeof r.stderr === "string" ? r.stderr : null), declined: r.declined === true, reason: typeof r.reason === "string" ? r.reason : null };
  } catch (err) { return { relay_failure: true, exit_status: null, stdout: null, stderr: null, declined: false, reason: `the executor dispatch failed: ${err && err.message ? err.message : String(err)}` }; }
}
async function wvStep(label, command, workKey) {
  const first = await wvStepOnce(label, command, workKey);
  if (!first.relay_failure) return first;
  const second = await wvStepOnce(label, command, workKey);
  return second.relay_failure ? { ...second, attempts: 2 } : second;
}
const wvMessage = (step, detail) => (detail && detail.relay_failure === true
  ? `Wrong-version ${step} step: no readable answer came back from the command runner, twice (relay failure, not a gate refusal). Exit status ${detail.exit_status}; stderr: ${JSON.stringify(detail.stderr)}${detail.reason ? `; ${detail.reason}` : ""}`
  : `Wrong-version ${step} step did not pass: ${JSON.stringify(detail)}`);
async function wvRecover(workKey) {
  const unsafe = wvBad(workKey);
  if (unsafe.length) return { step: "input-check", detail: unsafe, message: `Wrong-version inputs are not plain values, no command was run: ${JSON.stringify(unsafe)}` };
  const recovered = await wvStep(`${WV}-wv-recover`, wvPy("wrong_version_runner", `recover --test-root "${wvRoot()}"`), workKey);
  return !recovered || recovered.ok !== true ? { step: "recover", detail: recovered, message: wvMessage("recover", recovered) } : null;
}
// TQ-500g-3-vii: finish stopped at the sweep on existing-test edits no list names (e.g. a coder's): hand them back to test-writer ONCE.
const wvSweepUnlisted = (fin) => !!fin && fin.gate_passed === false && fin.stopped_at === "sweep" && !!fin.sweep
  && ["unlisted", "sweep list missing"].includes(fin.sweep.reason) && Array.isArray(fin.sweep.unlisted) && fin.sweep.unlisted.length > 0;
async function wvSweepHandback(workKey, ticketPath, sweep) {
  try {
    const r = await agent(
      `You are the test-writer phase agent for ticket: ${ticketPath}, RE-DISPATCHED by the before-commit sweep check (wrong_version_gate.py finish runs consumer_sweep.py check). ` +
      `It found edits to existing tests or fixtures that no sweep list names; they were made after your list was recorded, most likely by a later phase such as a coder. Unlisted edits: ${JSON.stringify(sweep.unlisted)}. ` +
      `Apply your "Existing-Test Sweep" section to exactly these edits: record each edit that is a strengthening with consumer_sweep.py record --work-key ${workKey}; never record a weakening -- undo it, or hand it back with status handoff naming the agent that made it. ` +
      `Do not edit production code. Return status ok only when every listed edit is recorded or undone. ` +
      `Fill the reply tool's fields directly: "status" (ok | blocker | failed | handoff), "message", and "handoff_target" when status is handoff.` +
      `\n\nYou WERE invoked with the arguments below. Your sign-off protocol is therefore in force: record your outcome in this ticket's own record before you return.\n` +
      `ticket_path: ${ticketPath}\nworktree_path: ${resolvedTarget.worktree_path}`,
      { agentType: "test-writer", schema: PHASE_RESULT_SCHEMA, label: `${WV}-wv-sweep-handback`, phase: "Wrong-Version Runs" });
    return r && typeof r === "object" ? r : { status: "failed", message: "test-writer returned no reply" };
  } catch (err) { return { status: "failed", message: `test-writer dispatch failed: ${err && err.message ? err.message : String(err)}` }; }
}
async function wvRuns(workKey, ids, ticketPath) {
  const flags = `--ac-root "${wvRoot()}/${AC_STORE_REL_PATH}" --test-root "${wvRoot()}" --base-ref HEAD`, idArg = ids.length ? `--ac-ids "${ids.join(",")}" ` : "";
  const halt = (step, detail, extra) => ({ halt: { step, detail, message: wvMessage(step, detail), ...(extra || {}) }, outcome: null });
  const unsafe = wvBad(workKey, ids);
  if (unsafe.length) return halt("input-check", unsafe);
  let reply = "";
  if (ids.length) {
    // TQ-500g-1-xi: list per work key; only to_prepare (new, retargeted or reworded names) goes to test-breaker.
    const listed = await wvStep(`${WV}-wv-list`, wvPy("wrong_version_writer", `list --work-key "${workKey}" ${idArg}${flags}`), workKey);
    if (!listed || !Array.isArray(listed.owed) || !Array.isArray(listed.to_prepare) || listed.error !== null) return halt("list", listed);
    if (listed.to_prepare.length) {
      try {
        const raw = await agent(`Prepare the owed wrong versions. Input: ${JSON.stringify({ work_key: workKey, repo_root: resolvedTarget.worktree_path, requirement_ids: ids, wrong_versions: listed.to_prepare })}`,
          { agentType: "test-breaker", label: `${WV}-wv-test-breaker`, phase: "Wrong-Version Runs" });
        reply = typeof raw === "string" ? raw : raw ? JSON.stringify(raw) : "";
      } catch { reply = ""; }
    }
  }
  let delim = "WV_REPLY_EOF";
  while (reply.includes(delim)) delim += "_X";
  const finish = () => wvStep(`${WV}-wv-finish`, `${wvPy("wrong_version_gate", `finish --work-key "${workKey}" --reply - ${idArg}${flags}`)} <<'${delim}'\n${reply}${reply ? "\n" : ""}${delim}`, workKey);
  let fin = await finish();
  if (wvSweepUnlisted(fin) && ticketPath) {
    const back = await wvSweepHandback(workKey, ticketPath, fin.sweep);
    if (back.status !== "ok") {
      return halt("sweep-handback", fin, { sweep_handback: { status: back.status || null, message: back.message || null, handoff_target: back.handoff_target || null },
        message: `Wrong-version finish stopped at the sweep on ${fin.sweep.unlisted.length} unlisted edit(s) to existing tests; they were handed back to test-writer, which answered ${JSON.stringify(back.status || null)}: ${back.message || ""}` });
    }
    fin = await finish(); // the sweep stopped finish before the writer or runner ran, so running it again repeats nothing
  }
  if (!fin || typeof fin.gate_passed !== "boolean" || !fin.gate_passed) return halt("finish", fin);
  const verdict = fin.verdict || {};
  return { halt: null, outcome: verdict.outcome === undefined ? null : verdict.outcome };
}
const wvStem = (p) => String(p).replace(/\\/g, "/").split("/").filter(Boolean).pop().replace(/\.md$/i, "");
const wvHaltFields = (h) => ({ gate: "wrong_version_gate", wrong_version_step: h.step, wrong_version_detail: h.detail,
  ...(h.detail && h.detail.relay_failure === true ? { wrong_version_relay_failure: true } : {}), ...(h.sweep_handback ? { wrong_version_sweep_handback: h.sweep_handback } : {}) });
// /build-feature epics only (unused in build-ticket.js): tickets driven inside a chunk of more than one
// (TQ-500g-1-vi M-2), and the statuses that count as a halt in the epic loop.
const wvParallelTickets = new Set();
const HALT_STATUSES = ["failed", "blocked", "halt", "error", "undetermined"];
// TQ-500g-3-vi (/build-feature epics only; uses its repoFactsCall): what a halted ticket left in the shared worktree.
// {stop}: staged or unreadable leftovers stop the run (BO-100e-4). Otherwise {files, testBlock}: the leftover set,
// and the edits to EXISTING tests no sweep list names -- they would stop every later ticket's sweep check, which
// reads the whole tree (null when there are none; {unreadable: true} when that cannot be told).
async function wvReadLeftovers(worktreePath, batchNumber) {
  const dirty = worktreePath ? await repoFactsCall(`python ${WV_OUT}/scripts/worktree_repo_facts.py dirty "${worktreePath}"`, "worktree-dirty") : null;
  if (!dirty || dirty.readable !== true || !["staged", "unstaged", "untracked"].every((k) => Array.isArray(dirty[k]))) {
    return { stop: { note: ` Stopped: the worktree state could not be read after batch ${batchNumber}, so leftover changes cannot be ruled out.`, fields: { dirty_state_unreadable: true } } };
  }
  if (dirty.staged.length > 0) return { stop: { note: ` Stopped: batch ${batchNumber} left staged changes the next commit would sweep in: ${dirty.staged.join(", ")}.`, fields: { staged_leftovers: dirty.staged } } };
  const files = new Set([...dirty.unstaged, ...dirty.untracked]);
  return { files, testBlock: dirty.unstaged.length === 0 ? null : await wvUnlisted() }; // only a MODIFIED test can be unlisted
}
// The unlisted-edits answer alone (no dirty read): also asked between the serial chunks of one batch.
async function wvUnlisted() {
  const ans = wvBad().length ? null : await wvStep(`${WV}-wv-leftovers`, wvPy("consumer_sweep", `unlisted --test-root "${wvRoot()}" --base-ref HEAD`), "leftovers");
  if (!ans || ans.readable !== true || !Array.isArray(ans.files) || !Array.isArray(ans.unlisted)) return { files: [], unlisted: [], unreadable: true, detail: ans };
  return ans.files.length > 0 ? { files: ans.files, unlisted: ans.unlisted, unreadable: false } : null;
}
