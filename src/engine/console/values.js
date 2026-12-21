// LPMN values, written for people. Values come as the API encodes them (lpmn_engine/api.py `encode`):
// a person, group or artifact as its id, a time as ISO 8601, a duration in seconds ("5400s"), a model
// element as "@name", a set as a list. Names of people are kept in this browser only.
import { el } from "./dom.js";
import { state } from "./gateway.js";

export const words = s => { const t = s.replace(/([a-z0-9])([A-Z])/g, "$1 $2").replace(/_/g, " ").toLowerCase(); return t[0].toUpperCase() + t.slice(1); };
export const time = iso => new Date(iso).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** The names typed for the people of a course, by id: data-model.md BrowserState.names. */
export const names = course => JSON.parse(localStorage.getItem("names:" + course) || "{}");
export const remember = (course, people) => localStorage.setItem("names:" + course,
  JSON.stringify({ ...names(course), ...Object.fromEntries(people.filter(p => p.name).map(p => [p.id, p.name])) }));
export const person = id => names(state.course)[id] ? `${names(state.course)[id]} (${id})` : id;

export const groupName = id => {
  const g = state.facts && state.facts.state.groups[id];
  return g ? `${g.label || id}: ${g.members.map(person).join(", ")}` : id;
};

const MOMENT = /^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d)$/, SECONDS = /^-?\d+(\.\d+)?s$/;

/** "5400s" → "1 h 30 min". */
function duration(text) {
  let s = Math.abs(Number(text.slice(0, -1)));
  const parts = [[86400, "d"], [3600, "h"], [60, "min"]].map(([n, unit]) => { const k = Math.floor(s / n); s -= k * n; return k ? `${k} ${unit}` : ""; });
  const out = [...parts, s ? `${Math.round(s)} s` : ""].filter(Boolean).join(" ") || "0 s";
  return text.startsWith("-") ? "minus " + out : out;
}

/** What to do when an artifact id is chosen: set by `artifacts.js`, which imports this module (research R6). */
let artifactChosen = null;
export const onArtifact = fn => { artifactChosen = fn; };

let listed = null, artifactIds = new Set();
const isArtifact = v => {
  const list = state.facts && state.facts.artifacts;
  if (list && list !== listed) { listed = list; artifactIds = new Set(list.map(a => a.artifact)); }
  return !!list && artifactIds.has(v);
};

const isPerson = v => Object.values(state.facts ? state.facts.people : {}).flat().includes(v);
const LONG = 6;                                                               // longer sets are folded

/** A value as text, or as a folded element when it is long. */
export function show(v) {
  if (v === null || v === undefined) return "–";
  if (v === true) return "yes";
  if (v === false) return "no";
  if (typeof v === "string") {
    if (MOMENT.test(v)) return time(v);
    if (SECONDS.test(v)) return duration(v);
    if (v.startsWith("@")) return words(v.slice(1));
    if (isPerson(v)) return person(v);
    if (state.facts && state.facts.state.groups[v]) return groupName(v);
    if (isArtifact(v)) return el("button", { type: "button", className: "link", onclick: () => artifactChosen && artifactChosen(v) }, v);
    return v;
  }
  if (Array.isArray(v)) {
    if (!v.length) return "–";
    const shown = v.map(x => { const s = show(x); return typeof s === "string" || s.tagName === "BUTTON" ? s : JSON.stringify(x); });
    const all = shown.every(s => typeof s === "string") ? shown.join(", ") : el("span", {}, ...shown.flatMap((s, i) => i ? [", ", s] : [s]));
    if (v.length < LONG) return all;
    return el("details", {}, el("summary", {}, `${v.length} items`), all);
  }
  if (typeof v === "object") {
    const text = JSON.stringify(v);
    return text.length < 80 ? text : el("details", {}, el("summary", {}, `${Object.keys(v).length} fields`), el("pre", {}, JSON.stringify(v, null, 2)));
  }
  return String(v);
}
