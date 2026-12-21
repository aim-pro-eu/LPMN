// The status of a course (contracts/console-views.md *Status*): progress, mastery and variables, from
// `GET /courses/{course}` (docs/lpmn-api.md §2, *The state of a course*). It is read again after every
// event of the course and every 3 seconds while shown (research R7); what changed is highlighted.
import { $, el } from "./dom.js";
import { call, state, subscribe } from "./gateway.js";
import { person, show, time, words } from "./values.js";
import { artifactsPart, forgetArtifacts } from "./artifacts.js";

const EVERY = 3000, MARKED = 3000;
let timer = null, drawing = null, again = false;
let shownFor = null;                                  // the course whose values are in `lastShown`
const lastShown = new Map(), changedAt = new Map(), openRuns = new Set();

/** Overall percentage (FR-012b): COMPLETED rows over the rows that are not SKIPPED, rounded down. */
function percentage(course) {
  if (course.status === "COMPLETED") return 100;
  const counted = course.progress.filter(p => p.status !== "SKIPPED");
  return counted.length ? Math.floor(100 * counted.filter(p => p.status === "COMPLETED").length / counted.length) : 0;
}

/** A value cell, marked when its value differs from the one shown before for the same course. */
function cell(key, value, node, tag = "td") {
  const text = JSON.stringify(value);
  if (lastShown.has(key) && lastShown.get(key) !== text) changedAt.set(key, Date.now());
  lastShown.set(key, text);
  const marked = Date.now() - (changedAt.get(key) || 0) < MARKED;
  return el(tag, { className: marked ? "changed" : "" }, node === undefined ? show(value) : node);
}

function summary(c) {
  const done = percentage(c);
  const status = c.status === "FAILED" && c.error ? `Failed: ${c.error.join(": ")}` : words(c.status);
  return el("section", { className: "card summary", "aria-label": "Summary" },
    el("div", { className: "big" }, el("strong", {}, `${done}%`), el("span", { className: "soft" }, " done")),
    el("div", { className: "bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(done), "aria-label": "Done" },
      el("span", { style: `width: ${done}%` })),
    el("dl", {},
      el("dt", {}, "Status"), cell("status", status, status, "dd"),
      el("dt", {}, "Model"), el("dd", {}, `${words(c.model)}, version ${c.version}`),
      el("dt", {}, "Clock"), el("dd", {}, time(c.now)),
      el("dt", {}, "Next deadline"), el("dd", {}, c.nextWakeup ? time(c.nextWakeup) : "none")));
}

function progressPart(c) {
  const runs = r => {
    const parts = r.started > 1 ? [`${r.completed} of ${r.started} done`] : [];
    for (const [k, label] of [["timedOut", "timed out"], ["failed", "failed"], ["cancelled", "cancelled"]])
      if (r[k]) parts.push(`${r[k]} ${label}`);
    return parts.join(", ");
  };
  return el("section", { className: "card", "aria-labelledby": "progress-title" }, el("h2", { id: "progress-title" }, "Progress"),
    el("table", { className: "progress" },
      el("thead", {}, el("tr", {}, ...["Activity", "Status", "Runs"].map(h => el("th", { scope: "col" }, h)))),
      el("tbody", {}, ...c.progress.map(p => el("tr", { className: p.status.toLowerCase() },
        el("th", { scope: "row", style: `padding-left: ${0.6 + 1.4 * p.depth}rem` }, p.title || words(p.activity),
          p.depth ? el("span", { className: "soft" }, ` · ${words(p.process)}`) : ""),
        cell("progress/" + p.activity, p.status, el("span", { className: "tag " + p.status.toLowerCase() }, words(p.status))),
        cell("runs/" + p.activity, p.runs, runs(p.runs)))))));
}

function learners(c) {
  const ids = [...new Set(Object.values(c.people).flat())];
  const roles = id => Object.keys(c.people).filter(r => c.people[r].includes(id)).map(words).join(", ");
  const attributes = [...new Set(ids.flatMap(id => Object.keys(c.state.members[id] || {})))].filter(k => k !== "mastery");
  const mastery = (id, name) => {
    const v = ((c.state.members[id] || {}).mastery || {})[name];
    return cell(`mastery/${id}/${name}`, v ?? null, v === undefined ? "" :
      el("span", { className: "mastery" }, el("meter", { min: "0", max: "1", value: String(v), "aria-label": `${words(name)} of ${id}` }), ` ${v.toFixed(2)}`));
  };
  if (!ids.length) return el("section", { className: "card" }, el("h2", {}, "People"), el("p", { className: "soft" }, "Nobody yet."));
  return el("section", { className: "card", "aria-labelledby": "people-title" }, el("h2", { id: "people-title" }, "People"),
    el("div", { className: "scroll", id: "people-scroll" }, el("table", { className: "people" },
      el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Person"), el("th", { scope: "col" }, "Role"),
        ...c.competences.map(k => el("th", { scope: "col", title: k.name }, k.title || words(k.name))),
        ...attributes.map(k => el("th", { scope: "col" }, words(k))))),
      el("tbody", {}, ...ids.map(id => el("tr", {}, el("th", { scope: "row" }, person(id)), el("td", {}, roles(id)),
        ...c.competences.map(k => mastery(id, k.name)),
        ...attributes.map(k => cell(`member/${id}/${k}`, (c.state.members[id] || {})[k] ?? null))))))));
}

function variables(c) {
  const rows = [...Object.entries(c.state.course).map(([k, v]) => ["course/" + k, words(k), v]),
                ...Object.entries(c.outputs).map(([k, v]) => ["output/" + k, `${words(k)} (output)`, v])];
  return el("section", { className: "card", "aria-labelledby": "variables-title" }, el("h2", { id: "variables-title" }, "Course variables"),
    rows.length ? el("table", { className: "pairs" }, el("tbody", {}, ...rows.map(([key, name, v]) => el("tr", {}, el("th", { scope: "row" }, name), cell(key, v)))))
                : el("p", { className: "soft" }, "This course has none."));
}

function processRuns(c) {
  if (!c.runs.length) return "";
  const pairs = (key, values) => Object.keys(values).length
    ? el("table", { className: "pairs" }, el("tbody", {}, ...Object.entries(values).map(([k, v]) => el("tr", {}, el("th", { scope: "row" }, words(k)), cell(`${key}/${k}`, v)))))
    : el("p", { className: "soft" }, "none");
  return el("section", { className: "card", "aria-labelledby": "runs-title" }, el("h2", { id: "runs-title" }, "Running processes"),
    ...c.runs.map(r => {
      const who = r.member ? person(r.member) : r.group ? show(r.group) : "";
      return el("details", { className: "run", open: openRuns.has(r.calledBy), ontoggle: e => e.target.open ? openRuns.add(r.calledBy) : openRuns.delete(r.calledBy) },
        el("summary", {}, el("strong", {}, words(r.process)), ` called by ${r.calledBy}`, who ? ` for ${who}` : ""),
        el("h3", {}, "Inputs"), pairs(`run/${r.calledBy}/in`, r.inputs), el("h3", {}, "Outputs"), pairs(`run/${r.calledBy}/out`, r.outputs));
    }));
}

async function draw() {
  const view = $("view-status");
  if (!state.course) return view.replaceChildren(el("p", { className: "soft" }, "No course yet. Start one to see its status here."));
  let c;
  try {
    c = await call("courses/" + encodeURIComponent(state.course));
  } catch (e) {
    if (e.status === 403) return view.replaceChildren(el("p", { className: "bad" }, "This console may not read the state of courses: its adapter needs `observes: [facts]`."));
    throw e;                                                                  // `follow` shows when it is offline
  }
  if (c.course !== state.course) return;                                      // another course was chosen meanwhile
  if (shownFor !== c.course) { lastShown.clear(); changedAt.clear(); openRuns.clear(); forgetArtifacts(); shownFor = c.course; }
  state.facts = c;
  const scroll = $("people-scroll"), left = scroll ? scroll.scrollLeft : 0;
  view.replaceChildren(el("h2", { className: "sr-only" }, `Status of ${c.course}`), summary(c), progressPart(c), learners(c), variables(c),
    artifactsPart(c, { cell, changedAt, redraw }), processRuns(c));
  if ($("people-scroll")) $("people-scroll").scrollLeft = left;
}

/** Draw now; a request made while drawing is served once the drawing ends. */
function redraw() {
  if (drawing) { again = true; return drawing; }
  drawing = draw().catch(() => {}).finally(() => { drawing = null; if (again) { again = false; redraw(); } });
  return drawing;
}

/** The view is shown (`on`) or hidden: the timer runs only while it is shown. */
export function showStatus(on) {
  clearInterval(timer);
  timer = on ? setInterval(redraw, EVERY) : null;
  if (on) redraw();
}

subscribe(e => { if (timer && e.course === state.course) redraw(); });

/** After the page has loaded again: draw at once if another course is now chosen. */
export function courseChosen() { if (timer && state.course !== shownFor) redraw(); }
