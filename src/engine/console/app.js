// The trainer console: an adapter of the LPMN gateway (docs/lpmn-api.md) that runs in the browser.
// This module is the page: the header, the three views, and what is loaded when something changes.
import { aboutModel, choose, drawCourses, enrolDialog, startDialog } from "./courses.js";
import { $, el } from "./dom.js";
import { access, call, follow, once, setLoader, state, subscribe } from "./gateway.js";
import { buildModels, drawModels, onStart } from "./models.js";
import { courseChosen, showStatus } from "./status.js";
import { words } from "./values.js";
import { drawDetail, drawList, selected, tellEnd } from "./work.js";

// ------------------------------------------------------------------------------------------ views

const VIEWS = ["models", "courses", "status"];
const shown = [];                                       // `fn(view)` when a view is shown

/** Show one view; the choice is kept for this tab. */
export function view(name) {
  for (const v of VIEWS) {
    $("view-" + v).hidden = v !== name;
    $("go-" + v).setAttribute("aria-pressed", String(v === name));
  }
  try { sessionStorage.setItem("view", name); } catch { /* only a convenience */ }
  for (const fn of shown) fn(name);
}
export const onView = fn => shown.push(fn);

// -------------------------------------------------------------------------------------- loading

/** Ask what is open now, then draw. A form being filled in is left alone while its work is the same. */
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
  drawCourses();
  courseChosen();
  drawList();
  if (JSON.stringify(selected()) !== state.drawn || !selected()) drawDetail();
}

// ----------------------------------------------------------------------------------------- wiring

setLoader(load);
buildModels();
onView(v => { if (v === "models") drawModels().catch(() => {}); });   // `follow` tells when it is offline
onView(v => showStatus(v === "status"));
onStart(async (name, version) => { await startDialog(name, version); });
subscribe(e => { if (e.type === "work.closed") tellEnd(e); });
for (const v of VIEWS) $("go-" + v).addEventListener("click", () => view(v));
$("new").addEventListener("click", e => once(e.target, () => startDialog()));
$("enrol").addEventListener("click", enrolDialog);
$("skip").addEventListener("click", e => once(e.target, () => call("clock/skip", {})));
$("course").addEventListener("change", e => { choose(e.target.value, e.target); drawDetail(); });

let first = "courses";
try { first = sessionStorage.getItem("view") || first; } catch { /* only a convenience */ }
view(VIEWS.includes(first) ? first : "courses");
(async () => {
  await access();                                                               // `follow` tells if there is none
  try { state.seq = (await call("work")).seq; } catch { /* `follow` tells */ }
  follow();
})();
