/**
 * Runs of the project, read live from the run command (BO-4600a-1).
 *
 * Nothing is cached, sorted or re-labelled: states, times, waiting lines and
 * reasons are passed on as the command gives them. Extra fields are ignored and
 * a missing field becomes `null`, never an error.
 */
import "server-only";
import { TIMEOUT_MS, isSafeRunId, runCommand } from "@/lib/run-control/run-command";
import {
  allOf,
  isObject,
  num,
  str,
  toCountLine,
  toFailure,
  toFigure,
  toProgress,
  toSignOff,
  toWorkspaces,
  type Fields,
  type Figure,
  type RunCountLine,
  type RunFailure,
  type RunProgress,
  type RunSignOff,
  type RunWorkspace,
} from "@/lib/runs/fields";

export type { RunCountLine, RunFailure, RunProgress, RunSignOff, RunWorkspace };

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
  progress: Figure<RunProgress>;
  headlineSubgraph: Figure<RunCountLine>;
  branch: string | null;
  priority: string | null;
  /** `set`, `none` or `unknown`; null when the answer does not say. */
  priorityStatus: string | null;
  /** Why the priority is low, unknown or the like, when the answer says. */
  priorityReason: string | null;
  queuePosition: number | null;
  listSection: string | null;
  failure: RunFailure | null;
  failedLeafCount: number | null;
  /** `undefined` when the answer does not say; null when unusable; `[]` when the run uses none. */
  workspaces: RunWorkspace[] | null | undefined;
  /** Set when a person signed the run off by hand; it then waits for nobody. */
  signOff: RunSignOff | null;
}

export type RunList = { ok: true; runs: Run[] } | { ok: false; cause: string };

const STATUS_CALLS_AT_ONCE = 4;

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
  const signOff = toSignOff(fields.signed_off);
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
    waiting: !unreadable && !signOff && isWaiting(status) ? waitingFromEntry(fields) : null,
    progress: toFigure(fields.progress, toProgress),
    headlineSubgraph: toFigure(fields.headline_subgraph, toCountLine),
    branch: str(fields.branch),
    priority: str(fields.priority),
    priorityStatus: str(fields.priority_status),
    priorityReason: reasonText(fields.priority_reason),
    queuePosition: num(fields.queue_position),
    listSection: str(fields.list_section),
    failure: toFailure(fields.failure),
    failedLeafCount: num(fields.failed_leaf_count),
    workspaces: toWorkspaces(fields.workspaces),
    signOff,
  };
}

const unknownWaiting = (problem: string): RunWaiting => ({ ...NOT_WAITING, problem });

/**
 * The pending item to show for a run in this state. Only a run that waits for a
 * person has a question, and only in the item put to that person: the text of an
 * item for the agent session is its task. A decision run gives `question`, a
 * planning or build run gives `text`.
 */
function pendingOf(answer: Fields, status: string | null) {
  const items = Array.isArray(answer.pending_interactions) ? answer.pending_interactions.filter(isObject) : [];
  const asked =
    status === "waiting_human"
      ? items.find((item) => {
          const to = item.party ?? item.addressee;
          return to === "person" || (to === undefined && str(item.question) !== null);
        })
      : undefined;
  return { pending: asked ?? items[0], question: str(asked?.question) ?? str(asked?.text) };
}

function waitingFromAnswer(answer: Fields, status: string | null): RunWaiting {
  const { pending, question } = pendingOf(answer, status);
  const waiting: RunWaiting = {
    ...NOT_WAITING,
    step: str(answer.waiting_step),
    partyText: str(pending?.party_text),
    workText: str(pending?.work_text),
    question,
  };
  return waiting.step || waiting.partyText || waiting.question
    ? waiting
    : unknownWaiting(reasonText(answer.reason) ?? "Its status names no step, party or question.");
}

/** Planning and build runs keep their waiting step and question in their status. */
async function waitingFromStatus(runId: string, listed: string | null, deadline: number): Promise<RunWaiting> {
  const answer = await runCommand(["status", runId], deadline);
  if (!answer.ok) return unknownWaiting(answer.cause);
  const { data } = answer;
  const otherRun = data.run_id !== runId;
  if (otherRun || isUnreadable(data)) {
    const fallback = otherRun ? "The status answer is for another run." : "Its status cannot be read.";
    return unknownWaiting(reasonText(data.reason) ?? fallback);
  }
  return waitingFromAnswer(data, str(data.status) ?? listed);
}

async function addWaiting(runs: Run[]): Promise<void> {
  const silent = runs.filter((r) => !r.unreadable && !r.signOff && isWaiting(r.status) && !r.waiting);
  for (const run of silent.filter((r) => !r.linkable)) {
    run.waiting = unknownWaiting("Its id has characters that are not passed to the run command.");
  }
  const open = silent.filter((r) => r.linkable);
  // One wait for the whole page: waits per call would add up.
  const deadline = Date.now() + TIMEOUT_MS;
  const next = async (): Promise<void> => {
    for (let run = open.shift(); run; run = open.shift()) {
      run.waiting = await waitingFromStatus(run.runId, run.status, deadline);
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

function toStatusChange(value: unknown): StatusChange | null | undefined {
  if (value === undefined) return undefined;
  if (!isObject(value)) return null;
  return { by: str(value.by), channel: str(value.channel), at: str(value.at), why: str(value.why) };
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
  // `step_list` is what a person follows; where it exists, `steps` are raw records.
  const listed = "step_list" in answer ? answer.step_list : answer.steps;
  const steps = allOf<RunStep>(listed, (s) => {
    const id = str(s.id);
    const label = str(s.label) ?? id;
    if (!label) return null;
    return { id, label, actorKind: str(s.actor_kind), status: str(s.status), current: !!id && id === currentId };
  });
  const history = allOf<HistoryEntry>(answer.history, (e) => {
    const text = str(e.text);
    return text ? { at: str(e.at), text } : null;
  });
  const openQuestion = run.signOff ? null : pendingOf(answer, run.status).question;
  return {
    ...run,
    waiting: !run.signOff && isWaiting(run.status) ? (waitingFromEntry(answer) ?? waitingFromAnswer(answer, run.status)) : null,
    decision,
    steps: !decision && steps?.length ? steps : null,
    history: history?.length ? history : null,
    lastChange: toStatusChange(answer.last_status_change),
    openQuestion,
    questionMissing: decision && !run.signOff && run.status === "waiting_human" && !openQuestion,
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
