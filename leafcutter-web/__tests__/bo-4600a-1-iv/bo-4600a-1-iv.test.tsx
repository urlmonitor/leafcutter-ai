/**
 * BO-4600a-1-iv - a decision run on the run screen says what it is about, whom
 * and what it waits for, and shows no step count.
 * covers: BO-4600a-1-iv
 */
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StubInstall } from "../helpers/stub-run-command";
import {
  dropStub,
  expectNoShell,
  hasToken,
  isReadCall,
  renderRunsPage,
  rowOf,
  runLinks,
  statusOf,
  textOf,
  useStub,
  type Spawned,
} from "../bo-4600a-1/run-screen";

const probe = vi.hoisted(() => ({ spawned: [] as Spawned[] }));

vi.mock("server-only", () => ({}));
vi.mock("next/navigation", () => ({
  notFound: vi.fn(),
  redirect: vi.fn(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("node:child_process", async (importOriginal) => {
  const { spyChildProcess } = await import("../bo-4600a-1/run-screen");
  return spyChildProcess(await importOriginal(), probe.spawned);
});

const PERSON = "run-3e91d07a5c2b48f1";
const AGENT = "run-6f20b8d4c91e7a35";
const DONE = "run-bcb0b6ce3bd04c6b";
const FAILED = "run-5cc62ea8ec0d40c4";
const UNNAMED = "run-0a1b2c3d4e5f6a7b";
const QUESTION = "How long should finished runs stay on disk?";
const REASON = "Nothing available could take the request on.";

function entry(run_id: string, name: string, status: string, n: number, extra: Record<string, unknown> = {}) {
  return {
    run_id,
    name,
    run_kind: "decision" as string | null,
    status,
    waiting_for: null as string | null,
    waiting_on: null as Record<string, unknown> | null,
    started_at: `2026-12-0${n}T08:1${n}:00Z`,
    last_change_at: `2026-12-1${n}T17:4${n}:00Z`,
    reason: null as { code: string | null; text: string } | null,
    markers: [] as string[],
    ...extra,
  };
}

const FIVE = [
  entry(PERSON, "How long finished runs are kept", "waiting_human", 1, {
    waiting_for: `the person: ${QUESTION}`,
    waiting_on: {
      party: "person",
      party_text: "the person",
      interaction_id: "question-3e91-1",
      work: null,
      work_text: null,
      question_line: QUESTION,
    },
  }),
  entry(AGENT, "Next steps for the run screen", "waiting_host", 2, {
    waiting_for: "the agent session: ideas",
    waiting_on: {
      party: "agent_session",
      party_text: "the agent session",
      interaction_id: "host-6f20-1",
      work: "idea_generation",
      work_text: "ideas",
      question_line: null,
    },
  }),
  entry(DONE, "Which test runner the kernel uses", "completed", 3),
  entry(FAILED, "A move toward CloneDesk 2", "failed", 4, { reason: { code: "unsupported", text: REASON } }),
  entry(UNNAMED, UNNAMED, "completed", 5),
];
type Entry = ReturnType<typeof entry> & { progress?: null };
const IDS = FIVE.map((e) => e.run_id);

let stub: StubInstall;

function serveDecisions(runs: Entry[]) {
  stub.reply(["list"], { stdout: { runs } });
  for (const e of runs) {
    const pending = e.waiting_on
      ? [
          {
            interaction_id: e.waiting_on.interaction_id,
            party: e.waiting_on.party,
            party_text: e.waiting_on.party_text,
            work: e.waiting_on.work,
            work_text: e.waiting_on.work_text,
            question: e.waiting_on.question_line,
            asked_at: e.last_change_at,
          },
        ]
      : [];
    stub.reply(["status", e.run_id], {
      stdout: statusOf(e as any, {
        steps: null,
        pending_interactions: pending,
        history: [{ at: e.started_at, kind: "started", text: "Started", interaction_id: null, work: null }],
      }),
    });
  }
}

const open = async (runs: Entry[] = FIVE) => {
  serveDecisions(runs);
  return (await renderRunsPage()).container;
};
const rowText = (c: HTMLElement, id: string) => textOf(rowOf(c, id));

/** The one of "Started" / "Last change" that stands closest to a time. */
function labelOf(time: Element, row: Element): string | null {
  for (let el: Element | null = time; el; el = el === row ? null : el.parentElement) {
    const near = [el.getAttribute("aria-label"), el.getAttribute("title"), textOf(el)];
    for (let s = el === row ? null : el.previousSibling; s; s = s.previousSibling) {
      if ((s.textContent ?? "").trim()) {
        near.push(s.textContent);
        break;
      }
    }
    for (const t of near) {
      const started = /started/i.test(t ?? "");
      const changed = /last change/i.test(t ?? "");
      if (started !== changed) return started ? "Started" : "Last change";
    }
  }
  return null;
}

beforeEach(() => {
  probe.spawned.length = 0;
  stub = useStub();
});
afterEach(() => dropStub(stub));

describe("decision runs on the run list screen", () => {
  it("test_decision_rows_show_name_kind_and_both_times_as_listed", async () => {
    // covers: BO-4600a-1-iv
    // angle: criterion
    let container = await open();
    expect(runLinks(container).sort()).toEqual(IDS.map((id) => `/runs/${id}`).sort());
    for (const e of FIVE) {
      const row = rowOf(container, e.run_id);
      const text = textOf(row);
      expect(text).toContain(e.name);
      expect(text).toMatch(/\bdecision\b/i);
      const times = Array.from(row.querySelectorAll("time"));
      expect(times, `${e.run_id} has two <time> elements`).toHaveLength(2);
      const byLabel = Object.fromEntries(times.map((t) => [labelOf(t, row), t.getAttribute("datetime")]));
      expect(byLabel).toEqual({ Started: e.started_at, "Last change": e.last_change_at });
      for (const t of times) {
        expect(textOf(t.parentElement!), "a time zone is visible").toMatch(
          /\b(UTC|GMT|CEST|CET)\b|[+-]\d{2}:\d{2}|\d{2}Z\b/,
        );
      }
    }

    // the kind is read from the entry, never guessed from the run id
    cleanup();
    const control = entry("run-ffff000000000000", "An older record", "completed", 6, { run_kind: null });
    container = await open([...FIVE, control]);
    expect(rowText(container, control.run_id)).toContain("An older record");
    expect(rowText(container, control.run_id)).not.toMatch(/\bdecision\b/i);
    expect(rowText(container, DONE)).toMatch(/\bdecision\b/i);
  });

  it("test_waiting_decision_rows_name_the_party_and_what_it_waits_for", async () => {
    // covers: BO-4600a-1-iv
    // angle: criterion
    const container = await open();
    const person = rowText(container, PERSON);
    expect(person).toMatch(/the person/i);
    expect(person).toContain(QUESTION);
    expect(person).not.toMatch(/agent session/i);

    const agent = rowText(container, AGENT);
    expect(agent).toMatch(/the agent session/i);
    expect(agent).toMatch(/\bideas\b/);
    expect(agent).not.toMatch(/the person/i);
    expect(agent).not.toContain("idea_generation");
    expect(agent).not.toContain("agent_session");
  });

  it("test_failed_decision_row_shows_the_recorded_reason", async () => {
    // covers: BO-4600a-1-iv
    // angle: criterion
    let container = await open();
    let text = rowText(container, FAILED);
    expect(hasToken(text, "failed"), text).toBe(true);
    expect(text).toContain(REASON);
    expect(text).not.toContain("unsupported");

    cleanup();
    const bare = "The run stopped before a result.";
    container = await open(FIVE.map((e) => (e.run_id === FAILED ? { ...e, reason: { code: null, text: bare } } : e)));
    text = rowText(container, FAILED);
    expect(hasToken(text, "failed"), text).toBe(true);
    expect(text).toContain(bare);
  });

  it("test_unnamed_decision_row_shows_the_whole_run_id_as_name", async () => {
    // covers: BO-4600a-1-iv
    // angle: boundary
    const container = await open();
    const row = rowOf(container, UNNAMED);
    expect(textOf(row)).toContain(UNNAMED);
    expect(textOf(row)).not.toMatch(/unnamed|no name|untitled/i);
    expect(row.querySelector(`a[href="/runs/${UNNAMED}"]`)).not.toBeNull();
    expect(rowText(container, DONE)).toContain("Which test runner the kernel uses");
  });

  it("test_completed_decision_rows_have_no_waiting_line", async () => {
    // covers: BO-4600a-1-iv
    // angle: boundary
    const container = await open();
    const waiting = /wait|the person|the agent session/i;
    for (const id of [PERSON, AGENT]) expect(rowText(container, id), id).toMatch(waiting);
    for (const id of [DONE, UNNAMED]) expect(rowText(container, id), id).not.toMatch(waiting);
  });

  it("test_decision_rows_show_no_step_count_for_absent_or_null_progress", async () => {
    // covers: BO-4600a-1-iv
    // angle: boundary
    const variants: Record<string, Entry[]> = {
      "no progress key": FIVE,
      "progress: null": FIVE.map((e) => ({ ...e, progress: null })),
    };
    for (const [label, runs] of Object.entries(variants)) {
      const container = await open(runs);
      for (const e of runs) {
        const row = rowOf(container, e.run_id);
        // texts the run itself carries may say "steps"; the screen may not
        let own = textOf(row);
        for (const given of [e.name, e.waiting_for, e.reason?.text]) {
          if (given) own = own.split(given).join(" ");
        }
        expect(own, `${label}: ${e.run_id}`).not.toMatch(/\d+\s*(of|\/)\s*\d+|steps?\b/i);
        expect(row.querySelector('[role="progressbar"], progress'), `${label}: ${e.run_id}`).toBeNull();
      }
      cleanup();
    }
  });

  it("test_run_page_lists_the_five_decision_runs_through_the_run_command", async () => {
    // covers: BO-4600a-1-iv
    // angle: reachability
    const container = await open();
    expect(stub.calls()).toContainEqual(["list"]);
    expect(stub.calls().filter((c) => !isReadCall(c))).toEqual([]);
    expectNoShell(probe.spawned);
    for (const id of IDS) expect(rowOf(container, id)).toBeTruthy();
    expect(rowText(container, PERSON)).toContain(QUESTION);
    expect(rowText(container, FAILED)).toContain(REASON);
    for (const id of IDS) expect(rowText(container, id)).not.toMatch(/\bof \d+ steps?\b|\b0 steps?\b/i);
  });
});
