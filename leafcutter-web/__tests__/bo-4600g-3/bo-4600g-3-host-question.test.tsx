/**
 * BO-4600g-3 / BO-4600f-4 - the text of an item addressed to the agent session
 * (its task) is never shown as a question, on the list or on the run page.
 *
 * covers: BO-4600g-3, BO-4600f-4
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import type { StubInstall } from "../helpers/stub-run-command";
import { rowOf } from "../bo-4600a-1/run-screen";
import { endInstall, newInstall, openRun, openRunScreen, pageText, textOf, type Json } from "./support";

vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ headers: () => new Headers(), cookies: () => ({ get: () => undefined }) }));
vi.mock("next/navigation", () => ({
  notFound: vi.fn(),
  redirect: vi.fn(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));

const TASK = "AGENT-TASK Review the change and return findings as JSON";
const ASKED = "Which mock data do you approve?";
const ID = "gr-build-0412";

const item = (addressee: string, text: string) => ({
  interaction_id: `i-${addressee}`,
  addressee,
  text,
  choices: [],
  state_revision: 1,
});
const HOST = item("host", TASK);
const PERSON = item("person", ASKED);

const base = (status: string): Json => ({
  run_id: ID,
  name: "Build: tidy the glossary",
  run_kind: "build",
  status,
  waiting_for: null,
  waiting_on: null,
  started_at: "2026-12-22T10:00:00+00:00",
  last_change_at: "2026-12-22T10:30:00+00:00",
  reason: null,
  markers: [],
  branch: null,
  workspaces: [],
});

/** What the newer run command adds to an entry. */
const NEWER = {
  progress: { done: 5, total: 15, unit: "steps" },
  priority: null,
  priority_status: "none",
  queue_position: 1,
  list_section: "queue",
};

const SHAPES: Array<[string, (status: string) => Json, Json]> = [
  ["current main", base, { steps: [{ node_id: "review", outcome: null }] }],
  [
    "newer",
    (status) => ({
      ...base(status),
      ...NEWER,
      waiting_for: status === "waiting_host" ? "the agent session: Review the change" : null,
    }),
    { steps: [], step_list: [], current_step_id: null },
  ],
];

let stub: StubInstall;
beforeEach(() => {
  stub = newInstall();
});
afterEach(() => endInstall(stub));

describe.each(SHAPES)("BO-4600g-3: who a pending item is for (%s output)", (_shape, entry, extra) => {
  const serve = (status: string, pending: Json[]) => {
    stub.reply(["list"], { stdout: { runs: [entry(status)] } });
    stub.reply(["status", ID], {
      stdout: { ...entry(status), ...extra, pending_interactions: pending, where_to_answer: null },
    });
  };
  const listRow = async () => textOf(rowOf((await openRunScreen()).container, ID));
  const runPage = async () => {
    await openRun(ID);
    return pageText();
  };
  const openQuestion = () => screen.queryByRole("region", { name: /^open question$/i });

  it.each(["waiting_host", "waiting_human", "running"])(
    "test_agent_task_is_never_shown_when_%s",
    async (status) => {
      // covers: BO-4600g-3, BO-4600f-4
      // angle: failure
      serve(status, [HOST]);
      expect(await listRow()).not.toContain("AGENT-TASK");
      const page = await runPage();
      expect(page, "control: the run page is there").toContain("tidy the glossary");
      expect(page).not.toContain("AGENT-TASK");
      expect(openQuestion()).toBeNull();
    },
  );

  it("test_waiting_person_sees_their_item_behind_an_agent_item", async () => {
    // covers: BO-4600g-3, BO-4600f-4
    // angle: criterion
    serve("waiting_human", [HOST, PERSON]);
    const row = await listRow();
    const page = await runPage();
    expect(openQuestion()).not.toBeNull();
    expect(textOf(openQuestion()!)).toContain(ASKED);
    expect(page).not.toContain("AGENT-TASK");
    expect(row).toContain(ASKED);
    expect(row).not.toContain("AGENT-TASK");
  });

  it.each(["waiting_host", "running"])("test_no_question_while_the_run_is_%s", async (status) => {
    // covers: BO-4600g-3, BO-4600f-4
    // angle: boundary
    serve(status, [PERSON]);
    expect(await listRow()).not.toContain(ASKED);
    expect(await runPage()).not.toContain(ASKED);
    expect(openQuestion()).toBeNull();
  });
});
