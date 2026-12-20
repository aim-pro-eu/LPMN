// The models: uploading one, its problems, and the stored versions (contracts/console-views.md *Models*).
// The engine checks every text; the console only reads the process names to offer default rules.
import { aboutModel } from "./courses.js";
import { $, el } from "./dom.js";
import { adapter, call, explain, once, send } from "./gateway.js";
import { time, words } from "./values.js";

const MAX_BODY = 1 << 20;                         // the server's limit for one command (lpmn_server.py)

// ------------------------------------------------------------------------------------- reading files

/** The text of a file, or an error that says why it cannot be sent (research R9). */
async function textOf(file) {
  if (!file.size) throw new Error(`${file.name} is empty.`);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
  } catch {
    throw new Error(`${file.name} is not a text file (it is not UTF-8).`);
  }
}

/** The names under `processes:` (notation §4: every model lists them as `- process: <name>`). */
const processNames = text => [...text.matchAll(/^\s*-\s*process:\s*([A-Za-z_][\w]*)\s*$/gm)].map(m => m[1]);

/** Default deployment rules (research R5): the chosen process is the course, all work comes to this
    console, and `completion` is left out so the engine's default, TRAINER, applies (api §7). */
const defaultRules = (process, to) => `course: ${process}\nroutes:\n  - { to: ${to} }\n`;

// ------------------------------------------------------------------------------------------ upload

const chosen = { model: null, rules: null };

/** A dropped file is the rules if it has top-level `routes:` and no `model:`; otherwise the model. */
function take(files) {
  for (const f of files) {
    f.text().then(t => {
      const isRules = /^routes\s*:/m.test(t) && !/^model\s*:/m.test(t);
      chosen[isRules ? "rules" : "model"] = f;
      drawUpload();
    });
  }
}

const result = el("div", { id: "upload-result", role: "status" });
let roots = [], rootPick = null;

async function drawUpload() {
  const box = $("upload-chosen");
  if (!box) return;
  roots = chosen.model ? processNames(await chosen.model.text().catch(() => "")) : [];
  rootPick = roots.length > 1 && !chosen.rules
    ? el("select", { id: "root" }, ...roots.map(p => el("option", { value: p }, p))) : null;
  box.replaceChildren(el("div", {},
    el("p", {}, "Model: ", el("strong", {}, chosen.model ? chosen.model.name : "none yet"),
      chosen.model && el("button", { type: "button", className: "link", onclick: () => { chosen.model = null; drawUpload(); } }, "remove")),
    el("p", {}, "Deployment rules: ", el("strong", {}, chosen.rules ? chosen.rules.name : "the default rules"),
      chosen.rules && el("button", { type: "button", className: "link", onclick: () => { chosen.rules = null; drawUpload(); } }, "remove")),
    rootPick && el("div", { className: "field" }, el("label", { htmlFor: "root" }, "Which process is the course?"), rootPick)));
  $("save-model").disabled = !chosen.model;
}

async function save() {
  result.replaceChildren();
  const model = await textOf(chosen.model);
  let rules, usedDefault = false;
  if (chosen.rules) rules = await textOf(chosen.rules);
  else {
    if (!adapter()) throw new Error("The console does not know its adapter name: open it with the link the server printed.");
    const root = rootPick ? rootPick.value : roots[0];
    if (!root) throw new Error(`${chosen.model.name} lists no process (\`- process: <name>\` under \`processes:\`).`);
    rules = defaultRules(root, adapter());
    usedDefault = true;
  }
  const data = { model, rules };
  if (new TextEncoder().encode(JSON.stringify({ type: "model.save", data })).length > MAX_BODY)
    throw new Error("The files are too large: together they must stay under 1 MiB.");
  const receipt = await send("model.save", { data });
  if (receipt.status === "ACCEPTED") {
    const m = receipt.model;
    result.replaceChildren(el("div", {},
      el("p", { className: "good" }, m.new ? `Saved as ${m.name}, version ${m.version}.` : `Nothing changed: the same as ${m.name} version ${m.version}.`),
      usedDefault && m.new && el("p", { className: "soft" }, `Saved with the default rules: everything at this console (${adapter()}), the trainer completes.`),
      receipt.warnings.length > 0 && problems("Warnings", receipt.warnings)));
    chosen.model = chosen.rules = null;
    drawUpload();
    await drawModels();
  } else if (["INVALID_MODEL", "INVALID_RULES"].includes(receipt.code)) {
    const list = (receipt.details || {}).problems || [];
    result.replaceChildren(el("p", { className: "bad" }, receipt.code === "INVALID_MODEL" ? "The model was not saved." : "The deployment rules were not accepted, so nothing was saved."),
      list.length ? problems("Problems", list) : el("p", {}, receipt.message));
  } else {
    result.replaceChildren(el("p", { className: "bad" }, explain(receipt)));
  }
}

/** The problems exactly as the engine gives them (FR-005; the same as check_v5.py, SC-003). */
function problems(title, list) {
  return el("div", { className: "scroll" }, el("table", { className: "problems" },
    el("caption", {}, `${title}: ${list.length}`),
    el("thead", {}, el("tr", {}, ...["Line", "Rule", "Severity", "Element", "Problem"].map(h => el("th", { scope: "col" }, h)))),
    el("tbody", {}, ...list.map(p => el("tr", { className: p.severity === "ERROR" ? "" : "soft" },
      el("td", {}, p.line === null || p.line === undefined ? "" : `${p.line}:${p.column ?? ""}`),
      el("td", {}, p.rule || ""), el("td", {}, words(p.severity || "")), el("td", {}, p.element || ""), el("td", {}, p.message))))));
}

// ------------------------------------------------------------------------------------ the stored ones

const open = new Set();                            // models whose versions are shown
let startHere = () => {};
/** What *Start a course* does for a model version: set by the page. */
export const onStart = fn => { startHere = fn; };

async function versionsOf(name) {
  const found = await call("models/" + encodeURIComponent(name));
  const rows = await Promise.all(found.versions.map(async v => ({ ...v, start: await aboutModel({ name, version: v.version }) })));
  return el("ul", { className: "versions" }, ...rows.reverse().map(v => el("li", {},
    `Version ${v.version}, saved ${time(v.savedAt)}`, v.savedBy ? ` by ${v.savedBy}` : "", " ",
    v.start ? el("button", { type: "button", onclick: e => once(e.target, () => startHere(name, v.version)) }, "Start a course")
            : el("span", { className: "bad" }, "cannot be started: this engine cannot read it any more"))));
}

let stale = false;                                 // the list could not be read: read it again once possible

export async function drawModels() {
  const list = $("model-list");
  if (!list) return;
  try {
    list.replaceChildren(...await modelCards());
    stale = false;
  } catch (x) {
    stale = true;
    list.replaceChildren(el("p", { className: "bad" }, x.message));
  }
}

async function modelCards() {
  const models = await call("models");
  if (!models.length) return [el("p", { className: "soft" }, "No model yet. Upload one above.")];
  return Promise.all(models.map(async m => {
    const shown = open.has(m.name);
    return el("div", { className: "card" },
      el("div", { className: "head" }, el("h3", {}, m.title || words(m.name)),
        el("button", { type: "button", "aria-expanded": String(shown), onclick: () => { shown ? open.delete(m.name) : open.add(m.name); drawModels(); } },
          shown ? "Hide versions" : "Versions")),
      el("p", { className: "soft" }, `${m.name} · latest version ${m.version} · saved ${time(m.savedAt)}`),
      shown && await versionsOf(m.name));
  }));
}

/** After the page has loaded again: read the list if it could not be read before. */
export const drawModelsIfStale = () => { if (stale) drawModels(); };

// ------------------------------------------------------------------------------------------- page

/** Build the view once; it is refreshed when shown and after each save. */
export function buildModels() {
  const fileModel = el("input", { type: "file", id: "file-model", accept: ".yaml,.yml,text/yaml", onchange: e => { chosen.model = e.target.files[0] || null; drawUpload(); } });
  const fileRules = el("input", { type: "file", id: "file-rules", accept: ".yaml,.yml,text/yaml", onchange: e => { chosen.rules = e.target.files[0] || null; drawUpload(); } });
  const zone = el("div", { className: "drop", tabIndex: -1,
    ondragover: e => { e.preventDefault(); zone.classList.add("over"); },
    ondragleave: () => zone.classList.remove("over"),
    ondrop: e => { e.preventDefault(); zone.classList.remove("over"); take([...e.dataTransfer.files]); } },
    el("p", {}, "Drop an LPMN model here, with its deployment rules if you have them."),
    el("div", { className: "field" }, el("label", { htmlFor: "file-model" }, "Model file"), fileModel),
    el("div", { className: "field" }, el("label", { htmlFor: "file-rules" }, "Deployment rules file (optional)"), fileRules));
  const button = el("button", { type: "button", id: "save-model", className: "main", disabled: true,
    onclick: e => once(e.target, async () => { try { await save(); } catch (x) { result.replaceChildren(el("p", { className: "bad" }, x.message)); } }) }, "Save the model");
  $("view-models").replaceChildren(
    el("section", { className: "card", "aria-labelledby": "upload-title" }, el("h2", { id: "upload-title" }, "Upload a model"),
      zone, el("div", { id: "upload-chosen" }), el("div", { className: "actions" }, button), result),
    el("section", { "aria-labelledby": "models-title" }, el("h2", { id: "models-title" }, "Stored models"), el("div", { id: "model-list" })));
  drawUpload();
}
