// SINGLE SOURCE of the workflow runtime's pause-record machinery (ACD-1300e-3, ADR-024, ADR-070).
// scripts/build_shared_blocks.py copies this text between the PAUSE-STORE marker lines of each
// consuming workflow at build time (E2 bodies have no require, ADR-030). Never edit a copy in a workflow.
//
// The block sits AFTER the WORKSPACE-ANSWER block: it uses that block's shellStepDispatch, shellStepReply,
// workspaceQuote, workspaceParseJson, workspaceIsObject, parseStepJson and SHELL_RUNNER_AGENT. It also uses
// the consuming workflow's own `authoringWorktreePath`, `args`, `request`, `log` and resolveGateInner()
// (the answer-applying half of the gate resolver stays in the workflow), all read at call time.
//
// DECISION HISTORY
//   - ACD-1300e-3: every pause-record step is ONE plain command to the one fixed executor, its result read from the
//     relayed reply's stdout only; a reply that is not a result is classified, never guessed at.
//   - ACD-1300e-3-iii: the pause record is carried as one percent-encoded argument and keeps the request text.
//   - ACD-1300e-3-iv: a failed pause states what the write returned next to what the read-back found.
//   - ACD-1300e-3-vi: a pause record left uncleared after its answer was applied is stated in the run's terminal result.
//   - ACD-1300e-3-ii: a run id that cannot be made inert is never sent; the step stops with a named error. Each failed step logs a WARNING line.
//   - ACD-1300e-3-iii: the persist read-back must carry every field the run sent (extra fields tolerated), not merely exist.
//   - ACD-1300e-3-v: a failed look-up reports what each attempt returned, an unreadable reply quoted as received.
//   - ACD-1300e-3-vi: the not-cleared statement is applied once, to the workflow's final result; a confirmed later pause withdraws it.
//   - ACD-2100a-4: the store is the workspace's own.
//   - ACD-2100c-3-i / ACD-2100c-3-iv: peekPausedGateId fails closed; the run's route is persisted in every pause context.
//   - Moved here verbatim from plan-feature.js to bring that template within the file-size ratchet; names and signatures unchanged.

// ACD-1300e-3: every pause-record step is ONE plain command (absolute, double-quoted paths from the accepted workspace; no
// cd, chaining, substitution or inline variable) sent to the one fixed executor (shell-runner via shellStepDispatch), and
// its result is read from the relayed reply's stdout only. A reply that is not a result is classified, never guessed at.
const PAUSE_DECLINE_PROSE = /did not run|do not run|declin|refus|role is (?:limited|only)|not one of (?:the|my)|outside (?:of )?(?:my|its|the)|can(?:'|no)t (?:help|run|do)|unable to|not (?:able|permitted) to/i;

const PAUSE_UNREADABLE_PEEK = "The saved pause record could not be read, so your answer was not applied and nothing was re-authored. Re-send the same answer to retry.";

/** The maker workspace path the pause store lives under (forward slashes, no trailing slash), or null before it is known. */
function pauseWorkspace() {
  return (typeof authoringWorktreePath === "string" && authoringWorktreePath) ? authoringWorktreePath.replace(/[\\]/g, "/").replace(/\/+$/, "") : null;
}

/** A run id as one inert command word; a value that cannot be made inert throws a named error and is never sent (ACD-1300e-3-ii). */
function pauseArg(value) {
  const text = String(value);
  if (!/^[A-Za-z0-9._-]+$/.test(text)) { throw new Error("run id " + JSON.stringify(text) + " cannot be made inert (only letters, digits, . _ - are allowed), so it was not sent in any command"); }
  return text;
}

/** Percent-encode text so it holds only letters, digits, - _ . and % (encodeURIComponent plus ! ' ( ) * ~). */
function pauseEncode(text) {
  return encodeURIComponent(text).replace(/[!'()*~]/g, (ch) => "%" + ch.charCodeAt(0).toString(16).toUpperCase());
}

/** The one pause_store.py command line for a workspace (ACD-2100a-4: the store is the workspace's own). */
function pauseStoreCommand(workspace, subcommandArgs) {
  return "python \"" + workspace + "/.leafcutter/scripts/pause_store.py\" --store-dir \"" + workspace + "/.leafcutter/paused_runs\" " + subcommandArgs;
}

/**
 * Send ONE pause-store command to shell-runner and classify the reply.
 * @returns {Promise<object>} {ran:true, exit_status, stdout, stderr, json} when the reply is a result;
 *   otherwise {ran:false, kind:"declined"|"none"|"unreadable", step, agent, reason, received}.
 */
async function pauseStoreStep(label, subcommand, runId, gateId, extraArgs) {
  const step = label.replace(/-retry-\d+$/, "");
  const failure = (kind, reason, raw, agent) => {
    const out = { ran: false, kind: kind, step: step, agent: agent || SHELL_RUNNER_AGENT, reason: reason, received: workspaceQuote(raw) };
    log("[plan-feature][WARNING] pause-store step " + step + " for run '" + runId + "' at gate '" + (gateId || "(none at this step)") + "' gave no result: " + kind + (kind === "declined" ? " by " + out.agent : "") + (reason ? " (" + workspaceQuote(reason) + ")" : ""));
    return out;
  };
  let subcommandArgs;
  try { subcommandArgs = subcommand + " --run-id " + pauseArg(runId) + (extraArgs || ""); }
  catch (err) { return failure("invalid", err.message, undefined); }
  const workspace = pauseWorkspace();
  if (!workspace) { return failure("none", "no workspace path is known", undefined); }
  let raw;
  try { raw = await shellStepDispatch(pauseStoreCommand(workspace, subcommandArgs), label, "Pause store"); }
  catch (err) { return failure("none", "no reply was received (" + (err && err.message ? err.message : String(err)) + ")", undefined); }
  const reply = shellStepReply(raw, label);
  if (reply.ok) { return { ran: true, exit_status: reply.exit_status, stdout: reply.stdout, stderr: reply.stderr, json: parseStepJson(reply.stdout) }; }
  const value = workspaceParseJson(raw);
  const asObject = workspaceIsObject(value) ? value : null;
  const kind = (reply.kind === "unreadable" && typeof value === "string" && PAUSE_DECLINE_PROSE.test(value)) ? "declined" : reply.kind;
  const reason = asObject ? (asObject.declined === true ? String(asObject.reason || "(no reason given)") : "") : (typeof value === "string" ? value : "");
  return failure(kind, reason, raw, asObject && typeof asObject.agent === "string" && asObject.agent);
}

/**
 * The terminal message for a look-up that never returned a readable record. A declined step is told apart from an
 * unreadable reply, an unreadable reply is quoted as received (2 KB), and when the attempts returned different kinds
 * of reply every attempt is reported (ACD-1300e-3-v).
 */
function pauseLookupMessage(failure, unreadableText) {
  const pauseAttemptText = (attempt) => { // what one failed attempt returned: a decline, an unsendable run id, or a reply quoted as received
    if (attempt.kind === "declined") { return "step " + attempt.step + " was declined by " + attempt.agent + ", which stated: " + workspaceQuote(attempt.reason); }
    if (attempt.kind === "invalid") { return "step " + attempt.step + " was not sent: " + attempt.reason; }
    return "step " + attempt.step + " got a reply that could not be read as a result. Received: " + attempt.received;
  };
  const attempts = failure.attempts || [failure];
  const mixed = attempts.some((attempt) => attempt.kind !== failure.kind);
  const head = failure.kind === "declined"
    ? "Step " + failure.step + " was declined by " + failure.agent + ", which stated: " + workspaceQuote(failure.reason) +
      "\nThe saved pause record was not examined; it is still on disk. Your answer was not applied, nothing was re-authored and nothing was recorded. " +
      "The resume can be started again with the same answer."
    : unreadableText;
  const detail = mixed ? attempts.map((attempt, i) => "\nAttempt " + (i + 1) + ": " + pauseAttemptText(attempt)).join("") : (failure.kind === "declined" ? "" : "\nLast reply: " + pauseAttemptText(failure));
  return head + detail;
}

/**
 * The ONE pause-store read (peek, resume read, persist-verify, clear-verify, leftover scan): `pause_store.py read` as
 * one plain command, retried up to 3 attempts (DISTINCT label per retry so a harness-cached bad reply is never
 * replayed). A reply counts only if its stdout parses to an object whose `exists` is a boolean; a declined step, prose
 * or a dropped brace is a failure, never "absent". Callers apply an answer only when the result has exists===true and
 * stale!==true.
 *
 * @param {string} runId - Run identifier.
 * @param {string} baseLabel - Label for attempt 1 ("<baseLabel>-retry-N" after).
 * @param {string} [gateId] - The gate the look-up is for, named in the WARNING line when it fails.
 * @returns {Promise<object>} Parsed {exists, stale, record}, or {lookupFailed:true, kind, step, agent, reason, received, attempts}
 *   (attempts holds what every attempt returned).
 */
async function readPauseRecordWithRetry(runId, baseLabel, gateId) {
  const attempts = [];
  for (let n = 0; n < 3; n++) {
    const step = await pauseStoreStep(n === 0 ? baseLabel : baseLabel + "-retry-" + n, "read", runId, gateId);
    if (step.ran && step.json && typeof step.json.exists === "boolean") { return step.json; }
    attempts.push(step.ran ? { ran: false, kind: "unreadable", step: baseLabel, agent: SHELL_RUNNER_AGENT, reason: "", received: workspaceQuote(step.stdout) } : step);
    if (step.kind === "invalid") { break; } // an unsendable run id is the same on every attempt
  }
  const last = attempts[attempts.length - 1];
  log("[plan-feature][WARNING] look-up " + baseLabel + " for run '" + runId + "' at gate '" + (gateId || "(none at this step)") + "' failed after " + attempts.length + " attempt(s); last kind " + last.kind + ", agent " + last.agent);
  return Object.assign({ lookupFailed: true }, last, { attempts: attempts });
}

/**
 * Peek the durable pause record for a run WITHOUT applying or clearing
 * anything (read-only). ACD-2100c-3-i: the pipeline loop's per-step
 * authoring-dispatch decision must know which gate the run is ACTUALLY
 * paused at BEFORE it decides whether to skip re-authoring — the
 * Implementation Notes require "the subject binding must be checked before
 * any part of the answer is acted on." A naive comparison of a supplied
 * resume_answer's own gate_id against the current step's gate is not that
 * check: it only ever asks "does the answer claim to be for this step?",
 * which an answer naming a DIFFERENT decision point always answers "no" —
 * even when this step is genuinely the one being waited on — so the
 * mismatch never suppresses the authoring dispatch that precedes
 * resolveGate()'s own (later, correct) detection of the same mismatch.
 *
 * FAIL CLOSED toward "not paused here": any absent or stale record resolves
 * to null; an UNREADABLE record (after the shared bounded retries) resolves to
 * { status: "pause_record_unreadable", run_id, message } for the caller to return. A false affirmative here would wrongly suppress
 * a genuinely fresh step's authoring dispatch — the ACD-2100c-3 H-1
 * regression (a later, uncommitted step in the SAME resumed invocation
 * must still be authored normally) that this must not reintroduce.
 *
 * @param {string} runId - Current run identifier.
 * @returns {Promise<string|null>} The gate_id the run is genuinely paused
 *   at right now, or null when there is nothing (valid) to resume.
 */
async function peekPausedGateId(runId) {
  const _peekParsed = await readPauseRecordWithRetry(runId, "peek-pause-record");
  // Unreadable (or declined) is NOT "not paused here": surface a terminal status so the caller
  // does not re-dispatch the author over approved drafts.
  if (_peekParsed.lookupFailed) {
    return { status: "pause_record_unreadable", run_id: runId, message: pauseLookupMessage(_peekParsed, PAUSE_UNREADABLE_PEEK) };
  }
  if (_peekParsed.exists !== true || _peekParsed.stale === true) { return null; }
  const _peekedRecord = _peekParsed.record;
  return (_peekedRecord && typeof _peekedRecord.gate_id === "string") ? _peekedRecord.gate_id : null;
}

// ACD-1300e-3-vi: a pause record that was not cleared after its answer was applied is stated in the run's terminal result.
const _pauseClearNotes = [];
function noteClear(result) {
  if (_pauseClearNotes.length === 0 || !result || typeof result !== "object") { return result; }
  const note = _pauseClearNotes.join("\n");
  return Object.assign({}, result, { pause_record_note: note }, typeof result.message === "string" ? { message: result.message + "\n" + note } : {});
}

/** The statement for a clearing step that did not remove the record (declined, failed, or its read-back still found it). */
function pauseClearNote(gateId, runId, clear, verify) {
  let what;
  if (!clear.ran) { what = clear.kind === "declined" ? "step " + clear.step + " was declined by " + clear.agent + ", which stated: " + workspaceQuote(clear.reason) : "the reply of step " + clear.step + " could not be read as a result. Received: " + clear.received; }
  else if (clear.exit_status !== 0 || !clear.json || clear.json.ok !== true) { what = "step clear-pause-record failed (exit status " + clear.exit_status + "). Error output: " + workspaceQuote(clear.stderr) + " Output: " + workspaceQuote(clear.stdout); }
  else { what = "the read-back (clear-pause-record-verify) " + (verify && verify.lookupFailed ? "could not confirm that no record remains." : "still found the record."); }
  return "The pause record for run '" + runId + "' was not cleared: " + what + "\nThe record is still at " + (pauseWorkspace() || "(workspace)") + "/.leafcutter/paused_runs/" + runId + ".json. " +
    "It still names gate '" + gateId + "', which the run has already passed; it can be deleted once nothing is waiting on run '" + runId + "'.";
}

/** Resume-aware gate resolver. The not-cleared statement is applied once, to the workflow's final result (noteClear), not here. */
async function resolveGate(gateId, liveGateFn, args, context, descriptor, runId) {
  return resolveGateInner(gateId, liveGateFn, args, context, descriptor, runId);
}

/** The pause_persist_failed report: what the write said, quoted (2 KB), next to what the read-back found. */
function pausePersistFailureMessage(gateId, runId, write, readBack, mismatch) {
  let writePart;
  if (write.ran && write.exit_status === 0) { writePart = "The write reported success (exit status 0). Its output: " + workspaceQuote(write.stdout); }
  else if (write.ran) { writePart = "The store write failed (exit status " + write.exit_status + "). Error output: " + workspaceQuote(write.stderr) + "\nOutput: " + workspaceQuote(write.stdout); }
  else if (write.kind === "invalid") { writePart = "The write was not sent: " + write.reason; }
  else if (write.kind === "declined") { writePart = "The write step (" + write.step + ") was declined by " + write.agent + ", which stated: " + workspaceQuote(write.reason) + "\nThe write was not run."; }
  else { writePart = "The write's reply could not be read as a result. Received: " + write.received; }
  let readPart = readBack.lookupFailed ? "Read-back: its reply could not be read, so no read-back result is stated." : "Read-back: no record was found for run '" + runId + "'.";
  if (readBack.kind === "invalid") { readPart = "Read-back: not sent, for the same reason."; }
  else if (readBack.exists === true) { readPart = "Read-back: a record was found for run '" + runId + "', but it is not the record that was sent (it differs at " + mismatch + "; it names gate '" + ((readBack.record && readBack.record.gate_id) || "(none)") + "')."; }
  return "Gate '" + gateId + "' needed a human answer, but the pause for run '" + runId + "' could not be confirmed.\n" + writePart + "\n" + readPart + "\n" +
    "The drafted criteria are on disk, not committed and unchanged. Run '" + runId + "' cannot be resumed until a pause is recorded.\n" +
    "Work already committed by earlier stages is safe on the authoring branch. Re-run /plan-feature interactively, or drive the remaining authoring agents directly.";
}

/**
 * Pause the workflow at an interactive gate and persist the pending-question
 * record (ADR-024 pause-resume mechanism).
 *
 * Dispatches a "pause-persist" agent call carrying the question shape and
 * context snapshot, then returns { status: "paused_awaiting_input" } so the
 * caller can `return` it immediately, exiting the workflow without losing
 * committed stages.
 *
 * Called by resolveGate() on the headless path. Direct callers should use
 * resolveGate() instead, which checks args.resume_answer first (ADR-024 Rule 4).
 *
 * @param {string} gateId        - Gate label (e.g. "final-gate", "covered-route-gate").
 * @param {string} runId         - Current run identifier.
 * @param {object} ctxSnapshot   - Workflow context snapshot at pause time.
 * @param {object} [descriptor]  - Gate question descriptor: { type, options, prompt }.
 * @returns {Promise<{status: "paused_awaiting_input", run_id: string, gate_id: string}>}
 */
let _runRouteCtx = null; // ACD-2100c-3-iv: the run's effective route, persisted in every pause context
async function pauseAtGate(gateId, runId, ctxSnapshot, descriptor) {
  const questionType = (descriptor && descriptor.type) || "single_choice";
  const questionOptions = (descriptor && Array.isArray(descriptor.options))
    ? descriptor.options : ["approve", "edit", "cancel", "defer"];
  const questionPrompt = (descriptor && descriptor.prompt) ||
    ("Interactive gate '" + gateId + "' requires a human decision. Options: " +
      questionOptions.join(", ") + ".");
  const question = {
    type: questionType,
    gate_id: gateId,
    options: questionOptions,
    prompt: questionPrompt,
  };
  const context = { ...(ctxSnapshot || { gate_id: gateId }), request: (typeof args.userInput === "string" ? args.userInput : request), ...((typeof _runRouteCtx !== "undefined" && _runRouteCtx) || {}) }; // ACD-1300e-3-iii: the record keeps the request text so a resume shows it unchanged
  const rec = {
    run_id: runId, gate_id: gateId,
    question: question, context: context,
    status: "paused_awaiting_input",
  };
  // ACD-1300e-3: ONE plain command to shell-runner, the record carried as one percent-encoded argument (ACD-1300e-3-iii);
  // the write's reply is kept so a failed pause can say what the write returned (ACD-1300e-3-iv).
  let _encoded;
  try { _encoded = pauseEncode(JSON.stringify(rec)); } // a lone surrogate in the record text makes encodeURIComponent throw URIError
  catch (err) { return { status: "pause_persist_failed", run_id: runId, gate_id: gateId, message: "Gate '" + gateId + "' needed a human answer, but the pause record for run '" + runId + "' could not be encoded for writing (encoding failure: " + (err && err.message ? err.message : String(err)) + "). Nothing was written; the drafted criteria are on disk, not committed and unchanged. Run '" + runId + "' cannot be resumed until a pause is recorded." }; }
  const _write = await pauseStoreStep("pause-persist", "write", runId, gateId, " --record-encoded " + _encoded);
  // Why verifying the persist: docs/reference/plan-feature-workflow-rationale-helpers.md
  const _verified = await readPauseRecordWithRetry(runId, "pause-persist-verify", gateId);
  const pauseRecordDiff = (got, sent, path) => { // the path of the first field of `sent` that `got` lacks or holds with another value (extra fields in `got` are tolerated), or null
    if (sent === null || typeof sent !== "object") { return got === sent ? null : path; }
    if (got === null || typeof got !== "object" || Array.isArray(got) !== Array.isArray(sent) || (Array.isArray(sent) && got.length !== sent.length)) { return path; }
    for (const key of Object.keys(sent)) {
      const diff = pauseRecordDiff(got[key], sent[key], path + "." + key);
      if (diff !== null) { return diff; }
    }
    return null;
  };
  // ACD-1300e-3-iii: the record read back must carry every field the run sent, with the same value (extra fields are tolerated).
  // An idempotent write kept the record already stored for this run and gate (pause_store.py never rewrites it), e.g. when a
  // resume whose answer named another decision pauses again with a question worded from less context; that record is
  // the pause, so only its identity (run, gate, status) is checked against what was sent.
  const _kept = _write.ran && _write.json && _write.json.idempotent === true;
  const _sent = _kept ? { run_id: rec.run_id, gate_id: rec.gate_id, status: rec.status } : JSON.parse(JSON.stringify(rec));
  const _mismatch = _verified.exists === true ? pauseRecordDiff(_verified.record, _sent, "record") : "record";
  if (_mismatch !== null) {
    // Fail loudly rather than advertising a resumable pause that does not exist.
    log("[plan-feature][WARNING] pause for run '" + runId + "' at gate '" + gateId + "' not confirmed; write classification: " + (_write.ran ? "result, exit status " + _write.exit_status : _write.kind));
    return { status: "pause_persist_failed", run_id: runId, gate_id: gateId, message: pausePersistFailureMessage(gateId, runId, _write, _verified, _mismatch) };
  }
  _pauseClearNotes.length = 0; // ACD-1300e-3-vi: the record now names the gate the run waits on, so a not-cleared statement no longer holds
  // The payload carries the question (ACD-2100c-1); its rationale pointer is kept in plan-feature.js beside the PAUSE-STORE markers.
  return { status: "paused_awaiting_input", run_id: runId, gate_id: gateId, question: question };
}
