/**
 * Reads single fields of the run command's answers (BO-4600f-4, BO-4600g-3,
 * BO-4600g-3-ii). Values are passed on as given; what is missing or of another
 * type becomes `null`, so that nothing is made up on screen.
 */

export type Fields = Record<string, unknown>;

export interface RunProgress {
  done: number;
  total: number;
  unit: string | null;
}

/** The line a run may carry that counts its criteria, for example "Build ACs". */
export interface RunCountLine extends RunProgress {
  label: string;
}

export interface RunFailure {
  node: string | null;
  kind: string | null;
  code: string | null;
  provider: string | null;
  remedy: string | null;
  /** Null when the answer does not say. */
  restartable: boolean | null;
}

export interface RunWorkspace {
  kind: string | null;
  branch: string | null;
  path: string | null;
  state: string | null;
  stateReason: string | null;
}

/** A person's sign-off of a run (BO-4600f-5). The run's own state stays beside it. */
export interface RunSignOff {
  markedAt: string;
  reason: string;
  requirement: string | null;
  pullRequest: string | null;
  commit: string | null;
}

export const isObject = (v: unknown): v is Fields => v !== null && typeof v === "object" && !Array.isArray(v);
export const str = (v: unknown): string | null => (typeof v === "string" && v !== "" ? v : null);
export const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** All entries or nothing: a part of a list must not pass as the whole. */
export function allOf<T>(value: unknown, read: (entry: Fields) => T | null): T[] | null {
  if (!Array.isArray(value)) return null;
  const out: T[] = [];
  for (const entry of value) {
    const item = isObject(entry) ? read(entry) : null;
    if (item === null) return null;
    out.push(item);
  }
  return out;
}

export function toProgress(value: unknown): RunProgress | null {
  if (!isObject(value)) return null;
  const done = num(value.done);
  const total = num(value.total);
  return done === null || total === null ? null : { done, total, unit: str(value.unit) };
}

export function toCountLine(value: unknown): RunCountLine | null {
  const progress = toProgress(value);
  const label = isObject(value) ? str(value.label) : null;
  return progress && label ? { ...progress, label } : null;
}

/** A figure the answer gives but that cannot be read is "unavailable", not absent. */
export type Figure<T> = T | "unavailable" | null;

export function toFigure<T>(value: unknown, read: (value: unknown) => T | null): Figure<T> {
  return value === undefined || value === null ? null : (read(value) ?? "unavailable");
}

export function toFailure(value: unknown): RunFailure | null {
  if (!isObject(value)) return null;
  return {
    node: str(value.node),
    kind: str(value.kind),
    code: str(value.code),
    provider: str(value.provider),
    remedy: str(value.remedy),
    restartable: typeof value.restartable === "boolean" ? value.restartable : null,
  };
}

export function toSignOff(value: unknown): RunSignOff | null {
  if (!isObject(value)) return null;
  // The same rule as the run command's: a blank text says nothing.
  const said = (v: unknown) => (str(v)?.trim() ? str(v) : null);
  const markedAt = said(value.marked_at);
  const reason = said(value.reason);
  if (!markedAt || !reason) return null;
  return {
    markedAt,
    reason,
    requirement: str(value.requirement),
    pullRequest: str(value.pull_request),
    commit: str(value.commit),
  };
}

/** `undefined` when the answer does not say; null when unusable; `[]` when the run uses none. */
export function toWorkspaces(value: unknown): RunWorkspace[] | null | undefined {
  if (value === undefined) return undefined;
  return allOf<RunWorkspace>(value, (w) => ({
    kind: str(w.kind),
    branch: str(w.branch),
    path: str(w.path),
    state: str(w.state),
    stateReason: str(w.state_reason),
  }));
}
