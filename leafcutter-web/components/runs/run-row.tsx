/**
 * One row of the run list, and the pieces of it that the run page shows too.
 * State codes, waiting lines, reasons and figures are shown as given (BO-4600f-4).
 */
import * as React from "react";
import Link from "next/link";
import { Badge } from "@/components/ui/kit";
import { PriorityBadge, PriorityReason, Progress, WorkspaceChips } from "@/components/runs/run-cells";
import type { Run, RunWaiting } from "@/lib/data/runs";
import type { Tone } from "@/lib/status";
import { cn } from "@/lib/utils";

// Colour only: the badge text is always the command's own state code. Class
// names are written out so that Tailwind can see them.
const tone = (hsl: string, text: string, bg: string, border: string, dot: string): Tone => ({
  label: "",
  hsl,
  text,
  bg,
  border,
  dot,
});

const STATE_TONE: Record<string, Tone> = {
  running: tone("var(--warning)", "text-warning", "bg-warning/10", "border-warning/30", "bg-warning"),
  waiting_human: tone("var(--info)", "text-info", "bg-info/10", "border-info/30", "bg-info"),
  waiting_host: tone("var(--chart-4)", "text-[hsl(265_70%_75%)]", "bg-chart-4/10", "border-chart-4/30", "bg-chart-4"),
  completed: tone("var(--success)", "text-success", "bg-success/10", "border-success/30", "bg-success"),
  done: tone("var(--success)", "text-success", "bg-success/10", "border-success/30", "bg-success"),
  failed: tone("var(--destructive)", "text-destructive", "bg-destructive/10", "border-destructive/30", "bg-destructive"),
};

export function StateBadge({ run }: { run: Pick<Run, "status" | "unreadable"> & { signOff?: Run["signOff"] } }) {
  if (run.unreadable) {
    return (
      <Badge tone={STATE_TONE.failed} dot>
        unreadable
      </Badge>
    );
  }
  // Neutral on purpose: it must not read as a run that completed.
  if (run.signOff) return <Badge dot>Signed off by hand</Badge>;
  return (
    <Badge tone={run.status ? STATE_TONE[run.status] : undefined} dot>
      {run.status ?? "state not given"}
    </Badge>
  );
}

/** "2026-12-01T08:11:00Z" reads "2026-12-01 08:11 UTC"; anything else is shown as given. */
export function readableTime(iso: string): string {
  const utc = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(?:Z|\+00:00)$/.exec(iso);
  return utc ? `${utc[1]} ${utc[2]} UTC` : iso;
}

export function Timestamp({ at }: { at: string }) {
  return (
    <time dateTime={at} className="tabular-nums text-foreground/80">
      {readableTime(at)}
    </time>
  );
}

export function LabelledTime({ label, at }: { label: string; at: string | null }) {
  if (!at) return null;
  return (
    <span className="flex gap-1.5">
      <span>{label}</span>
      <Timestamp at={at} />
    </span>
  );
}

export function Waiting({ waiting, withQuestion = true }: { waiting: RunWaiting; withQuestion?: boolean }) {
  const { line, step, partyText, workText, problem } = waiting;
  const question = withQuestion ? waiting.question : null;
  const what = workText ?? question;
  return (
    <div className="space-y-1 text-sm">
      {step && (
        <p className="text-xs text-muted-foreground">
          At step <code className="font-mono text-foreground">{step}</code>
        </p>
      )}
      {line ? (
        <p className="text-foreground">
          <span className="text-muted-foreground">Waits for </span>
          {line}
        </p>
      ) : question && partyText ? (
        <>
          <p className="text-muted-foreground">A question waits for {partyText}</p>
          <p className="text-foreground">{question}</p>
        </>
      ) : partyText ? (
        <p className="text-foreground">
          <span className="text-muted-foreground">Waits for </span>
          {what ? `${partyText}: ${what}` : partyText}
        </p>
      ) : what ? (
        <p className="text-foreground">
          <span className="text-muted-foreground">Open question: </span>
          {what}
        </p>
      ) : null}
      {problem && (
        <p className="text-xs text-destructive">What it waits for could not be read. {problem}</p>
      )}
    </div>
  );
}

/** Shared by the rows and the column heads above them. */
export const ROW_COLUMNS =
  "xl:grid-cols-[2rem_minmax(0,1.4fr)_7.5rem_8rem_minmax(0,0.8fr)_minmax(0,1.4fr)_minmax(0,0.9fr)]";

function RunTitle({ run }: { run: Run }) {
  const title = run.name ?? (run.runId || "(no run id)");
  if (!run.linkable) return <span className="break-words text-sm font-medium text-foreground">{title}</span>;
  return (
    // The stretched ::after makes the whole row the link's target.
    <Link
      href={`/runs/${run.runId}`}
      className="break-words text-sm font-medium text-foreground after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:rounded-lg focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring"
    >
      {title}
    </Link>
  );
}

function Markers({ run }: { run: Run }) {
  const failed = run.failedLeafCount ?? 0;
  return (
    <>
      {run.failure?.restartable === true && <Badge>restartable</Badge>}
      {failed > 0 && (
        <span className="text-xs text-destructive">{`${failed} failed ${failed === 1 ? "step" : "steps"}`}</span>
      )}
    </>
  );
}

export function RunRow({ run }: { run: Run }) {
  const kind = run.runKind ?? run.route;
  return (
    <li
      className={cn(
        "relative grid grid-cols-[2rem_minmax(0,1fr)] gap-x-4 gap-y-2 border-b border-border/60 px-4 py-4 transition-colors last:border-b-0 hover:bg-secondary/50 active:bg-secondary/70 sm:px-5 xl:items-center",
        ROW_COLUMNS,
      )}
    >
      <div className="text-sm font-semibold tabular-nums text-muted-foreground">
        {run.queuePosition === null ? (
          <span aria-hidden>–</span>
        ) : (
          <>
            <span className="sr-only">Place in the list </span>
            {run.queuePosition}
          </>
        )}
      </div>
      <div className="min-w-0">
        <RunTitle run={run} />
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {kind && <Badge>{kind}</Badge>}
          {run.name && run.name !== run.runId && <span className="break-all font-mono">{run.runId}</span>}
        </div>
        <div className="mt-1 flex flex-wrap gap-x-4 text-xs text-muted-foreground">
          <LabelledTime label="Started" at={run.startedAt} />
          <LabelledTime label="Last change" at={run.lastChangeAt} />
        </div>
      </div>
      <div className="col-start-2 xl:col-start-auto">
        <PriorityBadge priority={run.priority} status={run.priorityStatus} />
        <PriorityReason reason={run.priorityReason} />
      </div>
      <div className="col-start-2 flex flex-wrap items-center gap-1.5 xl:col-start-auto xl:flex-col xl:items-start">
        <StateBadge run={run} />
        {/* A signed-off run's old failure is history: the run page keeps it. */}
        {!run.signOff && <Markers run={run} />}
      </div>
      <div className="col-start-2 min-w-0 xl:col-start-auto">
        <Progress progress={run.progress} status={run.signOff ? null : run.status} countLine={run.headlineSubgraph} />
        {!run.progress && !run.headlineSubgraph && (
          <span aria-hidden className="hidden text-xs text-muted-foreground xl:inline">
            —
          </span>
        )}
      </div>
      <div className="col-start-2 min-w-0 space-y-1 break-words xl:col-start-auto">
        {run.waiting && <Waiting waiting={run.waiting} />}
        {run.reason && !run.signOff && (
          // Cut only where the run page, behind the row link, shows it in full.
          <p className={cn("text-sm text-foreground/80", run.linkable && "line-clamp-3")}>
            {run.reason}
          </p>
        )}
      </div>
      <div className="col-start-2 min-w-0 space-y-1 xl:col-start-auto">
        {!run.unreadable && <WorkspaceChips workspaces={run.workspaces} pathHint={!run.linkable} />}
        {run.branch && <p className="break-all font-mono text-xs text-foreground/80">{run.branch}</p>}
      </div>
    </li>
  );
}
