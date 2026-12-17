"""The gateway of the LPMN Engine API (docs/lpmn-api.md): between the adapters and the engine.

One `Gateway` serves one model and its deployment file, with any number of courses. It matches
references, holds commands that come too early, removes duplicates, routes work, checks what each
adapter may do, and runs the clock. It uses only the public interface of `CourseApi`, and knows
neither the formats of any system nor what an activity means.

It has no clock and no network. The host authenticates the adapter, passes the time, and calls
`tick` at `next_wakeup`. Every call that had an effect is stored before it returns; the same calls
give the same gateway, so opening it again on the same store restores the courses, links, held
commands and feeds.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from lpmn_engine import CourseApi, Refused, load_model
from lpmn_engine import model as M
from lpmn_engine.api import encode, schema
from lpmn_engine.expr import EvalError, parse_duration
from lpmn_engine.state import timestamp

HOLD_EARLY = "10min"
KINDS = ("PERFORM", "AGENT", "SERVICE", "GENERATE", "CHOOSE")
WORK = ("work.opened", "work.updated", "work.closed")
TICK = timedelta(microseconds=1)


# ------------------------------------------------------------------------------------- deployment

class Deployment:
    """The deployment file (§7), checked against the model."""

    def __init__(self, model: M.Model, raw: dict):
        problems: List[str] = []
        self._problems = problems
        raw = self._dict(raw, "the deployment file", ("course", "adapters", "routes", "completion", "agents"))
        self.process = raw.get("course")
        if self.process not in model.processes:
            problems.append(f"course: {self.process!r} is not a process of the model")
        self.completion, self.agents = raw.get("completion"), raw.get("agents")

        self.adapters: Dict[str, dict] = {}
        for name, a in self._dict(raw.get("adapters"), "adapters").items():
            a = self._dict(a, name, ("grace", "observes", "manages"))
            observes = a.get("observes") or []
            if not isinstance(name, str) or "/" in name:
                problems.append(f"{name!r} is not a name for an adapter")
            if not isinstance(observes, list) or not all(o in ("facts", "trace") for o in observes):
                problems.append(f"{name}.observes is a list of `facts` and `trace`")
                observes = []
            if not isinstance(a.get("manages", False), bool):
                problems.append(f"{name}.manages is true or false")
            self.adapters[name] = {"grace": self._duration(a.get("grace"), "0s", f"{name}.grace"),
                                   "observes": set(observes), "manages": a.get("manages", False)}

        nodes = [n for p in model.processes.values() for n in _nodes(p.sequence)]
        names = {n.name for n in nodes}
        self.routes: List[dict] = []
        routes = raw.get("routes") or []
        if not isinstance(routes, list):
            problems.append("routes is a list")
            routes = []
        for n, r in enumerate(routes, 1):
            r = self._dict(r, f"route {n}", ("kind", "activity", "service", "to", "holdEarly"))
            if r.get("to") not in self.adapters:
                problems.append(f"route {n}: unknown adapter {r.get('to')!r}")
            for key, known in (("kind", KINDS), ("activity", names), ("service", model.services)):
                if key in r and r[key] not in known:
                    problems.append(f"route {n}: unknown {key} {r[key]!r}")
            self.routes.append({**r, "hold": self._duration(r.get("holdEarly"), HOLD_EARLY, f"route {n}.holdEarly")})

        # the work the model can open; what a generated fragment adds has names nobody knows yet
        work = {(k, n.name, s) for n in nodes for k, s in [_kind(n)] if k}
        if any(k == "GENERATE" for k, _, _ in work):
            work |= {("PERFORM", None, None), ("CHOOSE", None, None), *(("SERVICE", None, s) for s in model.services)}
            work |= {("AGENT", None, None)} if model.agents else set()
        for kind, activity, service in sorted(work, key=str):
            if not self.route(kind, activity, service):
                problems.append(f"no route for {kind} {activity or 'work of generated fragments'}"
                                + (f" ({service})" if service else ""))
        if problems:
            raise ValueError("deployment: " + "; ".join(problems))

    def route(self, kind: str, activity: Optional[str], service: Optional[str]) -> Optional[dict]:
        """The first route that fits."""
        have = {"kind": kind, "activity": activity, "service": service}
        return next((r for r in self.routes if all(r[k] == have[k] for k in have if k in r)), None)

    def longest_hold(self, adapter: str) -> timedelta:
        return max((r["hold"] for r in self.routes if r["to"] == adapter), default=parse_duration(HOLD_EARLY))

    def _dict(self, value, where, keys=None) -> dict:
        if value is None:
            return {}
        if not isinstance(value, dict):
            self._problems.append(f"{where} is not a mapping")
            return {}
        self._problems += [f"{where}: unknown key {k}" for k in value if keys and k not in keys]
        return value

    def _duration(self, value, default, where) -> timedelta:
        try:
            return parse_duration(default if value is None else value)
        except (EvalError, ValueError, TypeError, AttributeError):
            self._problems.append(f"{where}: {value!r} is not a duration")
            return timedelta(0)


def _nodes(sequence):
    """Every activity and choice, at any depth."""
    yield from M.activities(sequence)
    for n in sequence:
        if isinstance(n, M.Choice):
            yield n
        if isinstance(n, (M.If, M.Choice, M.Parallel)):
            for b in n.branches.values():
                yield from (x for x in _nodes(b) if isinstance(x, M.Choice))
        elif isinstance(n, (M.ForEach, M.Repeat)):
            yield from (x for x in _nodes(n.sequence) if isinstance(x, M.Choice))


def _kind(n) -> Tuple[Optional[str], Optional[str]]:
    if isinstance(n, M.Choice):
        return "CHOOSE", None
    if n.calls:
        return None, None
    if n.adaptive:
        return "GENERATE", None
    if n.invokes:
        return "SERVICE", n.invokes
    return ("PERFORM" if n.performers else "AGENT"), None


# ---------------------------------------------------------------------------------------- storage

class FileStore:
    """One JSON line per entry, in a file that only one gateway at a time may have open."""

    def __init__(self, path):
        import fcntl
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)                    # it holds learners' work
        self._file = os.fdopen(fd, "r+b")
        try:
            fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._file.close()
            raise RuntimeError(f"{path} is in use by another gateway") from None

    def read(self) -> List[dict]:
        self._file.seek(0)
        data = self._file.read()
        whole = data.rfind(b"\n") + 1                                        # a crash may leave half a line
        self._file.truncate(whole)
        self._file.seek(whole)
        return [json.loads(line) for line in data[:whole].splitlines()]

    def append(self, entry: dict):
        self._file.write(json.dumps(entry, separators=(",", ":")).encode() + b"\n")
        self._file.flush()
        os.fsync(self._file.fileno())

    def close(self): self._file.close()


class MemoryStore:
    def __init__(self, entries=()): self.entries = list(entries)
    def read(self): return list(self.entries)
    def append(self, entry): self.entries.append(json.loads(json.dumps(entry)))
    def close(self): pass


# ---------------------------------------------------------------------------------------- gateway

class _Hold(Exception):
    """The command has to wait for a link, at most for `time` from its arrival."""

    def __init__(self, time: timedelta, code: str, message: str):
        super().__init__(message)
        self.time, self.code = time, code


class _Entry:
    """A command on its way, with its receipt."""

    def __init__(self, adapter: str, command: dict, at: datetime):
        self.adapter, self.command, self.arrived = adapter, command, at
        self.at = at                                                         # when the engine gets it
        self.occurred = at                                                   # unless the adapter says otherwise
        self.item: Optional[dict] = None
        self.until: Optional[datetime] = None                                # set while a link is missing
        self.expiry: Tuple[str, str] = ("", "")
        self.receipt: Optional[dict] = None

    @property
    def key(self): return self.adapter, self.command["id"]


class _Course:
    def __init__(self, api: CourseApi):
        self.api, self.read = api, 0
        self.queue: List[_Entry] = []                                        # in order of arrival
        self.open: Dict[str, dict] = {}

    @property
    def deadline(self) -> Optional[datetime]:
        return timestamp(self.api.next_wakeup) if self.api.next_wakeup else None


class Gateway:
    def __init__(self, model: str, deployment: str, store=None):
        """`model` and `deployment` are the texts of the two YAML files."""
        self.model = load_model(model)
        self.deployment = Deployment(self.model, M.load_yaml(deployment))
        CourseApi(self.model, "", agents=self.deployment.agents, completion=self.deployment.completion)   # checks both
        self.now: Optional[datetime] = None
        self._courses: Dict[str, _Course] = {}
        self._items: Dict[Tuple[str, str], dict] = {}                        # (course, work) → what is known of it
        self._links: Dict[Tuple[str, str], dict] = {}                        # (adapter, ref) → {key, moved}
        self._people: Dict[Tuple[str, str], str] = {}                        # (adapter, ref) → person
        self._entries: Dict[Tuple[str, str], _Entry] = {}                    # (adapter, command id)
        self._early: List[_Entry] = []                                       # waiting for a link
        self._feeds: Dict[str, List[dict]] = {a: [] for a in self.deployment.adapters}
        self._confirmed: Dict[str, int] = {a: 0 for a in self.deployment.adapters}
        self._cause: Optional[str] = None
        self._lock, self._broken = threading.RLock(), False

        self._store = store if store is not None else MemoryStore()
        entries = self._store.read()
        made_for = {"gateway": 1, "model": _digest(model), "deployment": _digest(deployment)}
        if not entries:
            self._store.append(made_for)
        elif entries[0] != made_for:
            raise ValueError("the store was made with another model or deployment file")
        for e in entries[1:]:
            if "command" in e:
                self._submit(e["adapter"], e["command"], timestamp(e["at"]))
            elif "tick" in e:
                self._run(timestamp(e["tick"]))
            else:
                self._confirmed[e["adapter"]] = e["confirmed"]

    def close(self): self._store.close()

    # -- for the adapters

    def submit(self, adapter: str, command: dict, at: str) -> dict:
        """A command from `adapter`, arrived at `at`. Sent again, it returns its current receipt."""
        with self._guard(adapter):
            at = self._time(at)
            try:
                command = json.loads(json.dumps(command, allow_nan=False))
            except (TypeError, ValueError, RecursionError):
                command = None
            if not isinstance(command, dict) or not isinstance(command.get("id"), str) or not command["id"]:
                return {"command": None, "status": "REFUSED", "code": "INVALID_COMMAND",
                        "message": "a command is a JSON object with an `id`"}
            known = self._entries.get((adapter, command["id"]))
            if known:
                return _copy(known.receipt) if known.command == command else {
                    "command": command["id"], "status": "REFUSED", "code": "ID_REUSED",
                    "message": "this id was used for another command"}
            receipt = self._change(lambda: self._submit(adapter, command, at),
                                   {"adapter": adapter, "command": command, "at": encode(at)})
            return _copy(receipt)

    def events(self, adapter: str, after: Optional[int] = None, limit: Optional[int] = None) -> List[dict]:
        """The adapter's feed above `after`. Asking for what is after N confirms that N has been
        dealt with; without `after` the feed goes on from the last confirmed position."""
        with self._guard(adapter):
            feed = self._feeds[adapter]
            if after is None:
                after = self._confirmed[adapter]
            elif not 0 <= after <= len(feed):
                raise ValueError(f"the feed of {adapter} goes from 0 to {len(feed)}")
            elif after > self._confirmed[adapter]:
                self._change(lambda: self._confirmed.update({adapter: after}), {"adapter": adapter, "confirmed": after})
            out = _copy(feed[after:] if limit is None else feed[after:after + limit])
            for e in out:
                if e["type"] == "work.opened":
                    self._own(adapter, e["data"]["work"])
            return out

    def work(self, adapter: str, course: Optional[str] = None, **filters) -> dict:
        """The open work of this adapter, with `kind`, `activity` and `performer` as filters."""
        with self._guard(adapter):
            items = [self._own(adapter, i) for name, c in self._courses.items() if course in (None, name)
                     for i in c.api.work(**filters)["items"]
                     if self._items[name, i["id"]]["route"]["to"] == adapter]
            return {"seq": len(self._feeds[adapter]), "items": items}

    def course(self, adapter: str, course: str) -> dict:
        """The state of a course: only for adapters that observe facts, since it has everyone's results."""
        with self._guard(adapter):
            if "facts" not in self.deployment.adapters[adapter]["observes"]:
                raise Refused(f"{adapter} does not observe facts", "NOT_ALLOWED")
            if course not in self._courses:
                raise Refused(f"there is no course {course}", "NOT_STARTED")
            state = self._courses[course].api.course()
            return {**state, "seq": len(self._feeds[adapter])}

    def courses(self, adapter: str) -> List[dict]:
        """The courses and their status: for adapters that manage them."""
        with self._guard(adapter):
            self._manages(adapter)
            return [{"course": n, "status": s["status"], "now": s["now"], "error": s["error"]}
                    for n, c in self._courses.items() for s in [c.api.course()]]

    def about(self, adapter: str) -> dict:
        """What `course.start` and `course.enrol` need to be given, so that an adapter can ask for it."""
        with self._guard(adapter):
            self._manages(adapter)
            p = self.model.processes[self.deployment.process]
            fields = lambda fs: {k: {"type": str(f.type), "schema": schema(self.model, f.type),
                                     "required": f.default is None and not f.type.optional} for k, f in fs.items()}
            provided = lambda kind: fields({k: f for k, f in self.model.state[kind].items() if f.provided})
            return {"model": self.model.name, "process": p.name, "title": p.title, "description": p.description,
                    "roles": {r: {"min": low, "max": high} for r in self.model.roles
                              for low, high in [p.roles.get(r, (0, None))]},
                    "members": provided("member"), "course": provided("course"), "inputs": fields(p.inputs)}

    def _manages(self, adapter: str):
        if not self.deployment.adapters[adapter]["manages"]:
            raise Refused(f"{adapter} may not manage courses", "NOT_ALLOWED")

    # -- for the host

    @property
    def broken(self) -> bool: return self._broken

    def tick(self, at: str) -> Optional[str]:
        """Time has passed. To be called at `next_wakeup`, which it returns."""
        with self._guard():
            at = self._time(at)
            if self._next() and self._next()[0] <= at:
                self._change(lambda: self._run(at), {"tick": encode(at)})
            return self.next_wakeup

    @property
    def next_wakeup(self) -> Optional[str]:
        following = self._next()
        return encode(following[0]) if following else None

    # -- safety

    @contextlib.contextmanager
    def _guard(self, adapter: Optional[str] = None):
        with self._lock:
            if self._broken:
                raise RuntimeError("an earlier call failed half-way: open the gateway again on its store")
            if adapter is not None and adapter not in self.deployment.adapters:
                raise ValueError(f"unknown adapter {adapter!r}")
            yield

    def _change(self, do, entry: dict):
        """Do it, then store it, then answer. If either fails, memory and store may differ."""
        try:
            result = do()
            self._store.append(entry)
            return result
        except BaseException:
            self._broken = True
            raise

    def _time(self, at) -> datetime:
        try:
            at = timestamp(at)
        except EvalError as e:
            raise ValueError(str(e)) from e
        return max(at, self.now) if self.now else at

    # -- time

    def _wake(self, c: _Course) -> Optional[datetime]:
        """When the next deadline of the course may fire: after the grace of the adapters it concerns."""
        due = c.deadline
        return due and due + max((self._grace(i) for i in c.open.values() if i["due"] == due), default=timedelta(0))

    def _grace(self, item: dict) -> timedelta:
        return self.deployment.adapters[item["route"]["to"]]["grace"]

    def _next(self) -> Optional[Tuple[datetime, Any]]:
        """The next thing that time does: wake a course, or give up on an early command."""
        found = [(t, c) for c in self._courses.values() for t in [self._wake(c)] if t]
        found += [(e.until, e) for e in self._early]
        return min(found, key=lambda x: x[0], default=None)

    def _run(self, to: datetime):
        """Do all that is due by `to`, in order of time, so that it does not matter how often this is called."""
        while True:
            following = self._next()
            if not following or following[0] > to:
                break
            self.now, what = following
            if isinstance(what, _Course):
                self._settle(what)
            else:
                self._early.remove(what)
                self._finish(what, self._refusal(what, *what.expiry))
        self.now = to

    def _settle(self, c: _Course):
        """Give the engine what it can have by now: commands that were on time first, then the timer."""
        while True:
            due = c.deadline
            first = next((e for e in c.queue if due is None or e.at < due or self._in_grace(e, due)), None)
            if first:
                c.queue.remove(first)
                self._apply(c, first, first.at if due is None or first.at < due else due - TICK)
            elif due and self._wake(c) <= self.now:
                c.api.tick(encode(due))
                self._publish(c)
            else:
                return

    def _in_grace(self, e: _Entry, due: datetime) -> bool:
        """It comes after the deadline of its own work, but happened before it (§7)."""
        return bool(e.item and not e.item["closed"] and e.item["due"] == due and e.occurred <= due and self._grace(e.item)
                    and e.arrived <= due + self._grace(e.item))

    # -- commands

    def _submit(self, adapter: str, command: dict, at: datetime) -> dict:
        self._run(at)
        e = self._entries[adapter, command["id"]] = _Entry(adapter, command, at)
        self._cause = f"{adapter}/{command['id']}"
        try:
            self._accept(e)
        except Refused as r:
            self._finish(e, self._refusal(e, r.code, str(r), r.details))
        finally:
            self._cause = None
        return e.receipt

    def _accept(self, e: _Entry):
        c, type_ = e.command, e.command.get("type")
        unknown = set(c) - {"id", "type", "course", "work", "actor", "occurredAt", "data"}
        if unknown:
            raise _invalid(f"a command has no {', '.join(sorted(unknown))}")
        if "occurredAt" in c:
            try:
                e.occurred = timestamp(_text(c["occurredAt"], "occurredAt"))
            except EvalError as x:
                raise _invalid(str(x)) from x
        if "course" in c:
            _text(c["course"], "course")
        if type_ in ("work.link", "person.link"):
            data = c.get("data")
            if not isinstance(data, dict) or set(data) != ({"ref"} if type_ == "work.link" else {"person", "ref"}):
                raise _invalid(f"the data of {type_} is " + ("`ref`" if type_ == "work.link" else "`person` and `ref`"))
            ref = _text(data["ref"], "ref")
            if type_ == "work.link":
                self._link(e, ref)
            else:
                person = _text(data["person"], "person")
                if self._people.setdefault((e.adapter, ref), person) != person:
                    raise Refused(f"{ref} is linked to another person", "REF_IN_USE")
            self._finish(e, self._accepted(e))
            return self._retry(e.adapter)
        if type_ in ("course.start", "course.enrol"):
            self._manages(e.adapter)
            return self._start(e) if type_ == "course.start" else self._enqueue(e, self._course(e))
        if type_ not in ("work.contribute", "work.complete", "work.fail"):
            raise _invalid(f"unknown command type {type_!r}")
        self._answer(e)

    def _course(self, e: _Entry) -> _Course:
        name = _text(e.command.get("course"), "course")
        if name not in self._courses:
            raise Refused(f"there is no course {name}", "NOT_STARTED")
        return self._courses[name]

    def _start(self, e: _Entry):
        name, data = _text(e.command.get("course"), "course"), e.command.get("data")
        if name in self._courses:
            raise Refused(f"{name} has already started", "ALREADY_STARTED")
        if not isinstance(data, dict):
            raise _invalid("`data` is missing or is not an object")
        c = _Course(CourseApi(self.model, name, agents=self.deployment.agents, completion=self.deployment.completion))
        receipt = c.api.submit({"id": self._cause, "type": "course.start",
                                "data": {"process": self.deployment.process, **data}}, encode(self.now))
        if receipt["status"] == "ACCEPTED":                                  # otherwise there is no course yet
            self._courses[name] = c
            self._publish(c)
        self._finish(e, self._translate(e, receipt))

    def _answer(self, e: _Entry, early: bool = False):
        """Find the work and the person, then queue the command; or hold it while a link is missing."""
        try:
            course = self._resolve(e, early)
        except _Hold as h:
            return self._wait(e, h)
        e.until, e.at = None, self.now
        self._enqueue(e, course)

    def _wait(self, e: _Entry, h: _Hold):
        e.until, e.expiry = e.arrived + h.time, (h.code, str(h))
        if e.until <= self.now:
            raise Refused(str(h), h.code)
        self._early.append(e)
        e.receipt = {"command": e.command["id"], "status": "HELD", "message": str(h), "until": encode(e.until)}

    def _enqueue(self, e: _Entry, c: _Course):
        c.queue.append(e)
        self._settle(c)
        if e in c.queue:
            e.receipt = {"command": e.command["id"], "status": "HELD", "until": encode(self._wake(c)),
                         "message": "the course waits for work that may still arrive in its grace period"}

    def _apply(self, c: _Course, e: _Entry, at: datetime):
        command = {k: e.command[k] for k in ("type", "data") if k in e.command}
        try:
            if e.item is not None:
                try:
                    self._resolve(e)                                         # the work may have ended meanwhile
                except _Hold as h:
                    return self._wait(e, h)
                command["work"] = {"id": e.item["id"]}
                if "actor" in e.command:
                    command["actor"] = {"id": self._actor(e, e.item["route"])}
        except Refused as r:
            return self._finish(e, self._refusal(e, r.code, str(r), r.details))
        receipt = c.api.submit({"id": f"{e.adapter}/{e.command['id']}", **command}, encode(at))
        self._publish(c)
        self._finish(e, self._translate(e, receipt))

    # -- references

    def _resolve(self, e: _Entry, early: bool = False) -> _Course:
        """Set `e.item`. `early`: the command was held, so the time of its route counts now."""
        by, value = _named(e.command.get("work"), "work")
        if "actor" in e.command:
            _named(e.command["actor"], "actor")
        if not isinstance(e.command.get("data", {}), dict):
            raise _invalid("`data` is not an object")
        link = None
        if by == "ref":
            link = self._links.get((e.adapter, value))
            if not link:
                raise _Hold(self.deployment.longest_hold(e.adapter), "NOT_OPEN", f"no work is linked to {value}")
            item = self._items[link["key"]]
            if e.command.get("course", item["course"]) != item["course"]:
                raise _invalid(f"{value} is work of another course")
        else:
            self._course(e)
            item = self._item(e, value)
        hold = item["route"]["hold"]
        if link and item["closed"]:
            if self._successor(e.adapter, item, e.occurred):
                raise _Hold(hold, "CLOSED", f"{item['id']} has ended, and its next attempt is not linked yet")
        elif link and link["moved"] and e.occurred < item["opened"]:
            raise Refused(f"it happened before {item['id']} opened", "STALE")
        if early and not item["closed"] and e.arrived + hold <= self.now:
            raise Refused(f"it came more than {encode(hold)} before its link", "NOT_OPEN")
        e.item = item
        if "actor" in e.command:
            self._actor(e, item["route"])
        return self._courses[item["course"]]

    def _item(self, e: _Entry, id: str) -> dict:
        """Work named by its id, if it is this adapter's."""
        item = self._items.get((e.command["course"], id))
        if not item:
            raise Refused(f"{id} is not open", "NOT_OPEN")
        if item["route"]["to"] != e.adapter:
            raise Refused(f"{id} is not routed to {e.adapter}", "NOT_ALLOWED")
        return item

    def _actor(self, e: _Entry, route: dict) -> str:
        by, value = _named(e.command["actor"], "actor")
        if by == "id":
            return value
        if (e.adapter, value) not in self._people:
            raise _Hold(route["hold"], "NOT_OPEN", f"no person is linked to {value}")
        return self._people[e.adapter, value]

    def _successor(self, adapter: str, old: dict, occurred: datetime) -> bool:
        """Is there a newer attempt at this work that the adapter has not linked yet?"""
        same = ("course", "activity", "member", "group")
        return any(not i["closed"] and not i["refs"] and i["route"]["to"] == adapter and i["opened"] <= occurred
                   and i["number"] > old["number"] and all(i[k] == old[k] for k in same)
                   for i in self._items.values())

    def _link(self, e: _Entry, ref: str):
        by, id = _named(e.command.get("work"), "work")
        if by != "id":
            raise _invalid("work.link names the work by its id")
        self._course(e)
        item = self._item(e, id)
        key, old = (item["course"], item["id"]), self._links.get((e.adapter, ref))
        if old and old["key"] == key:
            return
        if old and not self._items[old["key"]]["closed"]:
            raise Refused(f"{ref} already names {old['key'][1]}, which is open", "REF_IN_USE")
        if old:
            self._items[old["key"]]["refs"].remove(ref)
        self._links[e.adapter, ref] = {"key": key, "moved": old is not None}
        item["refs"].append(ref)

    def _retry(self, adapter: str):
        """A link is new: the commands that waited for it go on, in order of arrival."""
        waiting = [e for e in self._early if e.adapter == adapter]
        for e in waiting:
            self._early.remove(e)
            try:
                self._answer(e, early=True)
            except Refused as r:
                self._finish(e, self._refusal(e, r.code, str(r), r.details))

    # -- receipts and events

    @staticmethod
    def _accepted(e: _Entry) -> dict: return {"command": e.command["id"], "status": "ACCEPTED"}

    @staticmethod
    def _refusal(e: _Entry, code: str, message: str, details: Optional[dict] = None) -> dict:
        return {"command": e.command["id"], "status": "REFUSED", "code": code, "message": message,
                **({"details": details} if details else {})}

    @staticmethod
    def _translate(e: _Entry, receipt: dict) -> dict:
        """The engine's receipt, without its own positions and with the adapter's id."""
        return {**{k: v for k, v in receipt.items() if k not in ("seq", "nextWakeup")}, "command": e.command["id"]}

    def _finish(self, e: _Entry, receipt: dict):
        """The final receipt; an adapter that was told HELD finds it in its feed."""
        held, e.receipt = e.receipt is not None, receipt
        if held:
            course = e.item["course"] if e.item else e.command.get("course")
            self._feed(e.adapter, {"type": "command.settled", "course": course, "time": encode(self.now),
                                   "cause": self._cause, "data": {"receipt": receipt}})

    def _publish(self, c: _Course):
        """Note what the engine did, and pass each event to those who may see it."""
        for e in c.api.events(after=c.read):
            c.read, to = e["seq"], []
            if e["type"] == "work.opened":
                w = e["data"]["work"]
                route = self.deployment.route(w["kind"], w["activity"], w.get("service"))
                self._items[e["course"], w["id"]] = {
                    "id": w["id"], "course": e["course"], "activity": w["activity"], "member": w["member"],
                    "group": w["group"], "opened": timestamp(w["openedAt"]), "closed": None, "refs": [],
                    "due": timestamp(w["dueAt"]) if w["dueAt"] else None, "route": route, "number": len(self._items)}
                c.open[w["id"]] = self._items[e["course"], w["id"]]
                to = [route["to"]]
            elif e["type"] in WORK:
                item = self._items[e["course"], e["data"]["work"]]
                to = [item["route"]["to"]]
                if e["type"] == "work.closed":
                    item["closed"] = e["data"]["reason"]
                    del c.open[item["id"]]
            else:
                group = "trace" if e["type"].startswith("trace.") else "facts"
                to = [a for a, d in self.deployment.adapters.items() if group in d["observes"]]
            for adapter in to:
                self._feed(adapter, {k: v for k, v in e.items() if k != "seq"})

    def _feed(self, adapter: str, event: dict):
        self._feeds[adapter].append({"seq": len(self._feeds[adapter]) + 1, **event})

    def _own(self, adapter: str, item: dict) -> dict:
        """Add this adapter's references, as they are now, to the work and to the people in it."""
        item["refs"] = list(self._items[item["course"], item["id"]]["refs"])
        inside = {item["member"], *item.get("completeBy", []), *(p for ps in item.get("performers", {}).values() for p in ps)}
        item["people"] = {p: ref for (a, ref), p in self._people.items() if a == adapter and p in inside}
        return item


def _named(value, name) -> Tuple[str, str]:
    """{"id": ...} or {"ref": ...}"""
    if not isinstance(value, dict) or set(value) not in ({"id"}, {"ref"}):
        raise _invalid(f"`{name}` is missing or is not an object with either `id` or `ref`")
    by = next(iter(value))
    return by, _text(value[by], f"{name}.{by}")


def _text(value, name) -> str:
    if not isinstance(value, str) or not value:
        raise _invalid(f"`{name}` is missing or is not text")
    return value


def _invalid(message) -> Refused: return Refused(message, "INVALID_COMMAND")


def _copy(value): return json.loads(json.dumps(value))


def _digest(text: str) -> str: return hashlib.sha256(text.encode()).hexdigest()
