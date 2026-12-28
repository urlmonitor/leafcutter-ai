/**
 * BO-4600g-3-ii - the failure block names the step the step list marks failed.
 *
 * `failure.node` is given as recorded (BO-4600f-1) and can be an internal name
 * that is no step id: `choose_stages` belongs to the step `classify`.
 *
 * covers: BO-4600g-3-ii
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import type { StubInstall } from "../helpers/stub-run-command";
import { endInstall, newInstall, openRun, serve, textOf, type Json } from "../bo-4600g-3/support";
import { NOT_RESTARTABLE, status } from "../bo-4600f-4/real-runs";

vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ headers: () => new Headers(), cookies: () => ({ get: () => undefined }) }));
vi.mock("next/navigation", () => ({
  notFound: vi.fn(),
  redirect: vi.fn(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));

let stub: StubInstall;
beforeEach(() => {
  stub = newInstall();
});
afterEach(() => endInstall(stub));

const PREPARE = "Prepare the run";
const TRIAGE = "Classify the request";
const CLASSIFY = "Decide which design artifacts are needed";

function step(id: string, label: string, state: string): Json {
  return { id, label, actor_kind: "llm", status: state, is_subgraph: false, level_id: null };
}

const steps = (classify: string) => [
  step("start_run", PREPARE, "done"),
  step("triage", TRIAGE, "done"),
  step("classify", CLASSIFY, classify),
];

/** Opens a failed run with this recorded node and step list; returns the block's text. */
async function failureText(node: string, list: Json[] | null, current?: string): Promise<string> {
  const base = status(NOT_RESTARTABLE);
  const failed = list?.find((s) => s.status === "failed");
  const answer = {
    ...base,
    failure: { ...base.failure, node },
    step_list: list,
    current_step_id: current ?? failed?.id ?? null,
  };
  serve(stub, [answer]);
  await openRun(NOT_RESTARTABLE);
  return textOf(screen.getByRole("region", { name: /^failure\b/i }));
}

describe("BO-4600g-3-ii: the step the failure block names", () => {
  it("test_internal_node_shows_the_label_of_the_one_failed_step", async () => {
    // covers: BO-4600g-3-ii
    // angle: seam
    const text = await failureText("choose_stages", steps("failed"));
    expect(text, "the step the list marks failed").toContain(CLASSIFY);
    expect(text).not.toContain(PREPARE);
    expect(text).not.toContain(TRIAGE);
  });

  it("test_internal_node_without_a_failed_step_shows_the_recorded_node", async () => {
    // covers: BO-4600g-3-ii
    // angle: boundary
    const text = await failureText("choose_stages", steps("pending"));
    expect(text).toContain("choose_stages");
    for (const label of [PREPARE, TRIAGE, CLASSIFY]) expect(text).not.toContain(label);
  });

  it("test_run_without_a_step_list_shows_the_recorded_node", async () => {
    // covers: BO-4600g-3-ii
    // angle: boundary
    const text = await failureText("choose_stages", null);
    expect(text).toContain("choose_stages");
    expect(text).not.toContain(CLASSIFY);
  });

  it("test_internal_node_among_several_failed_steps_shows_the_current_one", async () => {
    // covers: BO-4600g-3-ii
    // angle: discrimination
    // The current step is neither the first nor the last of the failed ones.
    const list = [
      step("start_run", PREPARE, "failed"),
      step("triage", TRIAGE, "failed"),
      step("classify", CLASSIFY, "failed"),
    ];
    const text = await failureText("choose_stages", list, "triage");
    expect(text).toContain(TRIAGE);
    expect(text).not.toContain(PREPARE);
    expect(text).not.toContain(CLASSIFY);
  });

  it("test_node_that_is_a_step_id_keeps_its_own_label", async () => {
    // covers: BO-4600g-3-ii
    // angle: discrimination
    // The node names a step, so another step reading failed does not replace it.
    const text = await failureText("triage", steps("failed"));
    expect(text).toContain(TRIAGE);
    expect(text).not.toContain(CLASSIFY);
  });
});
