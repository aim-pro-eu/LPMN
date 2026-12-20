// Courses: starting one from a stored model, adding people, and choosing which course is shown
// (docs/lpmn-api.md §4 `course.start`, `course.enrol`).
import { collect, control, dialog, el, field } from "./dom.js";
import { call, explain, send, state } from "./gateway.js";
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

export async function startDialog(chosen) {
  const models = await call("models");
  if (!models.length) return dialog("Start a course", [el("p", {}, "There is no model yet. Save one first.")], "OK", async () => {});
  const model = models.find(m => m.name === chosen) || models[0], a = await aboutModel(model);
  const pick = el("select", { id: "model", onchange: e => startDialog(e.target.value) }, ...models.map(m => el("option", { value: m.name, selected: m === model }, `${m.title || words(m.name)} (version ${m.version})`)));
  const choice = el("div", { className: "field" }, el("label", { htmlFor: "model" }, "Model"), pick);
  if (!a) return dialog("Start a course", [choice, el("p", { className: "bad" }, "This engine cannot read this model any more.")], "OK", async () => {});
  const course = el("input", { id: "name", value: "course-" + (state.courses.length + 1) });
  const roles = Object.entries(a.roles).map(([r, { min, max }]) => [r, min, max, el("textarea", { id: "role-" + r, placeholder: r === "LEARNER" ? "L1 Anna\nL2 Marco" : "", oninput: () => table.draw() })]);
  const all = () => [...new Map(roles.flatMap(([, , , area]) => parsePeople(area.value)).map(p => [p.id, p])).values()];
  const table = attributesTable(a, all);
  const extra = ["course", "inputs"].map(k => [k, Object.entries(a[k]).map(([n, f]) => [n, field(n, f.schema, f.required, {})])]);
  dialog("Start " + (a.title || words(a.process)), [
    choice, a.description && el("p", { className: "soft" }, a.description),
    el("div", { className: "field" }, el("label", { htmlFor: "name" }, "Name of this course"), course),
    el("p", { className: "soft" }, "Give each person on a line of their own: an id, then the name if you like. Only the id is sent to the engine; names stay in this browser."),
    ...roles.map(([r, min, max, area]) => el("div", { className: "field" }, el("label", { htmlFor: area.id }, `${words(r)} (${max === min ? min : max === null ? (min ? `at least ${min}` : "any number") : `${min} to ${max}`})`), area)),
    table.node, ...extra.flatMap(([, parts]) => parts.map(([, p]) => p.node)),
  ], "Start", async () => {
    const name = course.value.trim(), [own, inputs] = extra.map(([, parts]) => collect(parts) || {});
    const receipt = await send("course.start", { course: name, data: { model: { name: model.name, version: model.version }, people: Object.fromEntries(roles.map(([r, , , area]) => [r, parsePeople(area.value).map(p => p.id)]).filter(([, ps]) => ps.length)), members: table.get(), course: own, inputs } });
    if (receipt.status !== "ACCEPTED") throw new Error(explain(receipt));
    remember(name, all());
    if (state.course !== name) state.selected = null;
    state.course = name;
  });
}

export function enrolDialog() {
  const who = el("input", { id: "person", placeholder: "L9 Anna", oninput: () => table.draw() });
  const role = el("select", { id: "role" }, ...Object.keys(state.about.roles).map(r => el("option", { value: r, selected: r === "LEARNER" }, words(r))));
  const one = () => parsePeople(who.value).slice(0, 1), table = attributesTable(state.about, one);
  dialog("Add a person", [el("div", { className: "field" }, el("label", { htmlFor: "person" }, "Id, then the name"), who),
    el("div", { className: "field" }, el("label", { htmlFor: "role" }, "Role"), role), table.node], "Add", async () => {
    const [p] = one();
    if (!p) throw new Error("Give an id.");
    const receipt = await send("course.enrol", { data: { person: p.id, roles: [role.value], attributes: table.get()[p.id] || {} } });
    if (receipt.status === "REFUSED") throw new Error(explain(receipt));
    remember(state.course, [p]);
  });
}
