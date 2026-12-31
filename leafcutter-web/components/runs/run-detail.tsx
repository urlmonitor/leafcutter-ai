/**
 * The page of one run (BO-4600g-3): read-only. A step run shows its steps, a
 * decision run its recorded entries; states and reasons are shown as given.
 * A failed run also says why (BO-4600g-3-ii).
 */
import * as React from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { Badge, Panel } from "@/components/ui/kit";
import { RunHistory } from "@/components/runs/run-history";
import { PriorityBadge, PriorityReason, Progress } from "@/components/runs/run-cells";
import { RunFailureBlock } from "@/components/runs/run-failure";
import { LabelledTime, StateBadge, Timestamp, Waiting } from "@/components/runs/run-row";
import { cn } from "@/lib/utils";
import type { RunDetail as Detail, RunSignOff, RunStep, RunWorkspace, StatusChange } from "@/lib/data/runs";

const ACTOR_WORD: Record<string, string> = {
  human: "person",
  llm: "model",
  jev: "Jev",
  deterministic: "code",
};

export function BackToRuns() {
  return (
    <Link
      href="/runs"
      className="mb-5 inline-flex items-center gap-2 rounded-lg border border-border bg-secondary/50 px-3 py-1.5 text-sm font-medium text-foreground transition-colors hover:border-primary/50 hover:bg-secondary active:bg-secondary/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <ArrowLeft className="h-4 w-4" aria-hidden />
      Back to runs
    </Link>
  );
}

function Steps({ steps, stopped }: { steps: RunStep[] | null; stopped: boolean }) {
  return (
    <Panel>
      <h2 className="eyebrow mb-3">Steps</h2>
      {steps ? (
        <ol aria-label="Steps" className="space-y-1.5">
          {steps.map((step, index) => (
            <li
              key={`${step.id}-${index}`}
              aria-current={step.current ? "step" : undefined}
              className={cn(
                "flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2.5",
                !step.current && "border-border/60",
                step.current && (stopped ? "border-destructive/60 bg-destructive/10" : "border-primary/60 bg-primary/10"),
              )}
            >
              <span className="min-w-0 break-words text-sm font-medium text-foreground">
                {step.label}
                {step.current && (
                  <span className={cn("ml-2 text-xs font-semibold", stopped ? "text-destructive" : "text-primary")}>
                    {stopped ? "Stopped here" : "Current step"}
                  </span>
                )}
              </span>
              <span className="flex items-center gap-2">
                <Badge>{step.actorKind ? (ACTOR_WORD[step.actorKind] ?? step.actorKind) : "actor not given"}</Badge>
                <StateBadge run={{ status: step.status, unreadable: false }} />
              </span>
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-sm text-destructive">The step list of this run is unavailable.</p>
      )}
    </Panel>
  );
}

function Workspaces({ workspaces }: { workspaces: RunWorkspace[] | null }) {
  return (
    <Panel>
      <h2 className="eyebrow mb-3">Workspaces</h2>
      {!workspaces ? (
        <p className="text-sm text-destructive">The workspaces of this run are unavailable.</p>
      ) : workspaces.length === 0 ? (
        <p className="text-sm text-muted-foreground">This run works without a workspace.</p>
      ) : (
        <ul className="space-y-3">
          {workspaces.map((ws, index) => (
            <li key={index} className="rounded-lg border border-border/60 p-3 text-sm">
              <div className="mb-1.5 flex flex-wrap items-center gap-2">
                {ws.kind && <Badge>{ws.kind}</Badge>}
                <span className="font-medium text-foreground">{ws.state ?? "unknown"}</span>
                {!ws.state && ws.stateReason && <span className="min-w-0 break-words text-muted-foreground">{ws.stateReason}</span>}
              </div>
              {ws.branch && <div className="break-all font-mono text-xs text-foreground/80">{ws.branch}</div>}
              {ws.path && <div className="break-all font-mono text-xs text-muted-foreground">{ws.path}</div>}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function LastChange({ change }: { change: StatusChange | null }) {
  return (
    <Panel>
      <h2 className="eyebrow mb-3">Last status change</h2>
      {change ? (
        <div className="space-y-1 text-sm">
          {change.why && <p className="break-words text-foreground">{change.why}</p>}
          <p className="text-xs text-muted-foreground">
            By {change.by ?? "unknown"}
            {change.channel && ` through ${change.channel}`}
            {change.at && (
              <>
                {" · "}
                <Timestamp at={change.at} />
              </>
            )}
          </p>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">Unknown.</p>
      )}
    </Panel>
  );
}

function SignOff({ signOff, status }: { signOff: RunSignOff; status: string | null }) {
  const proof = [
    ["Requirement", signOff.requirement],
    ["Pull request", signOff.pullRequest],
    ["Commit", signOff.commit],
  ].filter((row): row is [string, string] => row[1] !== null);
  return (
    <Panel>
      <h2 className="eyebrow mb-3">Signed off by hand</h2>
      <div className="space-y-2 text-sm">
        <p className="whitespace-pre-wrap break-words text-foreground">{signOff.reason}</p>
        {proof.length > 0 && (
          <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1">
            {proof.map(([name, value]) => (
              <React.Fragment key={name}>
                <dt className="text-muted-foreground">{name}</dt>
                <dd className="break-all font-mono text-xs text-foreground/80">{value}</dd>
              </React.Fragment>
            ))}
          </dl>
        )}
        <p className="text-xs text-muted-foreground">
          Marked <Timestamp at={signOff.markedAt} />. The run did not finish by itself; its recorded state stays{" "}
          <code className="font-mono text-foreground">{status ?? "not given"}</code>
        </p>
      </div>
    </Panel>
  );
}

export function RunDetail({ run }: { run: Detail }) {
  const kind = run.runKind ?? run.route;
  // The failure block already holds a reason that only repeats its remedy.
  const repeated = !!run.failure?.remedy && !!run.reason?.includes(run.failure.remedy);
  const saysPriority = run.priority !== null || run.priorityStatus !== null;
  return (
    <div className="animate-fade-in">
      <BackToRuns />
      <header className="mb-6">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <StateBadge run={run} />
          {kind && <Badge>{kind}</Badge>}
          {saysPriority && <PriorityBadge priority={run.priority} status={run.priorityStatus} />}
        </div>
        {run.priorityReason && (
          <div className="mb-2">
            <PriorityReason reason={run.priorityReason} />
          </div>
        )}
        <h1 className="break-words text-2xl font-semibold tracking-tight text-foreground">
          {run.name ?? run.runId}
        </h1>
        {run.name && run.name !== run.runId && (
          <p className="mt-1 break-all font-mono text-xs text-muted-foreground">{run.runId}</p>
        )}
        <div className="mt-2 flex flex-wrap gap-x-6 text-xs text-muted-foreground">
          <LabelledTime label="Started" at={run.startedAt} />
          <LabelledTime label="Last change" at={run.lastChangeAt} />
        </div>
        {(run.progress || run.headlineSubgraph === "unavailable") && (
          <div className="mt-3 max-w-xs">
            <Progress progress={run.progress} status={run.signOff ? null : run.status} countLine={run.headlineSubgraph} />
          </div>
        )}
        <div className="mt-3 space-y-1 break-words">
          {/* The full question has its own block below. */}
          {run.waiting && <Waiting waiting={run.waiting} withQuestion={!run.openQuestion} />}
          {run.reason && !repeated && <p className="text-sm text-foreground/80">{run.reason}</p>}
        </div>
      </header>

      <div className="space-y-5">
        {run.signOff && <SignOff signOff={run.signOff} status={run.status} />}
        {run.failure && <RunFailureBlock failure={run.failure} steps={run.steps} />}
        {run.openQuestion && (
          <section
            aria-label="Open question"
            aria-current="true"
            className="rounded-xl border border-info/40 bg-info/10 p-5"
          >
            <h2 className="eyebrow mb-2">Open question</h2>
            <p className="whitespace-pre-wrap break-words text-sm text-foreground">{run.openQuestion}</p>
            {run.answerNotes.map((note) => (
              <p key={note} className="mt-3 break-words text-xs text-muted-foreground">
                {note}
              </p>
            ))}
          </section>
        )}
        {run.questionMissing && (
          <p className="text-sm text-destructive">The open question of this run is unavailable.</p>
        )}
        {run.decision ? <RunHistory history={run.history} /> : <Steps steps={run.steps} stopped={run.status === "failed"} />}
        {run.workspaces !== undefined && <Workspaces workspaces={run.workspaces} />}
        {run.lastChange !== undefined && <LastChange change={run.lastChange} />}
      </div>
    </div>
  );
}
