"""
MODULE: _workflow_engine_agent_mock_js
GOAL: Hold the JS source of the recording agent() mock used by the E2 workflow-engine harness.
BUSINESS CONTEXT: Split out of _workflow_engine_harness.py so that file stays within its size ratchet (ACD-1300e-3).
ARCHITECTURE: A single raw JS string, spliced verbatim into _MOCK_GLOBAL_JS_SNIPPETS["agent"] by the harness.
"""

AGENT_MOCK_JS = r"""
/**
 * Recording mock for agent(). Accepts both E2-style (prompt, opts) and
 * E1-style ({agentType, input}) signatures so structural tests still pass.
 *
 * Label-aware: when opts.label (or promptOrOpts.label for object-style calls)
 * matches a key in __labelResponses__, that custom object is returned instead
 * of the default stub. This allows tests to control planner/gate outcomes
 * without modifying the workflow script under test.
 */
function __echoSentPauseRecord__(label, reply) {
  // Why: pauseAtGate's persist read-back must see every field the run sent (ACD-1300e-3-iii). A test that scripts
  // `pause-persist-verify` as a bare identity stub (a record with no `status`, or none at all) means "the pause was
  // stored", so the stub is answered with the record the preceding `pause-persist` command carried. A record that
  // has a `status` is a deliberate read-back (stale, altered, short) and is returned untouched.
  try {
    if (typeof label !== 'string' || !/^pause-persist-verify(-retry-\d+)?$/.test(label)) { return reply; }
    if (!reply || typeof reply.stdout !== 'string' || reply.exit_status !== 0) { return reply; }
    var parsed = JSON.parse(reply.stdout);
    if (!parsed || parsed.exists !== true) { return reply; }
    if (parsed.record && typeof parsed.record === 'object' && parsed.record.status !== undefined) { return reply; }
    for (var i = __capturedCalls__.length - 1; i >= 0; i--) {
      var c = __capturedCalls__[i];
      if (c.opts && /^pause-persist(-retry-\d+)?$/.test(String(c.opts.label)) && typeof c.prompt === 'string') {
        var m = /--record-encoded[ =](\S+)/.exec(c.prompt);
        if (!m) { return reply; }
        var sent = JSON.parse(decodeURIComponent(m[1]));
        return Object.assign({}, reply, { stdout: JSON.stringify(Object.assign({}, parsed, { record: sent })) });
      }
    }
  } catch (e) { /* an unparsable stub is left exactly as scripted */ }
  return reply;
}
async function agent(promptOrOpts, opts) {
  // ─── Instruction-less dispatch check (BP-1100f-4) ────────────────────────
  // A dispatch is instruction-less when its first argument is not a non-empty
  // (non-whitespace) string. This check fires unconditionally — before any
  // label_responses lookup — so a return-value stub cannot suppress it.
  var _isInstructionless = (
    typeof promptOrOpts !== 'string' ||
    promptOrOpts.trim() === ''
  );
  if (_isInstructionless) {
    var _step = (
      (opts && opts.label)
        ? String(opts.label)
        : (typeof promptOrOpts === 'object' && promptOrOpts !== null
            ? JSON.stringify(promptOrOpts).slice(0, 80)
            : String(promptOrOpts))
    );
    __contractViolations__.push({
      type: 'instruction_less_dispatch',
      step: _step,
      received_type: typeof promptOrOpts,
      detail: (
        'agent() first argument must be a non-empty instruction string ' +
        '(E2 API contract). An object, null, undefined, empty string, or ' +
        'whitespace-only string carries no instruction. ' +
        'Dispatch: agent(<' + typeof promptOrOpts + '>, ...). ' +
        'To fix: pass a non-empty string as the first argument, e.g. ' +
        'agent("Do the thing", { agentType: "..." }).'
      ),
    });
  }
  // ───────────────────────────────────────────────────────────────────────

  var label =
    (opts && opts.label) ||
    (typeof promptOrOpts === 'object' && promptOrOpts && promptOrOpts.label) ||
    null;

  var response;
  var _unscripted = false;
  if (label !== null && Object.prototype.hasOwnProperty.call(__labelResponses__, label)) {
    response = __labelResponses__[label];
  } else {
    // BO-4300c-3-ii: an unscripted dispatch is NEVER a success. It gets an
    // error-shaped reply naming the label, and the call is flagged so the
    // harness result can list it. Success only comes back for a label a test
    // scripted.
    _unscripted = true;
    response = {
      status: 'error',
      exit_code: 1,
      message: 'harness: unscripted dispatch (no scripted reply for label ' +
        JSON.stringify(label) + ')',
    };
  }

  // ACD-1300e-3-iii: a bare read-back stub (no `status`) for a successful pause echoes the record the run sent.
  if (!_unscripted) { response = __echoSentPauseRecord__(label, response); }

  __capturedCalls__.push({
    prompt: promptOrOpts,
    opts: opts || null,
    reply: response === undefined ? null : response,
    unscripted: _unscripted,
  });
  return response;
}
"""
