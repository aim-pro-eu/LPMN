// The artifacts of a course (contracts/console-views.md *Artifacts*), from `artifacts` and
// `artifactTypes` of the course query (docs/lpmn-api.md §2, *The state of a course*; runtime §1.7).
// `status.js` passes `{ cell, changedAt, redraw }`, so this module does not import it (research R6).
import { $, el } from "./dom.js";
import { onArtifact, person, show, time, words } from "./values.js";

const MARKED = 3000, FOLD = 20;                        // FR-009; FR-012: more entries than this start folded
let seen = null;                                       // ids drawn so far for the shown course (R8)
const openTypes = new Map(), openHistories = new Set();
let filter = "", pieces = [], target = null;
let current = null;                                    // the `view` of the last drawing, for `reveal`

/** Forget the section's state: another course is shown (data-model.md *Section state*). */
export function forgetArtifacts() { seen = null; openTypes.clear(); openHistories.clear(); filter = ""; pieces = []; target = null; }

/**
 * Pieces of work (data-model.md *Piece of work*, research R4): an artifact with every artifact whose
 * `previous` chain reaches it. `artifacts` is in the order recorded, so a first version comes first.
 */
function piecesOf(artifacts) {
  const byId = new Map(artifacts.map(a => [a.artifact, a]));
  const firstOf = a => {
    const passed = new Set();
    while (a.previous && byId.has(a.previous) && !passed.has(a.artifact)) { passed.add(a.artifact); a = byId.get(a.previous); }
    return a;
  };
  const groups = new Map();
  artifacts.forEach((a, position) => {
    const first = firstOf(a).artifact;
    if (!groups.has(first)) groups.set(first, { first, type: a.type, versions: [], people: new Set(), position });
    const p = groups.get(first);
    p.versions.unshift(a);                             // newest first
    p.position = position;                             // that of its latest version (R3)
    a.authors.forEach(id => p.people.add(id));
  });
  return [...groups.values()];
}

/** Content opens only when it is a web link (FR-005, research R5); anything else is text. */
function content(value) {
  if (value === null || value === undefined) return el("span", { className: "soft" }, "no content");
  try {
    const url = new URL(value);
    if (url.protocol === "http:" || url.protocol === "https:")
      return el("a", { href: url.href, target: "_blank", rel: "noopener noreferrer" }, value);
  } catch { /* not a URL: shown as text */ }
  return el("code", {}, value);
}

/** One version: who made it, how and when, its attributes and its content (FR-004, FR-010). */
function version(a, c, view, withId) {
  const type = c.artifactTypes.find(t => t.name === a.type);
  const titles = Object.fromEntries(c.progress.map(p => [p.activity, p.title]));
  const marked = Date.now() - (view.changedAt.get("artifact/" + a.artifact) || 0) < MARKED;
  const who = [a.authors.map(person).join(", "), a.agents.length ? `with ${a.agents.map(words).join(", ")}` : ""].filter(Boolean).join(" ");
  return el("div", { className: "version" + (marked ? " changed" : ""), ...(withId ? { id: "artifact-" + a.artifact } : {}) },
    el("p", { className: "about" }, el("strong", {}, a.artifact), " · ", who || "nobody", " · ",
      titles[a.activity] || words(a.activity), " · ", time(a.createdAt)),
    el("table", { className: "pairs" }, el("tbody", {},
      ...(type ? type.attributes : Object.keys(a.attributes)).map(k => el("tr", {}, el("th", { scope: "row" }, words(k)), el("td", {}, show(a.attributes[k] ?? null)))),
      el("tr", {}, el("th", { scope: "row" }, "Content"), el("td", {}, content(a.content))))));
}

/** An entry: the latest version, and the others as its history (FR-006). */
function entry(p, c, view) {
  const [latest, ...earlier] = p.versions;
  return el("article", { className: "artifact" }, version(latest, c, view, true),
    earlier.length ? el("details", { className: "history", open: openHistories.has(p.first),
      ontoggle: e => e.target.open ? openHistories.add(p.first) : openHistories.delete(p.first) },
      el("summary", {}, `History (${p.versions.length} versions)`),
      version(latest, c, view, false), ...earlier.map(a => version(a, c, view, true))) : "");
}

/** The person filter (FR-008): entries with a version by that person. */
function chooser(c, view) {
  const ids = [...new Set(Object.values(c.people).flat())];
  return el("label", { className: "filter" }, "Person ",
    el("select", { onchange: e => { filter = e.target.value; view.redraw(); } },
      el("option", { value: "", selected: !filter }, "everyone"),
      ...ids.map(id => el("option", { value: id, selected: id === filter }, person(id)))));
}

/** The section, or "" when the model has no artifact types (FR-001). Only from `c.artifacts` (FR-002, FR-011). */
export function artifactsPart(c, view) {
  if (!c.artifactTypes.length) return "";
  current = view;
  pieces = piecesOf(c.artifacts);
  const now = Date.now();
  if (seen) for (const a of c.artifacts) if (!seen.has(a.artifact)) view.changedAt.set("artifact/" + a.artifact, now);
  seen = new Set(c.artifacts.map(a => a.artifact));
  const shown = pieces.filter(p => !filter || p.people.has(filter));
  const groups = c.artifactTypes.map(t => [t, shown.filter(p => p.type === t.name).sort((x, y) => y.position - x.position)]).filter(([, ps]) => ps.length);
  const folded = pieces.length > FOLD;               // decided once per group, when it first appears (FR-012)
  for (const [t] of groups) if (!openTypes.has(t.name)) openTypes.set(t.name, !folded);
  const body = !c.artifacts.length ? [el("p", { className: "soft" }, "No artifacts yet.")]
    : !shown.length ? [el("p", { className: "soft" }, "None by this person.")]
    : groups.map(([t, ps]) => el("details", { className: "group", open: openTypes.get(t.name),
        ontoggle: e => openTypes.set(t.name, e.target.open) },
        el("summary", {}, view.cell("artifacts/" + t.name, ps.length, `${t.title || words(t.name)} (${ps.length})`, "span")),
        ...ps.map(p => entry(p, c, view))));
  if (target) {
    const id = target;
    setTimeout(() => {                                 // once the view holds the new section
      const found = $("artifact-" + id);
      if (found) { found.scrollIntoView({ block: "center" }); target = null; }
    });
  }
  return el("section", { className: "card artifacts", "aria-labelledby": "artifacts-title" },
    el("div", { className: "head" }, el("h2", { id: "artifacts-title" }, "Artifacts"), chooser(c, view)), ...body);
}

/** Show an artifact named elsewhere in the view (FR-007): open what hides it, scroll to it, mark it. */
function reveal(id, view) {
  const p = pieces.find(x => x.versions.some(a => a.artifact === id));
  if (!p) return;
  if (filter && !p.people.has(filter)) filter = "";
  openTypes.set(p.type, true);
  if (p.versions[0].artifact !== id) openHistories.add(p.first);
  view.changedAt.set("artifact/" + id, Date.now());
  target = id;
  view.redraw();
}

onArtifact(id => current && reveal(id, current));
