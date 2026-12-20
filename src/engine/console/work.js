// Open work: the list, the selected item, and answering it (docs/lpmn-api.md §3, §4).
// Forms come from the JSON Schema in each work item; the console knows nothing of any model.
import { $, collect, el, field } from "./dom.js";
import { explain, once, send, state, say } from "./gateway.js";
import { groupName, person, show, time, words } from "./values.js";

export const titleOf = item => item.title || words(item.activity);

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

// --------------------------------------------------------------------------------------- the list

export function drawList() {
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

async function finish(item, by, outputs, type = "work.complete") {
  const receipt = await send(type, { course: item.course, work: { id: item.id }, ...(by ? { actor: { id: by } } : {}), data: type === "work.fail" ? outputs : { outputs } });
  if (receipt.status === "REFUSED") throw new Error(`${titleOf(item)}: ${explain(receipt)}`);
  if (receipt.status === "ACCEPTED" && type === "work.contribute") say(`${titleOf(item)}, ${forWhom(item)}: saved`);
}

function select(id) {
  state.selected = id;
  drawList();
  drawDetail();
  if (matchMedia("(max-width: 760px)").matches) $("detail").scrollIntoView();
}

const link = uri => /^https?:\/\//i.test(uri) ? el("a", { href: uri, target: "_blank", rel: "noopener noreferrer" }, uri) : uri;

export const selected = () => state.items.find(i => i.id === state.selected && i.course === state.course);

export function drawDetail() {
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

/** A finished activity can still fail: its result may break a rule of the model. */
export function tellEnd(e) {
  const key = e.course + "/" + e.data.work, item = state.known.get(key);
  state.known.delete(key);
  if (!item) return;
  const ends = { COMPLETED: "done", TIMED_OUT: "time is over", CANCELLED: "no longer needed", FAILED: (e.data.code === "ENSURE_FAILED" ? "not accepted: " : "failed: ") + e.data.detail };
  say(`${titleOf(item)}, ${forWhom(item)}: ${ends[e.data.reason]}`, e.data.reason === "FAILED");
}
