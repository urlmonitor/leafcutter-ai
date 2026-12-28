/**
 * Why a run failed (BO-4600g-3-ii): step, cause, provider, remedy and whether it
 * can be restarted, as the run command says. It offers no restart.
 * The step is named as the step list names it, also when the recorded node is
 * an internal name that is no step id.
 */
import * as React from "react";
import type { RunFailure, RunStep } from "@/lib/data/runs";

function restartLine(restartable: boolean | null): string {
  if (restartable === null) return "restart not stated";
  return restartable ? "can be restarted" : "cannot be restarted";
}

function Term({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="min-w-0 break-words text-foreground">{children}</dd>
    </>
  );
}

/** The step of the recorded node; else the failed step the list shows, the current one if several. */
function failedStep(node: string | null, steps: RunStep[]): RunStep | undefined {
  const named = steps.find((step) => step.id === node);
  if (named) return named;
  const failed = steps.filter((step) => step.status === "failed");
  return failed.length === 1 ? failed[0] : failed.find((step) => step.current);
}

export function RunFailureBlock({ failure, steps }: { failure: RunFailure; steps: RunStep[] | null }) {
  const { node, code, kind, provider, remedy } = failure;
  const label = steps ? failedStep(node, steps)?.label : undefined;
  const cause = code ?? kind;
  return (
    <section aria-label="Failure" className="rounded-xl border border-destructive/40 bg-destructive/10 p-5">
      <h2 className="eyebrow mb-3">{`Failure · ${restartLine(failure.restartable)}`}</h2>
      <dl className="grid gap-x-5 gap-y-1.5 text-sm sm:grid-cols-[6rem_minmax(0,1fr)]">
        <Term name="Step">
          {label && <span className="mr-2 font-semibold">{label}</span>}
          <code className="font-mono text-xs text-muted-foreground">{node ?? "not given"}</code>
        </Term>
        <Term name="Cause">
          {cause ? <code className="font-mono text-xs">{cause}</code> : "not given"}
          {code && kind && kind !== code && <span className="text-muted-foreground">{` (${kind})`}</span>}
        </Term>
        {provider && <Term name="Provider">{provider}</Term>}
        <Term name="Remedy">{remedy ?? "not given"}</Term>
      </dl>
    </section>
  );
}
