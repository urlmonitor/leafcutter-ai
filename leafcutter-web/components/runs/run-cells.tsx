/** The figures of one run, shown on the list and on the run page (BO-4600f-4). */
import * as React from "react";
import { Badge, Meter } from "@/components/ui/kit";
import { PRIORITY_TONE } from "@/lib/status";
import type { Run, RunWorkspace } from "@/lib/data/runs";

const METER_COLOR: Record<string, string> = {
  completed: "var(--success)",
  failed: "var(--destructive)",
  cancelled: "var(--muted-foreground)",
};

const count = (p: { done: number; total: number; unit: string | null }) => `${p.done} of ${p.total}${p.unit ? ` ${p.unit}` : ""}`;

/** Priority as given; "none" only when the answer says so, otherwise "unknown". */
export function PriorityBadge({ priority, status }: { priority: string | null; status: string | null }) {
  const word = priority ?? (status === "none" ? "none" : "unknown");
  const tone = priority && priority in PRIORITY_TONE ? PRIORITY_TONE[priority as keyof typeof PRIORITY_TONE] : undefined;
  return <Badge tone={tone}>{`Priority ${word}`}</Badge>;
}

/** Why the priority reads as it does, in the command's own words. */
export function PriorityReason({ reason }: { reason: string | null }) {
  return reason ? <p className="mt-1 break-words text-xs text-muted-foreground">{reason}</p> : null;
}

/** The bar only draws the two given figures; no bar without them. */
export function Progress({
  progress,
  status,
  countLine = null,
}: {
  progress: Run["progress"];
  status: string | null;
  countLine?: Run["headlineSubgraph"];
}) {
  if (!progress && !countLine) return null;
  return (
    <div className="space-y-1">
      {progress === "unavailable" && <p className="text-xs text-destructive">Progress unavailable</p>}
      {progress && progress !== "unavailable" && (
        <>
          <p className="text-sm font-medium tabular-nums text-foreground">{count(progress)}</p>
          {progress.total > 0 && (
            <div aria-hidden>
              <Meter
                value={(100 * progress.done) / progress.total}
                color={(status && METER_COLOR[status]) || "var(--warning)"}
              />
            </div>
          )}
        </>
      )}
      {countLine === "unavailable" && <p className="text-xs text-destructive">Criteria count unavailable</p>}
      {countLine && countLine !== "unavailable" && (
        <p className="text-xs tabular-nums text-muted-foreground">{`${countLine.label}: ${count(countLine)}`}</p>
      )}
    </div>
  );
}

/** Kind and state of each workspace; nothing when the answer does not say. */
export function WorkspaceChips({
  workspaces,
  pathHint,
}: {
  workspaces: RunWorkspace[] | null | undefined;
  /** A hover title is out of reach under a row's stretched link. */
  pathHint: boolean;
}) {
  if (workspaces === undefined) return null;
  if (workspaces === null) return <p className="text-xs text-destructive">Workspaces unavailable</p>;
  if (workspaces.length === 0) return <p className="text-xs text-muted-foreground">No workspace</p>;
  return (
    <div className="space-y-1">
      {workspaces.map((ws, index) => (
        <div key={index} className="flex flex-wrap items-center gap-1.5 text-xs" title={pathHint ? (ws.path ?? undefined) : undefined}>
          <span className="font-mono text-muted-foreground">{ws.kind ?? "kind not given"}</span>
          <Badge>{ws.state ?? "unknown"}</Badge>
          {!ws.state && ws.stateReason && <span className="min-w-0 break-words text-muted-foreground">{ws.stateReason}</span>}
        </div>
      ))}
    </div>
  );
}
