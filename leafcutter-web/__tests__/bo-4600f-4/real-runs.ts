/**
 * Run list and status answers for invented runs (covers: BO-4600f-4,
 * BO-4600g-3, BO-4600g-3-ii). Not a test file.
 *
 * fixtures/run-command.json is the output of the run command's own list_runs
 * and run_status (kernel/graphs/run_control.py with run_list/, lane
 * run-name-and-priority) over invented run folders; it is not hand-typed.
 * The one field the producer does not give yet, headline_subgraph
 * (BO-4600f-1-i), is added by the test that needs it.
 */
import fs from "node:fs";
import path from "node:path";
import type { StubInstall } from "../helpers/stub-run-command";
import type { Json } from "../bo-4600g-3/support";

const FIXTURE = path.resolve(__dirname, "fixtures/run-command.json");

export const RESTARTABLE = "pf-20261222-7e20";
export const NOT_RESTARTABLE = "pf-20261221-9c3e";
export const HUB = "human-work-hub-20261222";
export const BUILDING = "pf-tq-700-run-tests-20261221";
export const HOSTED = "gr-build-0412";
export const FINALIZE = "fin-atlas-localhost-bind-20261222";
export const CANCELLED = "pf-20261219-aa10";
export const OLD = "gr-plan-0007";
export const BROKEN = "pf-20261025-x0c9";

/** Neither alphabetical nor by priority or start: only the answer knows it. */
export const UNFINISHED = [HUB, RESTARTABLE, HOSTED, BUILDING, OLD];
export const FINISHED = [NOT_RESTARTABLE, FINALIZE, CANCELLED];
export const DELIVERED = [...UNFINISHED, ...FINISHED, BROKEN];

const read = () => JSON.parse(fs.readFileSync(FIXTURE, "utf8"));

/** A fresh copy of the list entries, in the order above. */
export function entries(): Json[] {
  const listed = read().list.runs as Json[];
  return DELIVERED.map((id) => listed.find((e) => e.run_id === id)!);
}

export const entry = (id: string): Json => entries().find((e) => e.run_id === id)!;

export const status = (id: string): Json => read().status[id];

/** `list` answers these entries; `status <id>` answers as recorded unless overridden. */
export function serveReal(stub: StubInstall, runs: Json[] = entries(), statuses: Record<string, Json> = {}) {
  stub.reply(["list"], { stdout: { runs } });
  const recorded = read().status as Record<string, Json>;
  for (const run of runs) {
    const answer = statuses[run.run_id] ?? recorded[run.run_id];
    if (answer) stub.reply(["status", run.run_id], { stdout: answer });
  }
}
