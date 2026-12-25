/**
 * Runs of the project, read live from the run command (BO-4600a-1).
 *
 * Nothing is cached, sorted or re-labelled: states, times, waiting lines and
 * reasons are passed on as the command gives them. Extra fields are ignored and
 * a missing field becomes `null`, never an error.
 */
import "server-only";
import { TIMEOUT_MS, isSafeRunId, runCommand } from "@/lib/run-control/run-command";

export interface RunWaiting {
  /** Whom and what, in the command's own words (decision runs). */
  line: string | null;
  /** The step a planning or build run stands at. */
  step: string | null;
  partyText: string | null;
  workText: string | null;
  question: string | null;
  /** Set when what a waiting run waits for could not be read. */
  problem: string | null;
}

export interface Run {
  /** Empty only for a list entry that carries no id. */
  runId: string;
  /** False when the id is not safe to put in a link or on a command line. */
  linkable: boolean;
  unreadable: boolean;
  name: string | null;
  runKind: string | null;
  route: string | null;
  status: string | null;
  startedAt: string | null;
  lastChangeAt: string | null;
  reason: string | null;
  waiting: RunWaiting | null;
}

export type RunList = { ok: true; runs: Run[] } | { ok: false; cause: string };

const STATUS_CALLS_AT_ONCE = 4;

type Fields = Record<string, unknown>;

const isObject = (v: unknown): v is Fields => v !== null && typeof v === "object" && !Array.isArray(v);
const str = (v: unknown): string | null => (typeof v === "string" && v !== "" ? v : null);
const reasonText = (v: unknown): string | null => str(v) ?? (isObject(v) ? str(v.text) : null);
const isWaiting = (status: string | null) => status === "waiting_human" || status === "waiting_host";
const isUnreadable = (f: Fields) => Array.isArray(f.markers) && f.markers.includes("unreadable");

const NOT_WAITING: RunWaiting = {
  line: null,
  step: null,
  partyText: null,
  workText: null,
  question: null,
  problem: null,
};

/** What the list entry itself says about waiting; null when it says nothing. */
function waitingFromEntry(entry: Fields): RunWaiting | null {
  const on = isObject(entry.waiting_on) ? entry.waiting_on : {};
  const waiting: RunWaiting = {
    ...NOT_WAITING,
    line: str(entry.waiting_for),
    partyText: str(on.party_text),
    workText: str(on.work_text),
    question: str(on.question_line),
  };
  return waiting.line || waiting.partyText ? waiting : null;
}

function toRun(entry: unknown): Run {
  const fields = isObject(entry) ? entry : {};
  const runId = str(fields.run_id) ?? "";
  const unreadable = isUnreadable(fields) || runId === "";
  const status = str(fields.status);
  return {
    runId,
    linkable: isSafeRunId(runId),
    unreadable,
    name: str(fields.name),
    runKind: str(fields.run_kind),
    route: str(fields.route),
    status,
    startedAt: str(fields.started_at),
    lastChangeAt: str(fields.last_change_at),
    reason: runId === "" ? "The run list gave an entry without a run id." : reasonText(fields.reason),
    waiting: !unreadable && isWaiting(status) ? waitingFromEntry(fields) : null,
  };
}

const unknownWaiting = (problem: string): RunWaiting => ({ ...NOT_WAITING, problem });

function waitingFromAnswer(answer: Fields): RunWaiting {
  const pending = Array.isArray(answer.pending_interactions)
    ? answer.pending_interactions.find(isObject)
    : undefined;
  const waiting: RunWaiting = {
    ...NOT_WAITING,
    step: str(answer.waiting_step),
    partyText: str(pending?.party_text),
    workText: str(pending?.work_text),
    question: str(pending?.question),
  };
  return waiting.step || waiting.partyText || waiting.question
    ? waiting
    : unknownWaiting(reasonText(answer.reason) ?? "Its status names no step, party or question.");
}

/** Planning and build runs keep their waiting step and question in their status. */
async function waitingFromStatus(runId: string, deadline: number): Promise<RunWaiting> {
  const answer = await runCommand(["status", runId], deadline);
  if (!answer.ok) return unknownWaiting(answer.cause);
  const { data } = answer;
  const otherRun = data.run_id !== runId;
  if (otherRun || isUnreadable(data)) {
    const fallback = otherRun ? "The status answer is for another run." : "Its status cannot be read.";
    return unknownWaiting(reasonText(data.reason) ?? fallback);
  }
  return waitingFromAnswer(data);
}

async function addWaiting(runs: Run[]): Promise<void> {
  const silent = runs.filter((r) => !r.unreadable && isWaiting(r.status) && !r.waiting);
  for (const run of silent.filter((r) => !r.linkable)) {
    run.waiting = unknownWaiting("Its id has characters that are not passed to the run command.");
  }
  const open = silent.filter((r) => r.linkable);
  // One wait for the whole page: waits per call would add up.
  const deadline = Date.now() + TIMEOUT_MS;
  const next = async (): Promise<void> => {
    for (let run = open.shift(); run; run = open.shift()) {
      run.waiting = await waitingFromStatus(run.runId, deadline);
    }
  };
  await Promise.all(Array.from({ length: STATUS_CALLS_AT_ONCE }, next));
}

export async function getRuns(): Promise<RunList> {
  const answer = await runCommand(["list"]);
  if (!answer.ok) return answer;
  if (!Array.isArray(answer.data.runs)) {
    return { ok: false, cause: 'The run command\'s answer has no "runs" list.' };
  }
  const runs = answer.data.runs.map(toRun);
  await addWaiting(runs);
  return { ok: true, runs };
}

// ---- one run (BO-4600g-3) --------------------------------------------------

export interface RunStep {
  id: string | null;
  label: string;
  actorKind: string | null;
  status: string | null;
  current: boolean;
}

export interface RunWorkspace {
  kind: string | null;
  branch: string | null;
  path: string | null;
  state: string | null;
  stateReason: string | null;
}

export interface StatusChange {
  by: string | null;
  channel: string | null;
  at: string | null;
  why: string | null;
}

export interface HistoryEntry {
  at: string | null;
  text: string;
}

export interface RunDetail extends Run {
  decision: boolean;
  /** Null when the status gives no usable step list. */
  steps: RunStep[] | null;
  /** Null when the recorded entries are missing or cannot be read. */
  history: HistoryEntry[] | null;
  /** `undefined` when the status does not say; null when unusable; `[]` when the run uses none. */
  workspaces: RunWorkspace[] | null | undefined;
  /** `undefined` when the status does not say; null when it is unknown. */
  lastChange: StatusChange | null | undefined;
  /** The text of the question the run waits on, with its line breaks. */
  openQuestion: string | null;
  /** True when a decision run waits for a person but its status gives no question. */
  questionMissing: boolean;
  /** Places to answer and the like, only as the status names them. */
  answerNotes: string[];
}

export type RunLookup =
  | { state: "found"; run: RunDetail }
  | { state: "not-found" }
  | { state: "list-unavailable"; cause: string }
  | { state: "run-unavailable"; cause: string };

/** All entries or nothing: a part of a list must not pass as the whole. */
function allOf<T>(value: unknown, read: (entry: Fields) => T | null): T[] | null {
  if (!Array.isArray(value)) return null;
  const out: T[] = [];
  for (const entry of value) {
    const item = isObject(entry) ? read(entry) : null;
    if (item === null) return null;
    out.push(item);
  }
  return out;
}

function toStatusChange(value: unknown): StatusChange | null | undefined {
  if (value === undefined) return undefined;
  if (!isObject(value)) return null;
  return { by: str(value.by), channel: str(value.channel), at: str(value.at), why: str(value.why) };
}

function toWorkspaces(value: unknown): RunWorkspace[] | null | undefined {
  if (value === undefined) return undefined;
  return allOf<RunWorkspace>(value, (w) => ({
    kind: str(w.kind),
    branch: str(w.branch),
    path: str(w.path),
    state: str(w.state),
    stateReason: str(w.state_reason),
  }));
}

function answerNotes(value: unknown): string[] {
  if (!isObject(value)) return [];
  const field = (key: string, name: string) => {
    const part = value[key];
    return isObject(part) ? str(part[name]) : null;
  };
  return [field("terminal", "command"), field("atlas", "how_to_open"), field("reason", "text")].filter(
    (note): note is string => note !== null,
  );
}

function toDetail(answer: Fields): RunDetail {
  const run = toRun(answer);
  const decision = run.runKind === "decision";
  const currentId = str(answer.current_step_id);
  const steps = allOf<RunStep>(answer.steps, (s) => {
    const id = str(s.id);
    const label = str(s.label) ?? id;
    if (!label) return null;
    return { id, label, actorKind: str(s.actor_kind), status: str(s.status), current: !!id && id === currentId };
  });
  const history = allOf<HistoryEntry>(answer.history, (e) => {
    const text = str(e.text);
    return text ? { at: str(e.at), text } : null;
  });
  const pending = Array.isArray(answer.pending_interactions)
    ? answer.pending_interactions.find(isObject)
    : undefined;
  const openQuestion = pending && pending.party !== "agent_session" ? str(pending.question) : null;
  return {
    ...run,
    waiting: isWaiting(run.status) ? (waitingFromEntry(answer) ?? waitingFromAnswer(answer)) : null,
    decision,
    steps: !decision && steps?.length ? steps : null,
    history: history?.length ? history : null,
    workspaces: toWorkspaces(answer.workspaces),
    lastChange: toStatusChange(answer.last_status_change),
    openQuestion,
    questionMissing: decision && run.status === "waiting_human" && !openQuestion,
    answerNotes: answerNotes(answer.where_to_answer),
  };
}

/**
 * One run by id. The status answer is enough when it can be used; otherwise the
 * run list decides, so "not found" is only said after the list was really read.
 * The caller checks the id with `isSafeRunId` first.
 */
export async function getRun(runId: string): Promise<RunLookup> {
  const status = await runCommand(["status", runId]);
  if (status.ok && status.data.run_id === runId && !isUnreadable(status.data)) {
    return { state: "found", run: toDetail(status.data) };
  }
  const list = await runCommand(["list"]);
  if (!list.ok) return { state: "list-unavailable", cause: list.cause };
  if (!Array.isArray(list.data.runs)) {
    return { state: "list-unavailable", cause: 'The run command\'s answer has no "runs" list.' };
  }
  const entry = list.data.runs.map(toRun).find((r) => r.runId === runId);
  if (!entry) return { state: "not-found" };
  const cause =
    (entry.unreadable ? entry.reason : null) ??
    (status.ok ? "The run command's status answer for this run cannot be read." : status.cause);
  return { state: "run-unavailable", cause };
}
