// Courses: starting one from a stored model, adding people, and choosing which course is shown
// (docs/lpmn-api.md §4 `course.start`, `course.enrol`).
import { $, collect, control, dialog, el, field } from "./dom.js";
import { call, explain, once, send, state } from "./gateway.js";
import { remember, words } from "./values.js";

/** A table with the provided attributes of each person; `rows` is called again when people change. */
function attributesTable(about, rows) {
  const attributes = Object.entries(about.members), kept = {}, box = el("div", { className: "scroll" });
  const draw = () => {
    if (!attributes.length) return;
    const people = rows();
    for (const p of people) kept[p.id] ||= attributes.map(([k, a]) => [k, control(a.schema, {}, undefined, words(k))]);
    box.replaceChildren(people.length ? el("table", {}, el("thead", {}, el("tr", {}, el("th", {}, "Person"), ...attributes.map(([k, a]) => el("th", {}, words(k) + (a.required ? "" : " (optional)"))))),
      el("tbody", {}, ...people.map(p => el("tr", {}, el("th", { scope: "row" }, p.name || p.id), ...kept[p.id].map(([k, c]) => { if (c.focus) c.focus.setAttribute("aria-label", `${words(k)} of ${p.id}`); return el("td", {}, c.node); }))))) : "");
  };
  return { node: box, draw, get: () => Object.fromEntries(rows().map(p => [p.id, collect(kept[p.id] || [])]).filter(([, v]) => v)) };
}

const parsePeople = text => text.split("\n").map(s => s.trim()).filter(Boolean).map(line => {
  const [id, ...name] = line.split(/\s+/);
  return { id, name: name.join(" ") };
});

/** What courses of a model version need: it never changes, so it is asked for once. */
export async function aboutModel({ name, version }) {
  const key = version + "/" + name;
  if (!state.models.has(key)) state.models.set(key, (await call(`models/${encodeURIComponent(name)}?version=${version}`)).start);
  return state.models.get(key);
}

/** Show each problem, by its path (docs/lpmn-api.md §4), at the field it belongs to; those without one above
    the buttons. `places` are pairs of a path, or the beginning of one, and a node. What was typed stays. */
function refuse(problems, places, note) {
  for (const old of document.querySelectorAll("#dialog .field-error")) old.remove();
  const rest = [];
  for (const [path, message] of Object.entries(problems).reverse()) {              // each goes before the one placed last
    const [, node] = places.find(([start]) => path === start || path.startsWith(start + ".")) || [];
    if (node) node.after(el("p", { className: "bad field-error", role: "alert" }, message));
    else rest.unshift(message);
  }
  throw new Error(rest.join("; ") || note);
}

/** The problems of a refused start or enrolment; one that has no path is about the message as a whole. */
const problemsOf = receipt => (receipt.details || {}).problems || { [receipt.code === "ALREADY_STARTED" ? "name" : ""]: explain(receipt) };

/** Start a course of a model version (the latest if none is given). */
export async function startDialog(chosen, version) {
  const models = await call("models");
  if (!models.length) return dialog("Start a course", [el("p", {}, "There is no model yet. Save one first.")], "OK", async () => {});
  const latest = models.find(m => m.name === chosen) || models[0];
  const versions = (await call("models/" + encodeURIComponent(latest.name))).versions.map(v => v.version).reverse();
  const model = { name: latest.name, version: versions.includes(version) ? version : latest.version };
  const a = await aboutModel(model);
  const pick = el("select", { id: "model", onchange: e => startDialog(e.target.value) }, ...models.map(m => el("option", { value: m.name, selected: m === latest }, m.title || words(m.name))));
  const pickVersion = el("select", { id: "version", onchange: e => startDialog(model.name, Number(e.target.value)) },
    ...versions.map(v => el("option", { value: v, selected: v === model.version }, v === latest.version ? `${v} (latest)` : String(v))));
  const choice = el("div", { className: "row" }, el("div", { className: "field" }, el("label", { htmlFor: "model" }, "Model"), pick),
    el("div", { className: "field" }, el("label", { htmlFor: "version" }, "Version"), pickVersion));
  if (!a) return dialog("Start a course", [choice, el("p", { className: "bad" }, "This engine cannot read this version any more.")], "OK", async () => {});
  const course = el("input", { id: "name", required: true, value: "course-" + (state.courses.length + 1) });
  const roles = Object.entries(a.roles).map(([r, { min, max }]) => [r, min, max, el("textarea", { id: "role-" + r, required: min > 0, placeholder: r === "LEARNER" ? "L1 Anna\nL2 Marco" : "", oninput: () => table.draw() })]);
  const all = () => [...new Map(roles.flatMap(([, , , area]) => parsePeople(area.value)).map(p => [p.id, p])).values()];
  const table = attributesTable(a, all);
  const extra = ["course", "inputs"].map(k => [k, Object.entries(a[k]).map(([n, f]) => [n, field(n, f.schema, f.required, {})])]);
  const [ownBox, inputBox] = extra.map(([k, parts]) => el("div", {}, parts.length > 0 && el("h3", {}, k === "course" ? "About the course" : "Inputs of " + words(a.process)), ...parts.map(([, p]) => p.node)));
  const nameField = el("div", { className: "field" }, el("label", { htmlFor: "name" }, "Name of this course"), course);
  const roleFields = roles.map(([r, min, max, area]) => [r, el("div", { className: "field" }, el("label", { htmlFor: area.id }, `${words(r)} (${max === min ? min : max === null ? (min ? `at least ${min}` : "any number") : `${min} to ${max}`})`), area)]);
  dialog("Start " + (a.title || words(a.process)), [
    choice, a.description && el("p", { className: "soft" }, a.description), nameField,
    el("p", { className: "soft" }, "Give each person on a line of their own: an id, then the name if you like. Only the id is sent to the engine; names stay in this browser."),
    ...roleFields.map(([, node]) => node), table.node, ownBox, inputBox,
  ], "Start", async () => {
    const name = course.value.trim(), [own, inputs] = extra.map(([, parts]) => collect(parts) || {});
    const places = [["name", nameField], ...roleFields.map(([r, node]) => ["people." + r, node]),
      ["members", table.node], ["course", ownBox], ["inputs", inputBox]];
    const note = "Not started: see the notes above.";
    if (!name) refuse({ name: "Give the course a name." }, places, note);
    const receipt = await send("course.start", { course: name, data: { model, people: Object.fromEntries(roles.map(([r, , , area]) => [r, parsePeople(area.value).map(p => p.id)]).filter(([, ps]) => ps.length)), members: table.get(), course: own, inputs } });
    if (receipt.status !== "ACCEPTED") refuse(problemsOf(receipt), places, note);
    remember(name, all());
    if (state.course !== name) state.selected = null;
    state.course = name;
  });
}

export function enrolDialog() {
  const who = el("input", { id: "person", placeholder: "L9 Anna", oninput: () => table.draw() });
  const role = el("select", { id: "role" }, ...Object.keys(state.about.roles).map(r => el("option", { value: r, selected: r === "LEARNER" }, words(r))));
  const one = () => parsePeople(who.value).slice(0, 1), table = attributesTable(state.about, one);
  const whoField = el("div", { className: "field" }, el("label", { htmlFor: "person" }, "Id, then the name"), who);
  const roleField = el("div", { className: "field" }, el("label", { htmlFor: "role" }, "Role"), role);
  dialog("Add a person", [whoField, roleField, table.node], "Add", async () => {
    const [p] = one();
    if (!p) throw new Error("Give an id.");
    const receipt = await send("course.enrol", { data: { person: p.id, roles: [role.value], attributes: table.get()[p.id] || {} } });
    if (receipt.status === "REFUSED") refuse(problemsOf(receipt), [["person", whoField], ["roles", roleField], ["attributes", table.node]], "Not added: see the notes above.");
    remember(state.course, [p]);
  });
}

/** Show another course: in the header and in the list below it. */
export function choose(course, control) {
  state.course = course;
  state.selected = null;
  return once(control, async () => {});                                        // `once` loads again
}

/** The courses with their model version and status; the shown one is marked. */
export function drawCourses() {
  if (!state.courses.length) return $("course-list").replaceChildren();
  $("course-list").replaceChildren(el("div", { className: "card" }, el("h3", {}, "Courses"),
    el("ul", { className: "courses" }, ...[...state.courses].reverse().map(c => el("li", {},
      el("button", { type: "button", "aria-pressed": String(c.course === state.course), onclick: e => choose(c.course, e.currentTarget) },
        el("strong", {}, c.course), " ", el("span", { className: "soft" }, `${words(c.model.name)} v${c.model.version}`), " ",
        el("span", { className: "tag " + c.status.toLowerCase() }, words(c.status))))))));
}
