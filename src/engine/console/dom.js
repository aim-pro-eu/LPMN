// Building the page: elements, and form controls made from the JSON Schema of work items and of
// what a course needs to start. Text always goes in as text, never as HTML: it may come from a learner.
import { once, state } from "./gateway.js";
import { groupName, person, show, words } from "./values.js";

export const $ = id => document.getElementById(id);

/** An element. Text always goes in as text, never as HTML: it may come from a learner. */
export function el(tag, props = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.filter(c => c !== null && c !== undefined && c !== false));
  return e;
}

/**
 * A control for a JSON Schema: { node, get }. `get` gives undefined when nothing was filled in.
 * `item` tells which people, groups and artifacts an id may name.
 */
export function control(schema, item, value, label) {
  const types = [].concat(schema.type), kind = types.find(t => t !== "null"), ref = schema["x-lpmn-type"];
  const single = (node, get) => ({ node, get, focus: node });
  if (kind === "object" && schema.properties) return objectControl(schema, item, value);
  if (kind === "array" && schema.items.type === "object") return listControl(schema.items, item, value);
  if (kind === "array" && schema.items["x-lpmn-type"]) {
    const boxes = options(schema.items["x-lpmn-type"], item).map(([id, text]) =>
      [id, el("input", { type: "checkbox", checked: (value || []).includes(id) }), text]);
    const node = el("div", { className: "ticks", role: "group", "aria-label": label }, ...boxes.map(([, box, text]) => el("label", {}, box, text)),
      !boxes.length && el("span", { className: "soft" }, "Nothing to choose from"));
    return { node, get: () => boxes.filter(([, box]) => box.checked).map(([id]) => id), empty: v => !v.length };
  }
  if (kind === "array") {
    const area = el("textarea", { value: (value || []).join("\n"), placeholder: "One per line" });
    const one = text => ["integer", "number"].includes(schema.items.type) ? Number(text) : text;
    return { ...single(area, () => area.value.split("\n").map(s => s.trim()).filter(Boolean).map(one)), empty: v => !v.length };
  }
  if (kind === "boolean" || schema.enum || ref) {
    const all = kind === "boolean" ? [["true", "Yes"], ["false", "No"]] : schema.enum ? schema.enum.filter(o => o !== null).map(o => [o, o]) : options(ref, item);
    const select = el("select", {}, el("option", { value: "" }, all.length ? "Choose…" : "Nothing to choose from"),
      ...all.map(([v, text]) => el("option", { value: v }, text)));
    select.value = value === undefined || value === null ? "" : String(value);
    return single(select, () => select.value === "" ? undefined : kind === "boolean" ? select.value === "true" : select.value);
  }
  if (kind === "object") {
    const area = el("textarea", { value: value ? JSON.stringify(value, null, 2) : "", placeholder: "JSON", spellcheck: false });
    return single(area, () => area.value.trim() ? JSON.parse(area.value) : undefined);
  }
  const number = kind === "integer" || kind === "number", moment = schema.format === "date-time";
  const input = el("input", { type: number ? "number" : moment ? "datetime-local" : schema.format === "uri" ? "url" : "text" });
  if (number) input.step = kind === "integer" ? "1" : "any";
  if (schema.pattern) input.placeholder = "for example 45min, 2h or 7d";
  if (value !== undefined && value !== null && !moment) input.value = value;
  return single(input, () => {
    if (input.validity.badInput) throw new Error(`${label}: this is not a number`);
    return input.value.trim() === "" ? undefined : number ? Number(input.value) : moment ? new Date(input.value).toISOString() : input.value.trim();
  });
}

function options(ref, item) {
  if (ref === "Human") {
    const people = item.performers ? Object.values(item.performers).flat() : [];
    const all = state.facts ? Object.values(state.facts.people).flat() : people;
    return [...new Set([...people, ...all])].map(p => [p, person(p)]);
  }
  if (ref === "Group") return Object.keys(state.facts ? state.facts.state.groups : {}).map(g => [g, groupName(g)]);
  return (item.uses || []).filter(a => a.artifact && (ref === "Artifact" || a.type === ref))
    .map(a => [a.artifact, `${a.artifact} by ${a.authors.map(person).join(", ") || "nobody"}`]);
}

let fields = 0;
export function field(name, schema, required, item, value) {
  const label = name === "content" && schema.format === "uri" ? "Link to the file" : words(name);
  const c = control(schema, item, value, label), id = "f" + ++fields;
  const note = required ? "" : " (optional)";
  if (c.compound) return { ...c, required, node: el("fieldset", {}, el("legend", {}, label + note), c.node) };
  if (c.focus) c.focus.id = id;
  return { ...c, required, node: el("div", { className: "field" }, c.focus ? el("label", { htmlFor: id }, label + note) : el("span", { className: "label" }, label + note), c.node) };
}

function objectControl(schema, item, value) {
  const parts = Object.entries(schema.properties).map(([k, s]) =>
    [k, field(k, s, schema.required.includes(k), item, (value || {})[k])]);
  return { compound: true, node: el("div", {}, ...parts.map(([, p]) => p.node)), get: () => collect(parts) };
}

/** The filled-in parts; undefined when there are none. An empty list counts as not filled in,
    unless the work is being finished (`final`): then a required list that is empty means "none". */
export function collect(parts, final = false) {
  const out = {};
  for (const [k, p] of parts) {
    const v = p.get();
    if (v !== undefined && !(p.empty && p.empty(v) && !(final && p.required))) out[k] = v;
  }
  return Object.keys(out).length ? out : undefined;
}

/** New groups: everyone is put in one. Other lists of objects: add and remove. */
function listControl(schema, item, value) {
  const isGroup = schema.properties && schema.properties.members && schema.properties.label;
  if (isGroup) return groupsControl(schema, item, value);
  const rows = [], box = el("div");
  const add = v => {
    const c = control(schema, item, v, ""), row = { c };
    row.node = el("fieldset", {}, c.node, el("button", { type: "button", onclick: () => { rows.splice(rows.indexOf(row), 1); row.node.remove(); } }, "Remove"));
    rows.push(row);
    box.append(row.node);
  };
  (value || []).forEach(add);
  return { compound: true, node: el("div", {}, box, el("button", { type: "button", onclick: () => add() }, "Add one")),
           get: () => rows.map(r => r.c.get() || {}), empty: v => !v.length };
}

function groupsControl(schema, item, value) {
  const done = new Set(item.completeBy), all = [...new Set(Object.values(item.performers).flat())];
  let people = all.filter(p => !done.has(p));
  if (!people.length) people = options("Human", item).map(([id]) => id).filter(p => !done.has(p));
  const extra = Object.entries(schema.properties).filter(([k]) => k !== "label" && k !== "members");
  const body = el("tbody"), details = el("div"), count = el("input", { type: "number", min: 1, max: people.length, value: (value || []).length || Math.max(1, Math.round(people.length / 3)) });
  let groups = [], selects = [];
  const letter = i => i < 26 ? String.fromCharCode(65 + i) : String(i + 1);
  const facts = Object.keys((state.about || { members: {} }).members).filter(k => state.facts && people.some(p => (state.facts.state.members[p] || {})[k] !== undefined));
  const draw = (first = false, again = false) => {
    const before = again ? {} : Object.fromEntries(selects.map(([p, s]) => [p, s.value])), n = Math.min(Math.max(1, Number(count.value) || 1), people.length || 1);
    groups = Array.from({ length: n }, (_, i) => {
      const old = (value || [])[i] || {}, label = groups[i] ? groups[i].label : el("input", { value: old.label || "Group " + letter(i), "aria-label": "Name of group " + letter(i) });
      return { label, old, parts: [] };
    });
    const labels = groups.map(g => g.label.value);
    selects = people.map((p, i) => {
      const s = el("select", { "aria-label": "Group of " + person(p) }, el("option", { value: "" }, "No group"), ...labels.map((l, k) => el("option", { value: String(k) }, l)));
      const saved = first && value ? value.findIndex(g => g.members.includes(p)) : -1;
      s.value = first && value ? (saved < 0 ? "" : String(saved)) : p in before && Number(before[p]) < n ? before[p] : String(i % n);
      return [p, s];
    });
    body.replaceChildren(...selects.map(([p, s]) => el("tr", {}, el("th", { scope: "row" }, person(p)), ...facts.map(k => el("td", {}, show(state.facts.state.members[p][k]))), el("td", {}, s))));
    details.replaceChildren(...groups.map(g => {
      g.parts = extra.map(([k, sub]) => {
        if (sub["x-lpmn-type"] !== "Group") return [k, field(k, sub, false, item, g.old[k])];
        const other = el("select", {}, el("option", { value: "" }, "Choose…"), ...labels.filter(l => l !== g.label.value).map(l => el("option", { value: l }, l)));
        return [k, { node: el("div", { className: "field" }, el("label", {}, words(k) + " (optional) ", other)), get: () => other.value || undefined }];
      });
      const isLink = ([k]) => schema.properties[k]["x-lpmn-type"] === "Group", rest = g.parts.filter(p => !isLink(p));
      return el("div", { className: "field" }, el("span", { className: "label" }, "Name"), g.label, ...g.parts.filter(isLink).map(([, p]) => p.node),
        rest.length > 0 && el("details", {}, el("summary", {}, "More about this group"), ...rest.map(([, p]) => p.node)));
    }));
    groups.forEach(g => g.label.addEventListener("change", () => draw()));
  };
  draw(true);
  count.addEventListener("change", () => draw(false, true));
  return {
    compound: true, empty: v => !v.length,
    node: el("div", {}, el("div", { className: "field" }, el("label", {}, "Number of groups ", count)),
      el("div", { className: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", {}, "Person"), ...facts.map(k => el("th", {}, words(k))), el("th", {}, "Group"))), body)), details),
    get: () => groups.map((g, i) => ({ label: g.label.value.trim(), members: selects.filter(([, s]) => s.value === String(i)).map(([p]) => p), ...(collect(g.parts) || {}) })).filter(g => g.members.length),
  };
}

export function dialog(title, content, label, action) {
  const error = el("p", { className: "bad", role: "alert" }), d = $("dialog");
  const ok = el("button", { type: "submit", className: "main" }, label);
  d.replaceChildren(el("h2", {}, title), el("form", { noValidate: true, onsubmit: e => {
    e.preventDefault();
    error.textContent = "";
    once(ok, async () => { try { await action(); d.close(); } catch (x) { error.textContent = x.message; } });
  } }, ...content, error, el("div", { className: "actions" }, ok, el("button", { type: "button", onclick: () => d.close() }, "Cancel"))));
  if (!d.open) d.showModal();
}
