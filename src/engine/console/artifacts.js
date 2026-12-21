// The artifacts of a course (contracts/console-views.md *Artifacts*), from `artifacts` and
// `artifactTypes` of the course query (docs/lpmn-api.md §2, *The state of a course*).
// `status.js` passes `{ cell, changedAt, redraw }`, so this module does not import it (research R6).

let seen = null;                                       // ids drawn so far for the shown course (R8)
const openTypes = new Map(), openHistories = new Set();
let filter = "";

/** Forget the section's state: another course is shown (data-model.md *Section state*). */
export function forgetArtifacts() { seen = null; openTypes.clear(); openHistories.clear(); filter = ""; }

/** The section, or "" when the model has no artifact types (FR-001). */
export function artifactsPart(c, view) { return ""; }
