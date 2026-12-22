// The console's connection to the gateway (docs/lpmn-api.md §9): its access, queries, commands and the
// event feed. The console is one adapter; the gateway knows it by its token.
import { $, el } from "./dom.js";
import { time, words } from "./values.js";

// ------------------------------------------------------------------------------------- the access

// The server prints `#token=…&adapter=…`. Both stay for this tab only; the address is cleaned at once.
const given = new URLSearchParams(location.hash.slice(1));
if (given.get("token")) {
  sessionStorage.setItem("token", given.get("token"));
  if (given.get("adapter")) sessionStorage.setItem("adapter", given.get("adapter"));
  history.replaceState(null, "", location.pathname);
}

/** The adapter the console works as: default rules route work to it (research R5). */
export const adapter = () => sessionStorage.getItem("adapter");

const NO_ACCESS = "No access: start the server with --demo, or open this page with the address it printed.";

/** The access, in the order of contracts/console-access.md *The page*: the link (read above), then, in a
    demo, the server's `/console/access`. False if there is none. */
export async function access() {
  if (sessionStorage.getItem("token")) return true;
  try {
    const r = await fetch("console/access");
    if (!r.ok) return false;
    const { token, adapter: name } = await r.json();
    sessionStorage.setItem("token", token);
    sessionStorage.setItem("adapter", name);
    return true;
  } catch {
    return false;
  }
}

// ------------------------------------------------------------------------------------------ state

export const state = { course: null, courses: [], items: [], facts: null, about: null, models: new Map(), now: null, seq: 0,
                       selected: null, held: new Set(), known: new Map(), forms: new Map() };

// ---------------------------------------------------------------------------------------- calling

export async function call(path, body) {
  let r;
  try {
    r = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: { Authorization: "Bearer " + (sessionStorage.getItem("token") || "") },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw Object.assign(new Error("No connection to the server. What you typed is kept: try again when it is back."), { status: 0 });
  }
  const data = await r.json();
  if (!r.ok) throw Object.assign(new Error(data.error || r.statusText), { status: r.status });
  return data;
}

/** Send a command. It keeps its id when it is sent again, so it cannot count twice. */
export async function send(type, rest) {
  const command = { id: crypto.randomUUID(), type, course: state.course, occurredAt: state.now, ...rest };
  if (type.startsWith("course.") || type.startsWith("model.")) delete command.occurredAt;
  if (type.startsWith("model.")) delete command.course;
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

export function explain(receipt) {
  const d = receipt.details || {};
  if (receipt.code === "INCOMPLETE") return "Still missing: " + d.missing.map(words).join(", ");
  if (receipt.code === "CLOSED") return "Too late: this work has ended" + (d.reason === "TIMED_OUT" ? ", its time was over." : ".");
  return receipt.message;
}

export function say(text, bad = false) {
  const p = el("p", { className: bad ? "bad" : "" }, text);
  $("log").append(p);
  while ($("log").childElementCount > 3) $("log").firstChild.remove();
  setTimeout(() => p.remove(), bad ? 12000 : 5000);
}

// --------------------------------------------------------------------------------- staying current

let loader = async () => {}, last = Promise.resolve();
/** What `refresh` runs: the page's `load`. */
export const setLoader = fn => { loader = fn; };
/** One at a time: an old answer must not win. */
const refresh = () => last = last.catch(() => {}).then(loader);

/** Run it with the button off, so that a double click is one action. */
export async function once(button, action) {
  button.disabled = true;
  try { await action(); } catch (e) { say(e.message, true); } finally { button.disabled = false; }
  await refresh();
}

const listeners = [];
/** `fn(event)` for every event of the feed, in order. */
export const subscribe = fn => listeners.push(fn);

export async function follow() {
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
      for (const fn of listeners) fn(e);
      if (e.type === "command.settled" && state.held.delete(e.data.receipt.command))
        say("A command that was kept: " + (e.data.receipt.status === "ACCEPTED" ? "applied" : explain(e.data.receipt)), e.data.receipt.status !== "ACCEPTED");
    }
    if (events.length || !state.loaded) {
      await refresh();
      state.loaded = true;
    }
    $("offline").hidden = true;
  } catch (e) {
    if (e.status === 401) sessionStorage.removeItem("token");                  // a demo may give a new one
    $("offline").textContent = e.status === 401 && !(await access()) ? NO_ACCESS : "No connection to the server. Trying again…";
    $("offline").hidden = false;
  }
  setTimeout(follow, 2000);
}
