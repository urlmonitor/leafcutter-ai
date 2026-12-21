// --- Prerequisite gate (BO-100e-1-ii): the single-ticket driver's answer to "may this ticket be driven yet?".
// build-ticket.js drives one ticket; without this block it drove whatever it was pointed at, so on the same records
// build-feature.js withheld a dependant whose prerequisite was missing or unfinished while build-ticket.js drove it
// anyway (the twin seam BO-400a-2-ii holds closed). A depends_on entry is resolved where the ticket frontmatter hook
// and build-feature.js's resolveDependsOnPath() (BO-3900e) resolve it: beside the dependant's OWN ticket --
// <dir>/<entry>, <dir>/done/<entry>, and <dir>/../<entry> only when the dependant itself sits in done/ -- never on
// the worktree root. An entry beginning "tickets/" is worktree-root-relative and an absolute entry is used as
// written, each a single candidate. A form that is neither absolute nor relative (BO-3900c) has no candidate.
// States use build-feature.js's vocabulary: `succeeded_before_this_run` (its own record reads status: done) releases;
// `not_in_run_set` (found, not done) and `unresolved_reference` (no file under either accepted spelling -- reported
// as such so a misspelling is distinguishable from work that is merely not finished) withhold. An unfound
// prerequisite NEVER releases (BO-100e-1-i from the other side). Existence is decided by the route's own record
// read-back, passed in as `readRecord`, so no new file-system call is introduced. Self-contained: E2 bodies cannot
// require a module (ADR-030), and build-ticket.js carries no BO-3900 path helpers of its own.
function prerequisitePath(input) {
  const slashed = String(input).replace(/\\/g, "/");
  const rootMatch = /^([A-Za-z]:\/|\/\/[^/]+\/[^/]+(\/|$)|\/)/.exec(slashed);
  const root = rootMatch ? rootMatch[0].replace(/\/?$/, "/") : "";
  const stack = [];
  for (const seg of slashed.slice(root.length).split("/")) {
    if (seg === "" || seg === ".") continue;
    if (seg !== "..") stack.push(seg);
    else if (stack.length > 0) stack.pop();
    else if (root === "") stack.push("..");
  }
  return root + stack.join("/");
}
function prerequisiteCandidates(entry, ticketPath, worktreePath) {
  if (typeof entry !== "string" || entry.trim() === "" || (entry.match(/[A-Za-z]:[\\/]/g) || []).length >= 2) return [];
  if (/^(\\\\[^\\/]|[A-Za-z]:[\\/]|\/)/.test(entry)) return [prerequisitePath(entry)];
  if (/^([A-Za-z]:|\\(?!\\))/.test(entry)) return [];
  if (/^tickets\//.test(prerequisitePath(entry))) return [prerequisitePath(`${worktreePath}/${entry}`)];
  const dir = prerequisitePath(ticketPath).replace(/\/[^/]*$/, "");
  const roots = [dir, `${dir}/done`].concat(/\/done$/.test(dir) ? [`${dir}/..`] : []);
  return roots.map((root) => prerequisitePath(`${root}/${entry}`));
}
// Returns null when every prerequisite is done (or there are none), else {withheld_by, prerequisite_states,
// unresolved_references} -- the last naming each raw depends_on string that resolved to no file.
async function prerequisiteGate(entries, ticketPath, worktreePath, readRecord) {
  const self = prerequisitePath(ticketPath);
  const withheldBy = [];
  const states = {};
  const unresolved = [];
  for (const entry of Array.isArray(entries) ? entries : []) {
    const candidates = prerequisiteCandidates(entry, ticketPath, worktreePath);
    let found = null;
    for (const candidate of candidates) {
      const record = await readRecord(candidate);
      if (record && record.readable === true) { found = { path: candidate, record }; break; }
    }
    const key = found ? found.path : candidates[0] || String(entry);
    if (key === self) continue;
    if (!found) unresolved.push(entry);
    const state = !found ? "unresolved_reference" : found.record.lifecycle_status === "done" ? "succeeded_before_this_run" : "not_in_run_set";
    states[key] = state;
    if (state !== "succeeded_before_this_run") withheldBy.push(key);
  }
  return withheldBy.length ? { withheld_by: withheldBy, prerequisite_states: states, unresolved_references: unresolved } : null;
}
