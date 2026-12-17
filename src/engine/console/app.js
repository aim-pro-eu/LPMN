"use strict";
// The trainer console: an adapter of the LPMN gateway (docs/lpmn-api.md) that runs in the browser.
// It knows nothing of any model. Forms come from the JSON Schema in each work item.
// Names of people are kept in this browser only; the gateway knows them by id.

const $ = id => document.getElementById(id);

/** An element. Text always goes in as text, never as HTML: it may come from a learner. */
function el(tag, props = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.filter(c => c !== null && c !== undefined && c !== false));
  return e;
}

// ------------------------------------------------------------------------------------ the gateway

const given = new URLSearchParams(location.hash.slice(1)).get("token");
if (given) {
  sessionStorage.setItem("token", given);
  history.replaceState(null, "", location.pathname);
}

async function call(path, body) {
  const r = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { Authorization: "Bearer " + (sessionStorage.getItem("token") || "") },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json();
  if (!r.ok) throw Object.assign(new Error(data.error || r.statusText), { status: r.status });
  return data;
}

/** Send a command. It keeps its id when it is sent again, so it cannot count twice. */
async function send(type, rest) {
  const command = { id: crypto.randomUUID(), type, course: state.course, occurredAt: state.now, ...rest };
  if (type.startsWith("course.")) delete command.occurredAt;
  for (let tries = 0; ; tries++) {
    try {
      const receipt = await call("commands", command);
      if (receipt.status === "HELD") {
        state.held.add(command.id);
        say("Kept, and applied as soon as possible: " + receipt.message);
      }
      return receipt;
    } catch (e) {
      if (tries === 3 || (e.status && e.status !== 503)) throw e;
      await new Promise(done => setTimeout(done, 500 * 2 ** tries));
    }
  }
}

// ------------------------------------------------------------------------------------------ state

const state = { course: null, courses: [], items: [], facts: null, about: null, models: new Map(), now: null, seq: 0,
                selected: null, held: new Set(), known: new Map(), forms: new Map() };

const names = course => JSON.parse(localStorage.getItem("names:" + course) || "{}");
const person = id => names(state.course)[id] ? `${names(state.course)[id]} (${id})` : id;
const words = s => { const t = s.replace(/([a-z0-9])([A-Z])/g, "$1 $2").replace(/_/g, " ").toLowerCase(); return t[0].toUpperCase() + t.slice(1); };
const titleOf = item => item.title || words(item.activity);
const groupName = id => {
  const g = state.facts && state.facts.state.groups[id];
  return g ? `${g.label || id}: ${g.members.map(person).join(", ")}` : id;
};
const time = iso => new Date(iso).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function forWhom(item) {
  if (item.member) return person(item.member);
  if (item.group) return groupName(item.group);
  const people = [...new Set(Object.values(item.performers).flat())];
  return people.length > 3 ? `${people.length} people` : people.map(person).join(", ") || (item.agents || []).join(", ") || item.service || "";
}

function due(item) {
  if (!item.dueAt) return null;
  const minutes = Math.round((new Date(item.dueAt) - new Date(state.now)) / 60000);
  return el("span", { className: minutes < 5 ? "warn" : "" }, `due ${time(item.dueAt)}` + (minutes < 120 ? ` (${Math.max(minutes, 0)} min)` : ""));
}

function say(text, bad = false) {
  const p = el("p", { className: bad ? "bad" : "" }, text);
  $("log").append(p);
  while ($("log").childElementCount > 3) $("log").firstChild.remove();
  setTimeout(() => p.remove(), bad ? 12000 : 5000);
}

// ------------------------------------------------------------------------------------------ forms

/**
 * A control for a JSON Schema: { node, get }. `get` gives undefined when nothing was filled in.
 * `item` tells which people, groups and artifacts an id may name.
 */
function control(schema, item, value, label) {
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
function field(name, schema, required, item, value) {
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
function collect(parts, final = false) {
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

// --------------------------------------------------------------------------------------- the list

function drawList() {
  const items = state.items.filter(i => i.course === state.course), byActivity = new Map();
  for (const i of items) byActivity.set(i.activity, [...(byActivity.get(i.activity) || []), i]);
  const status = (state.courses.find(c => c.course === state.course) || {}).status;
  const cards = [...byActivity.values()].map(same => {
    const quick = same.filter(isQuick);
    return el("div", { className: "card" },
      el("div", { className: "head" }, el("h3", {}, titleOf(same[0])),
        quick.length > 1 && el("button", { onclick: e => once(e.target, async () => { for (const i of quick) await finish(i, i.completeBy[0], {}); }) }, `All ${quick.length} done`)),
      ...same.map(i => el("div", { className: "row" },
        el("button", { "aria-pressed": String(i.id === state.selected), onclick: () => select(i.id), "data-work": i.id },
          forWhom(i) || titleOf(i), el("div", { className: "soft" }, i.attempt > 1 ? `attempt ${i.attempt} ` : "", due(i))),
        isQuick(i) && el("button", { "aria-label": `${titleOf(i)}, ${forWhom(i)}: done`, onclick: e => once(e.target, () => finish(i, i.completeBy[0], {})) }, "Done"))));
  });
  if (!cards.length) {
    const next = state.wakeup && status === "RUNNING" ? ` Something happens by itself at ${time(state.wakeup)}.` : "";
    cards.push(el("div", { className: "card" }, !state.course ? "No course yet. Start one to see its work here."
      : status === "RUNNING" ? "Nothing to do now." + next : `The course has ${status === "COMPLETED" ? "ended" : "failed"}.`));
  }
  const focus = document.activeElement && document.activeElement.dataset.work;
  $("list").replaceChildren(...cards);
  if (focus) { const b = [...$("list").querySelectorAll("[data-work]")].find(x => x.dataset.work === focus); if (b) b.focus(); }
}

const isQuick = i => i.kind === "PERFORM" && !Object.keys(i.accepts).length && i.completeBy.length === 1;

/** Run it with the button off, so that a double click is one action. */
async function once(button, action) {
  button.disabled = true;
  try { await action(); } catch (e) { say(e.message, true); } finally { button.disabled = false; }
  await refresh();
}

function explain(receipt) {
  const d = receipt.details || {};
  if (receipt.code === "INCOMPLETE") return "Still missing: " + d.missing.map(words).join(", ");
  if (receipt.code === "CLOSED") return "Too late: this work has ended" + (d.reason === "TIMED_OUT" ? ", its time was over." : ".");
  return receipt.message;
}

async function finish(item, by, outputs, type = "work.complete") {
  const receipt = await send(type, { course: item.course, work: { id: item.id }, ...(by ? { actor: { id: by } } : {}), data: type === "work.fail" ? outputs : { outputs } });
  if (receipt.status === "REFUSED") throw new Error(`${titleOf(item)}: ${explain(receipt)}`);
  if (receipt.status === "ACCEPTED" && type === "work.contribute") say(`${titleOf(item)}, ${forWhom(item)}: saved`);
}

// ------------------------------------------------------------------------------------- the detail

function select(id) {
  state.selected = id;
  drawList();
  drawDetail();
  if (matchMedia("(max-width: 760px)").matches) $("detail").scrollIntoView();
}

const link = uri => /^https?:\/\//i.test(uri) ? el("a", { href: uri, target: "_blank", rel: "noopener noreferrer" }, uri) : uri;
const show = v => v === null || v === undefined ? "–" : v === true ? "yes" : v === false ? "no" : Array.isArray(v) ? v.map(show).join(", ") || "–"
  : typeof v === "object" ? JSON.stringify(v) : typeof v === "string" && Object.values(state.facts ? state.facts.people : {}).flat().includes(v) ? person(v) : String(v);

const selected = () => state.items.find(i => i.id === state.selected && i.course === state.course);

function drawDetail() {
  const item = selected();
  state.drawn = JSON.stringify(item);
  if (!item) return $("detail").replaceChildren(state.items.length ? el("p", { className: "soft" }, "Choose some work from the list.") : "");
  const key = item.course + "/" + item.id, kept = state.forms.get(key);
  if (kept && kept.made === state.drawn) return $("detail").replaceChildren(kept.node);   // with what was filled in
  const actors = [...new Set([...(item.completeBy || []), ...(item.contributeBy || [])])]
    .sort((a, b) => (item.doneBy || []).includes(a) - (item.doneBy || []).includes(b));   // who is still to finish comes first
  const who = el("select", { id: "who" }, ...actors.map(p => el("option", { value: p }, person(p))));
  const parts = Object.entries(item.accepts).map(([k, a]) => [k, field(k, a.schema, a.required, item, (item.outputs || {})[k])]);
  const error = el("p", { className: "bad", role: "alert" });
  const act = type => e => once(e.target, async () => {
    error.textContent = "";
    try {
      const outputs = type === "work.fail" ? { code: "REPORTED_BY_TRAINER" } : collect(parts, type === "work.complete") || {};
      await finish(item, actors.length ? who.value : null, outputs, type);
    } catch (x) { error.textContent = x.message; }
  });
  const choice = item.kind === "CHOOSE";
  const people = Object.entries(item.performers).filter(([, ps]) => ps.length).flatMap(([r, ps]) => [el("dt", {}, words(r)), el("dd", {}, ps.map(person).join(", "))]);
  const uses = item.uses.map(a => a.artifact ? el("details", {}, el("summary", {}, `${words(a.type)} by ${a.authors.map(person).join(", ") || "nobody"}`),
    el("dl", {}, ...Object.entries(a.attributes).flatMap(([k, v]) => [el("dt", {}, words(k)), el("dd", {}, show(v))]),
      ...(a.content ? [el("dt", {}, "File"), el("dd", {}, link(a.content))] : []))) : el("div", {}, show(a)));
  const node = el("div", { className: "card" },
    el("h2", {}, titleOf(item)),
    el("p", { className: "soft" }, forWhom(item), item.attempt > 1 ? ` · attempt ${item.attempt}` : "", item.dueAt ? " · " : "", due(item)),
    item.description && el("p", {}, item.description),
    people.length > 0 && !choice && el("dl", {}, ...people),
    (item.resources || []).length > 0 && el("div", { className: "field" }, el("span", { className: "label" }, "Resources"), ...item.resources.map(r => el("div", {}, r.title || words(r.name), r.uri ? " – " : "", r.uri ? link(r.uri) : ""))),
    uses.length > 0 && el("div", { className: "field" }, el("span", { className: "label" }, "Material"), ...uses),
    item.input && el("details", {}, el("summary", {}, "Input"), el("pre", {}, JSON.stringify(item.input, null, 2))),
    (item.doneBy || []).length > 0 && el("p", {}, "Already done: " + item.doneBy.map(person).join(", ")),
    el("form", { onsubmit: e => e.preventDefault(), noValidate: true },
      actors.length > 0 && el("div", { className: "field" }, el("label", { htmlFor: "who" }, choice ? "Who chooses" : "Recorded for"), who),
      ...parts.map(([, p]) => p.node), error,
      el("div", { className: "actions" },
        el("button", { type: "submit", className: "main", onclick: act("work.complete") }, choice ? "Choose" : "Done"),
        ["PERFORM", "AGENT"].includes(item.kind) && parts.length > 0 && el("button", { type: "button", onclick: act("work.contribute") }, "Save, not done yet"),
        ["AGENT", "SERVICE", "GENERATE"].includes(item.kind) && el("button", { type: "button", onclick: act("work.fail") }, "It cannot be done"))));
  state.forms.set(key, { made: state.drawn, node });
  $("detail").replaceChildren(node);
}

// ------------------------------------------------------------------------------ starting a course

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

const remember = (course, people) => localStorage.setItem("names:" + course, JSON.stringify({ ...names(course), ...Object.fromEntries(people.filter(p => p.name).map(p => [p.id, p.name])) }));

function dialog(title, content, label, action) {
  const error = el("p", { className: "bad", role: "alert" }), d = $("dialog");
  const ok = el("button", { type: "submit", className: "main" }, label);
  d.replaceChildren(el("h2", {}, title), el("form", { noValidate: true, onsubmit: e => {
    e.preventDefault();
    error.textContent = "";
    once(ok, async () => { try { await action(); d.close(); } catch (x) { error.textContent = x.message; } });
  } }, ...content, error, el("div", { className: "actions" }, ok, el("button", { type: "button", onclick: () => d.close() }, "Cancel"))));
  if (!d.open) d.showModal();
}

/** What courses of a model version need: it never changes, so it is asked for once. */
async function aboutModel({ name, version }) {
  const key = version + "/" + name;
  if (!state.models.has(key)) state.models.set(key, (await call(`models/${encodeURIComponent(name)}?version=${version}`)).start);
  return state.models.get(key);
}

async function startDialog(chosen) {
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

function enrolDialog() {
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

// --------------------------------------------------------------------------------- staying current

/** Ask what is open now, then draw. A form being filled in is left alone while its work is the same. */
let last = Promise.resolve();
const refresh = () => last = last.catch(() => {}).then(load);               // one at a time: an old answer must not win

async function load() {
  const [work, courses] = await Promise.all([call("work"), call("courses")]);
  Object.assign(state, { items: work.items, courses });                           // `seq` stays: `follow` reads the events
  for (const i of work.items) state.known.set(i.course + "/" + i.id, i);
  for (const key of state.forms.keys()) if (!work.items.some(i => i.course + "/" + i.id === key)) state.forms.delete(key);
  if (!courses.some(c => c.course === state.course)) state.course = courses.length ? courses[courses.length - 1].course : null;
  state.facts = state.course ? await call("courses/" + encodeURIComponent(state.course)).catch(e => { if (e.status === 403) return null; throw e; }) : null;
  $("course").replaceChildren(...courses.map(c => el("option", { value: c.course, selected: c.course === state.course }, c.course)));
  const course = courses.find(c => c.course === state.course);
  state.about = course ? await aboutModel(course.model) : null;
  const error = state.facts && state.facts.error;
  $("status").textContent = course ? words(course.status) + (error ? ": " + error.join(", ") : "") : "";
  $("enrol").hidden = !course || course.status !== "RUNNING" || !state.about;
  drawList();
  if (JSON.stringify(selected()) !== state.drawn || !selected()) drawDetail();
}

/** A finished activity can still fail: its result may break a rule of the model. */
function tellEnd(e) {
  const key = e.course + "/" + e.data.work, item = state.known.get(key);
  state.known.delete(key);
  if (!item) return;
  const ends = { COMPLETED: "done", TIMED_OUT: "time is over", CANCELLED: "no longer needed", FAILED: (e.data.code === "ENSURE_FAILED" ? "not accepted: " : "failed: ") + e.data.detail };
  say(`${titleOf(item)}, ${forWhom(item)}: ${ends[e.data.reason]}`, e.data.reason === "FAILED");
}

async function follow() {
  try {
    const clock = await call("clock");
    state.now = clock.now;
    state.wakeup = clock.nextWakeup;
    $("clock").textContent = time(clock.now) + (clock.demo ? " (demo)" : "");
    $("skip").hidden = !clock.demo;
    $("skip").disabled = !clock.nextWakeup;
    const events = await call("events?after=" + state.seq);
    for (const e of events) {
      state.seq = e.seq;
      if (e.type === "work.closed") tellEnd(e);
      if (e.type === "command.settled" && state.held.delete(e.data.receipt.command))
        say("A command that was kept: " + (e.data.receipt.status === "ACCEPTED" ? "applied" : explain(e.data.receipt)), e.data.receipt.status !== "ACCEPTED");
    }
    if (events.length || !state.loaded) {
      await refresh();
      state.loaded = true;
    }
    $("offline").hidden = true;
  } catch (e) {
    $("offline").textContent = e.status === 401 ? "Open this page with the address the server printed when it started." : "No connection to the server. Trying again…";
    $("offline").hidden = false;
  }
  setTimeout(follow, 2000);
}

$("new").addEventListener("click", e => once(e.target, () => startDialog()));
$("enrol").addEventListener("click", enrolDialog);
$("skip").addEventListener("click", e => once(e.target, () => call("clock/skip", {})));
$("course").addEventListener("change", e => { state.course = e.target.value; state.selected = null; once(e.target, async () => {}); drawDetail(); });
(async () => {
  try { state.seq = (await call("work")).seq; } catch { /* `follow` tells */ }
  follow();
})();
