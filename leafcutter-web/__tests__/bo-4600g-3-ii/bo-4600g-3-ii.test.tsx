/**
 * BO-4600g-3-ii - an opened failed run shows the step it failed at, the cause,
 * the remedy and whether it can be restarted, and reading it changes nothing.
 *
 * covers: BO-4600g-3-ii
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import type { StubInstall } from "../helpers/stub-run-command";
import { isReadCall } from "../bo-4600a-1/run-screen";
import { endInstall, newInstall, openRun, textOf } from "../bo-4600g-3/support";
import { NOT_RESTARTABLE, RESTARTABLE, serveReal, status } from "../bo-4600f-4/real-runs";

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

const failureText = () => textOf(screen.getByRole("region", { name: /^failure\b/i }));

/** The labels of the steps that read failed. */
function failedSteps(id: string): string[] {
  const listed = status(id).step_list;
  const items = within(screen.getByRole("list", { name: /^steps$/i })).getAllByRole("listitem");
  expect(items).toHaveLength(listed.length);
  return listed
    .filter((step: { label: string }, n: number) => /\bfailed\b/.test(textOf(items[n]).replace(step.label, " ")))
    .map((step: { label: string }) => step.label);
}

function expectRestartableFailure() {
  const { failure } = status(RESTARTABLE);
  const text = failureText();
  expect(text, "the step").toMatch(/author[_-]ba|Draft the behaviour/);
  expect(text, "the cause").toMatch(/provider[ _]unavailable/i);
  expect(text, "the provider").toMatch(/\bprovider\b\W{0,4}codex\b/i);
  expect(text, "the remedy in full").toContain(failure.remedy);
  expect(text).toMatch(/\bcan be restarted\b/i);
  expect(text).not.toMatch(/\bcannot be restarted\b/i);
}

describe("BO-4600g-3-ii: an opened failed run", () => {
  it("test_restartable_failed_run_shows_step_cause_provider_remedy", async () => {
    // covers: BO-4600g-3-ii
    // angle: criterion
    serveReal(stub);
    await openRun(RESTARTABLE);
    expect(failedSteps(RESTARTABLE)).toEqual(["Draft the behaviour"]);
    expectRestartableFailure();
  });

  it("test_non_restartable_failed_run_says_it_cannot_be_restarted", async () => {
    // covers: BO-4600g-3-ii
    // angle: boundary
    const { failure } = status(NOT_RESTARTABLE);
    serveReal(stub);
    await openRun(NOT_RESTARTABLE);
    expect(failedSteps(NOT_RESTARTABLE)).toEqual(["Review the behaviour"]);
    const text = failureText();
    expect(text).toMatch(/gate[_-]ba|Review the behaviour/);
    expect(text).toMatch(/changed[ _]since[ _]approval/i);
    expect(text).toContain(failure.remedy);
    expect(text).toMatch(/\bcannot be restarted\b/i);
    expect(text).not.toMatch(/\bcan be restarted\b/i);
    expect(text, "no provider line for a failure without one").not.toMatch(/\bprovider\b|\bnull\b/i);
  });

  it("test_looking_at_a_failure_triggers_no_restart", async () => {
    // covers: BO-4600g-3-ii
    // angle: failure
    serveReal(stub);
    for (const id of [RESTARTABLE, NOT_RESTARTABLE]) {
      await openRun(id);
      expect(failureText(), "control: the failure is on screen").toContain(status(id).failure.remedy);
      for (const role of ["button", "link"]) {
        expect(screen.queryAllByRole(role, { name: /restart|resume|retry|try again/i }), role).toHaveLength(0);
      }
      expect(stub.calls()).toContainEqual(["status", id]);
    }
    expect(stub.calls().filter((c) => !isReadCall(c))).toEqual([]);
  });

  it("test_detail_view_shows_the_failure_block_for_a_failed_run", async () => {
    // covers: BO-4600g-3-ii
    // angle: reachability
    serveReal(stub);
    await openRun(RESTARTABLE);
    expectRestartableFailure();
    expect(stub.calls()).toContainEqual(["status", RESTARTABLE]);
  });
});
