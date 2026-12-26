"""The gateway of the LPMN Engine API (docs/lpmn-api.md): between the adapters and the engine.

One `Gateway` serves the models and courses of one store. It matches references, holds commands that
come too early, removes duplicates, routes work, checks what each adapter may do, and runs the clock.
It uses only the public interface of `CourseApi`, and knows neither the formats of any system nor
what an activity means.

It has no clock and no network. The host authenticates the adapter, passes the time, and calls
`tick` at `next_wakeup`.

What it knows is in the store. Only the models and the running courses are in memory too. Each
command, deadline or expiry is one transaction, finished before anyone gets an answer. If it fails,
nothing of it is stored, and the courses it touched are read from the store again.
"""
from __future__ import annotations

import contextlib
import json
import logging
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml

from lpmn_engine import CourseApi, ModelError, Refused, check_model, read_model
from lpmn_engine import model as M
from lpmn_engine.api import agent_id, encode, schema
from lpmn_engine.expr import EvalError, parse_duration
from lpmn_engine.snapshot import SnapshotError
from lpmn_engine.state import timestamp
from lpmn_config import HOLD_EARLY, ConfigError, DeploymentRules, EngineConfig
from lpmn_store import Store, StoreError, fingerprint, reduced

WORK = ("work.opened", "work.updated", "work.closed")
LINKS = ("work.link", "person.link")
TICK = timedelta(microseconds=1)
MAX_COMMAND = 1 << 20                                                        # bytes of JSON; checked by the host
log = logging.getLogger("lpmn")


class CourseStopped(RuntimeError):
    """The engine failed while it executed this course. What was stored before is intact."""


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
        self.course: Optional[str] = None                                    # if there is one
        self.item: Optional[dict] = None
        self.state = "FINAL"
        self.until: Optional[datetime] = None                                # set while a link is missing
        self.expiry: Tuple[Optional[str], Optional[str]] = (None, None)
        self.receipt: Optional[dict] = None


class _Course:
    """A course in memory, with the model version it was started from."""

    def __init__(self, api: CourseApi, model: str, version: int, rules: DeploymentRules):
        self.api, self.model, self.version, self.rules = api, model, version, rules

    @property
    def name(self) -> str: return self.api.course_id

    @property
    def deadline(self) -> Optional[datetime]:
        return timestamp(self.api.next_wakeup) if self.api.next_wakeup else None


class Gateway:
    def __init__(self, config: EngineConfig, store: Optional[Store] = None):
        """Without a store, everything is kept in memory and lost at the end."""
        self.config, self._store = config, store or Store()
        self.now = self._store.now
        self._live: Dict[str, _Course] = {}
        self._models: Dict[Tuple[str, int], tuple] = {}                      # → model, rules
        self._touched: Dict[str, _Course] = {}                               # changed in this step
        self._at_work: Optional[str] = None                                  # the course that the engine executes
        self._stopped: Set[str] = set()
        self._cause: Optional[str] = None
        self._lock, self._broken = threading.RLock(), False
        self._restore()

    def _restore(self):
        """Read every running course, so that one that cannot go on is found now and not in the middle of a lesson."""
        problems = []
        for row in self._store.courses("RUNNING"):
            try:
                c = self._live[row["name"]] = self._read(row["name"])
                if c.rules.missing:
                    raise ConfigError("its work goes to adapters that are not in the engine configuration", c.rules.missing)
            except (StoreError, SnapshotError, ModelError, ConfigError) as e:
                problems.append(f"the course {row['name']} cannot be restored: {e}")
        if problems:
            raise StoreError("; ".join(problems) + ". Nothing was changed")
        with self._store.transaction():                                      # the grace of an adapter may have changed
            for c in self._live.values():
                self._store.set_wake(c.name, self._wake(c))
        if self.now:                                                         # what waited for a course that had stopped
            for adapter in self.config.adapters:
                self._repeat(lambda: self._retry_all(adapter))

    def _retry_all(self, adapter: str):
        with self._step(self.now):
            self._retry(adapter)

    def _repeat(self, step):
        """Do a step that applies the commands which waited for a link. A course that fails in it is stopped, and
        the step done again without that course."""
        while True:
            try:
                return step()
            except (StoreError, CourseStopped):
                raise
            except Exception as e:
                if not self._at_work:
                    raise
                self._stop(self._at_work, e)

    def _read(self, name: str) -> _Course:
        row = self._store.course(name)
        model, rules = self._model(row["model"], row["version"])
        api = CourseApi.restore(model, name, row["snapshot"], agents=rules.agents, completion=rules.completion)
        return _Course(api, row["model"], row["version"], rules)

    def _model(self, name: str, version: int) -> tuple:
        """A stored version, for a course that has it. It was checked when it was saved or the course was
        started, and a newer engine that is stricter must not stop the course."""
        if (name, version) not in self._models:
            saved = self._store.model(name, version)
            model = read_model(saved["model"])
            self._models[name, version] = model, DeploymentRules(model, saved["rules"], self.config, running=True)
        return self._models[name, version]

    def _get(self, name: str) -> _Course:
        """A course that exists. One that has ended is read when it is asked for, and not kept."""
        if name in self._stopped:
            raise CourseStopped(f"{name} has stopped because of a problem in the engine")
        if name in self._live:
            return self._live[name]
        c = self._read(name)
        if c.api.status == "RUNNING":                            # a failed step had changed it
            self._live[name] = c
        return c

    def close(self): self._store.close()

    # -- for the adapters

    def submit(self, adapter: str, command: dict, at: str) -> dict:
        """A command from `adapter`, arrived at `at`. Sent again, it returns its current receipt."""
        with self._guard(adapter):
            at = self._time(at)
            try:
                command = json.loads(json.dumps(command, allow_nan=False))
                json.dumps(command, ensure_ascii=False).encode()             # no half characters
            except (TypeError, ValueError, RecursionError):
                command = None
            if not isinstance(command, dict) or not isinstance(command.get("id"), str) or not command["id"]:
                return {"command": None, "status": "REFUSED", "code": "INVALID_COMMAND",
                        "message": "a command is a JSON object with an `id`"}
            known = self._store.command(adapter, command["id"])
            if known:
                return known["receipt"] if known["fingerprint"] == fingerprint(command) else {
                    "command": command["id"], "status": "REFUSED", "code": "ID_REUSED",
                    "message": "this id was used for another command"}
            self._run(at)
            step = lambda: self._submit(adapter, command, at)
            return _copy(self._repeat(step) if command.get("type") in LINKS else step())

    def events(self, adapter: str, after: Optional[int] = None, limit: Optional[int] = None) -> List[dict]:
        """The adapter's feed above `after`. Asking for what is after N confirms that N has been
        dealt with; without `after` the feed goes on from the last confirmed position."""
        with self._guard(adapter):
            last, confirmed = self._store.position(adapter)
            if after is None:
                after = confirmed
            elif not 0 <= after <= last:
                raise ValueError(f"the feed of {adapter} goes from 0 to {last}")
            elif after > confirmed:
                with self._step():
                    self._store.confirm(adapter, after)
            out = self._store.feed(adapter, after, limit)
            for e in out:
                if e["type"] == "work.opened":
                    self._own(adapter, e["data"]["work"])
            return out

    def work(self, adapter: str, course: Optional[str] = None, **filters) -> dict:
        """The open work of this adapter, with `kind`, `activity` and `performer` as filters."""
        with self._guard(adapter):
            names = [c["name"] for c in self._store.courses("RUNNING") if course in (None, c["name"]) and c["name"] not in self._stopped]
            items = [self._own(adapter, i) for name in names for i in self._get(name).api.work(**filters)["items"]
                     if self._store.work(name, i["id"])["adapter"] == adapter]
            return {"seq": self._store.position(adapter)[0], "items": items}

    def course(self, adapter: str, course: str) -> dict:
        """The state of a course: only for adapters that observe facts, since it has everyone's results."""
        with self._guard(adapter):
            if "facts" not in self.config.adapters[adapter]["observes"]:
                raise Refused(f"{adapter} does not observe facts", "NOT_ALLOWED")
            if not self._exists(course):
                raise Refused(f"there is no course {course}", "NOT_STARTED")
            c = self._get(course)
            return {**c.api.course(), "version": c.version, "seq": self._store.position(adapter)[0]}

    def courses(self, adapter: str) -> List[dict]:
        """The courses and their status: for adapters that manage them."""
        with self._guard(adapter):
            self._allow(adapter, "manages")
            return [{"course": c["name"], "model": {"name": c["model"], "version": c["version"]}, "status": c["status"],
                     "now": encode(c["now"])} for c in self._store.courses()]

    def models(self, adapter: str) -> List[dict]:
        """The stored models, with the latest version of each."""
        with self._guard(adapter):
            self._allow(adapter, "manages", "authors")
            latest = {m["name"]: m for m in self._store.models()}            # in order of version
            return [{"name": n, "title": about and about["title"], "version": m["version"], "savedAt": m["savedAt"]}
                    for n, m in latest.items() for about in [self._about(n, m["version"])]]

    def model(self, adapter: str, name: str, version: Optional[int] = None) -> dict:
        """The texts of a version, or of the latest, and what `course.start` and `course.enrol` need to be given."""
        with self._guard(adapter):
            self._allow(adapter, "manages", "authors")
            saved = self._store.model(name, version)
            if not saved:
                raise Refused(f"there is no model {name}" + ("" if version is None else f" with version {version}"), "UNKNOWN_MODEL")
            return {**saved, "versions": [{k: m[k] for k in ("version", "savedAt", "savedBy")}
                                          for m in self._store.models() if m["name"] == name],
                    "start": self._about(name, saved["version"])}

    def query(self, adapter: str, path: Tuple[str, ...], given: Dict[str, str]) -> Any:
        """A query by its path and parameters, all of them text, as in the transport binding (§9), such as
        `("courses", name)`. None if there is no such query."""
        def number(k):
            if k in given and not (given[k].isdecimal() and len(given[k]) <= 18):
                raise ValueError(f"`{k}` is not a number")
            return int(given[k]) if k in given else None

        if path == ("events",):
            return self.events(adapter, number("after"), number("limit"))
        if path == ("work",):
            return self.work(adapter, **{k: given[k] for k in ("course", "kind", "activity", "performer") if k in given})
        if path == ("courses",):
            return self.courses(adapter)
        if path == ("models",):
            return self.models(adapter)
        if len(path) == 2 and path[0] == "courses":
            return self.course(adapter, path[1])
        if len(path) == 2 and path[0] == "models":
            return self.model(adapter, path[1], number("version"))
        return None

    def _about(self, name: str, version: int) -> Optional[dict]:
        """None if this engine cannot read the version any more."""
        try:
            model, rules = self._model(name, version)
        except (ModelError, ConfigError):
            return None
        p = model.processes[rules.process]
        fields = lambda fs: {k: {"type": str(f.type), "schema": schema(model, f.type),
                                 "required": f.default is None and not f.type.optional} for k, f in fs.items()}
        provided = lambda kind: fields({k: f for k, f in model.state[kind].items() if f.provided})
        return {"process": p.name, "title": p.title, "description": p.description,
                "roles": {r: {"min": low, "max": high} for r in model.roles for low, high in [p.roles.get(r, (0, None))]},
                "members": provided("member"), "course": provided("course"), "inputs": fields(p.inputs)}

    def _exists(self, course: str) -> bool: return self._store.has_course(course)

    def _allow(self, adapter: str, *permissions: str):
        if not any(self.config.adapters[adapter][p] for p in permissions):
            raise Refused(f"{adapter} does not have the permission `{permissions[-1]}`", "NOT_ALLOWED")

    # -- for the host

    @property
    def broken(self) -> bool:
        """The store failed: nothing more is accepted until the gateway is opened again."""
        return self._broken

    def tick(self, at: str, keep: bool = False) -> Optional[str]:
        """Time has passed. To be called at `next_wakeup`, which it returns. The store has the time of the last
        thing that happened; with `keep` it gets this time also if nothing did."""
        with self._guard():
            now = self._time(at)
            self._run(now)
            if keep:
                with self._step(now):
                    pass
            return self.next_wakeup

    @property
    def next_wakeup(self) -> Optional[str]:
        with self._lock:
            following = self._next()
            return encode(following[0]) if following else None

    # -- safety

    @contextlib.contextmanager
    def _guard(self, adapter: Optional[str] = None):
        with self._lock:
            if self._broken:
                raise StoreError("the store failed: open the gateway again")
            if adapter is not None and adapter not in self.config.adapters:
                raise ValueError(f"unknown adapter {adapter!r}")
            yield

    @contextlib.contextmanager
    def _step(self, now: Optional[datetime] = None):
        """One change: it is stored completely at the end, or leaves no trace."""
        before, self._touched, self._cause, self._at_work = self.now, {}, None, None
        try:
            with self._store.transaction():
                if now:
                    self.now = self._store.now = now
                yield
                for c in self._touched.values():
                    self._save(c)
        except BaseException as e:
            self.now = before
            for name in self._touched:
                self._live.pop(name, None)
            self._broken = self._broken or isinstance(e, StoreError)
            raise
        finally:
            self._cause = None
        for name, c in self._touched.items():
            if c.api.status != "RUNNING":
                self._live.pop(name, None)

    def _save(self, c: _Course):
        self._store.save_course(c.name, c.model, c.version, c.api.status, c.api.now, c.deadline, self._wake(c), c.api.save())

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
        return due and due + max((self._grace(a) for a in self._store.due(c.name, due)), default=timedelta(0))

    def _grace(self, adapter: str) -> timedelta: return self.config.adapters[adapter]["grace"]

    def _next(self) -> Optional[Tuple[datetime, Any]]:
        """The next thing that time does: wake a course, or give up on an early command."""
        found = [(at, name) for at, name in self._store.wakes() if name not in self._stopped][:1]
        early = self._store.expiring()
        return min(found + ([(early["expiry"], early)] if early else []), key=lambda x: x[0], default=None)

    def _run(self, to: datetime):
        """Do all that is due by `to`, in order of time, so that it does not matter how often this is called."""
        while True:
            following = self._next()
            if not following or following[0] > to:
                return
            at, what = following
            if isinstance(what, dict):
                with self._step(at):
                    e = self._entry(what)
                    self._finish(e, self._refusal(e, *e.expiry))
                continue
            try:
                with self._step(at):
                    self._settle(self._get(what))
            except StoreError:
                raise
            except Exception as e:
                self._stop(what, e)

    def _stop(self, course: str, problem: Exception):
        """A bug of the engine stops one course; the others go on."""
        self._stopped.add(course)
        where = problem.__traceback__
        while where.tb_next:
            where = where.tb_next
        log.error("the course %s has stopped: %s in %s, line %s", course, type(problem).__name__,    # without the message,
                  where.tb_frame.f_code.co_filename, where.tb_lineno)                                # which may have someone's data

    def _settle(self, c: _Course, new: Optional[_Entry] = None):
        """Give the engine what it can have by now: commands that were on time first, then the timer.
        `new` has just come, and is kept only if it must wait."""
        self._touched[c.name], self._at_work = c, c.name
        while True:
            due = c.deadline
            queue = [self._entry(row) for row in self._store.queued(c.name)] + ([new] if new else [])
            first = next((e for e in queue if due is None or e.at < due or self._in_grace(e, due)), None)
            if first:
                new = None if first is new else new
                self._apply(c, first, first.at if due is None or first.at < due else due - TICK)
            elif due and self._wake(c) <= self.now:
                c.api.tick(encode(due))
                self._publish(c)
            else:
                break
        if new:
            self._keep(new, "QUEUED", {"command": new.command["id"], "status": "HELD", "until": encode(self._wake(c)),
                                       "message": "the course waits for work that may still arrive in its grace period"})

    def _in_grace(self, e: _Entry, due: datetime) -> bool:
        """It comes after the deadline of its own work, but happened before it (§7)."""
        if not e.item or e.item["closed_reason"] or e.item["due_at"] != due or e.occurred > due:
            return False
        grace = self._grace(e.item["adapter"])
        return bool(grace) and e.arrived <= due + grace

    # -- commands

    def _submit(self, adapter: str, command: dict, at: datetime) -> dict:
        with self._step(at):
            e = _Entry(adapter, command, at)
            self._cause = f"{adapter}/{command['id']}"
            try:
                self._accept(e)
            except Refused as r:
                self._finish(e, self._refusal(e, r.code, str(r), r.details))
        return e.receipt

    def _entry(self, row: dict) -> _Entry:
        """A command that was held, as it is in the store."""
        e = _Entry(row["adapter"], row["content"], row["arrived_at"])
        e.at, e.occurred, e.course, e.state, e.receipt = row["applied_at"], row["occurred_at"], row["course"], row["state"], row["receipt"]
        e.until, e.expiry = row["expiry"], (row["expiry_code"], row["expiry_message"])
        e.item = self._store.work(row["course"], row["work"]) if row["work"] else None
        return e

    def _keep(self, e: _Entry, state: str, receipt: dict):
        """Store where the command has got to. Once it is settled, nothing that it says is kept, unless it belongs to a course.
        The receipt of model.save stays: it says nothing of anyone."""
        e.state, e.receipt = state, receipt
        erased = state == "FINAL" and not e.course
        self._store.save_command({
            "adapter": e.adapter, "id": e.command["id"], "content": None if erased else e.command, "fingerprint": fingerprint(e.command),
            "arrived_at": e.arrived, "applied_at": e.at, "occurred_at": e.occurred, "course": e.course,
            "work": e.item["id"] if e.item else None, "state": state, "expiry": e.until, "expiry_code": e.expiry[0],
            "expiry_message": e.expiry[1], "receipt": reduced(receipt) if erased and e.command.get("type") != "model.save" else receipt})

    def _accept(self, e: _Entry):
        c, type_ = e.command, e.command.get("type")
        unknown = set(c) - {"id", "type", "course", "work", "actor", "agent", "occurredAt", "data"}
        if unknown:
            raise _invalid(f"a command has no {', '.join(sorted(unknown))}")
        agent_id(c)                                                          # wrong, it is refused now and not after being held
        if "occurredAt" in c:
            try:
                e.occurred = timestamp(_text(c["occurredAt"], "occurredAt"))
            except EvalError as x:
                raise _invalid(str(x)) from x
        if "course" in c and self._exists(_text(c["course"], "course")):
            e.course = c["course"]
        if type_ in LINKS:
            data = c.get("data")
            if not isinstance(data, dict) or set(data) != ({"ref"} if type_ == "work.link" else {"person", "ref"}):
                raise _invalid(f"the data of {type_} is " + ("`ref`" if type_ == "work.link" else "`person` and `ref`"))
            ref = _text(data["ref"], "ref")
            if type_ == "work.link":
                self._link(e, ref)
            else:
                person = _text(data["person"], "person")
                known = self._store.person(e.adapter, ref)
                if known not in (None, person):
                    raise Refused(f"{ref} is linked to another person", "REF_IN_USE")
                if not known:
                    self._store.link_person(e.adapter, ref, person)
            self._finish(e, self._accepted(e))
            return self._retry(e.adapter)
        if type_ == "model.save":
            self._allow(e.adapter, "authors")
            return self._save_model(e)
        if type_ in ("course.start", "course.enrol"):
            self._allow(e.adapter, "manages")
            return self._start(e) if type_ == "course.start" else self._enqueue(e, self._course(e))
        if type_ not in ("work.contribute", "work.complete", "work.fail"):
            raise _invalid(f"unknown command type {type_!r}")
        self._answer(e)

    def _save_model(self, e: _Entry):
        data = e.command.get("data")
        if set(e.command) & {"course", "work", "actor"} or not isinstance(data, dict) or not {"model"} <= set(data) <= {"model", "rules"}:
            raise _invalid("the data of model.save is `model` and, if wanted, `rules`, and it names no course, work or actor")
        given = {k: _text(v, f"data.{k}") for k, v in data.items()}
        model, warnings = checked_model(given["model"])
        made = {} if "rules" in given else {"rules": self._default_rules(model, e.adapter)}
        texts = {**given, **made}
        checked_rules(model, texts["rules"], self.config)
        version, new = self._store.save_model(model.name, texts["model"], texts["rules"], encode(self.now), e.adapter, warnings)
        self._finish(e, {**self._accepted(e), "model": {"name": model.name, "version": version, "new": new}, "warnings": warnings, **made})

    def _default_rules(self, model: M.Model, adapter: str) -> str:
        """The rules of a model that was sent without any (docs/lpmn-api.md §8, Default rules)."""
        root, latest = _root(model), self._store.model(model.name)
        if latest:
            course = _course_of_default_rules(latest["rules"], adapter)
            if course is None:
                raise _no_default_rules(f"the latest version of {model.name} has rules of its own, which would be lost: send `rules`")
            if course == root:
                return latest["rules"]                                       # written differently, they would make a new version
        name = yaml.safe_dump(adapter, default_style='"', allow_unicode=True, width=float("inf")).strip()
        return yaml.safe_dump({"course": root}) + f"routes:\n  - {{ to: {name} }}\n"

    def _course(self, e: _Entry) -> _Course:
        name = _text(e.command.get("course"), "course")
        if not self._exists(name):
            raise Refused(f"there is no course {name}", "NOT_STARTED")
        return self._get(name)

    def _start(self, e: _Entry):
        name, data = _text(e.command.get("course"), "course"), e.command.get("data")
        if self._store.is_taken(name):
            raise Refused(f"{name} has already started", "ALREADY_STARTED")
        if not isinstance(data, dict) or not isinstance(data.get("model"), dict) or not {"name"} <= set(data["model"]) <= {"name", "version"}:
            raise _invalid("`data.model` is missing or is not an object with `name` and, if needed, `version`")
        if "process" in data:
            raise _invalid("the process is the one in the deployment rules of the model")
        wanted, version = _text(data["model"]["name"], "data.model.name"), data["model"].get("version")
        if version is not None and (isinstance(version, bool) or not isinstance(version, int)):
            raise _invalid("`data.model.version` is not an integer")
        version, model, rules = self._for_new_course(wanted, version)
        c = _Course(CourseApi(model, name, agents=rules.agents, completion=rules.completion), wanted, version, rules)
        receipt = c.api.submit({"id": self._cause, "type": "course.start", "data": {
            "process": rules.process, **{k: v for k, v in data.items() if k != "model"}}}, encode(self.now))
        if receipt["status"] == "ACCEPTED":                                  # otherwise there is no course
            e.course, self._live[name] = name, c
            self._touched[name] = c
            self._save(c)                                                    # what follows refers to it
            self._publish(c)
        self._finish(e, self._translate(e, receipt))

    def _for_new_course(self, name: str, version: Optional[int]) -> tuple:
        """The version with its model and rules, checked by the rules of this engine and for the adapters of today."""
        try:
            saved = self._store.model(name, version)
        except OverflowError:                                                # no database has such a number
            saved = None
        if not saved:
            raise Refused(f"there is no model {name}" + ("" if version is None else f" with version {version}"), "UNKNOWN_MODEL")
        model, _ = checked_model(saved["model"])
        return saved["version"], model, checked_rules(model, saved["rules"], self.config)

    def _answer(self, e: _Entry, early: bool = False):
        """Find the work and the person, then queue the command; or hold it while a link is missing."""
        try:
            course = self._resolve(e, early)
        except _Hold as h:
            return self._wait(e, h)
        e.until, e.at = None, self.now
        self._enqueue(e, self._get(course))

    def _wait(self, e: _Entry, h: _Hold):
        e.until, e.expiry = e.arrived + h.time, (h.code, str(h))
        if e.until <= self.now:
            raise Refused(str(h), h.code)
        self._keep(e, "WAITING_FOR_LINK", {"command": e.command["id"], "status": "HELD", "message": str(h), "until": encode(e.until)})

    def _enqueue(self, e: _Entry, c: _Course):
        e.course = c.name
        self._settle(c, e)

    def _apply(self, c: _Course, e: _Entry, at: datetime):
        command = {k: e.command[k] for k in ("type", "data", "agent") if k in e.command}
        try:
            if e.item is not None:
                try:
                    self._resolve(e)                                         # the work may have ended meanwhile
                except _Hold as h:
                    return self._wait(e, h)
                command["work"] = {"id": e.item["id"]}
                if "actor" in e.command:
                    command["actor"] = {"id": self._actor(e, e.item["hold"])}
        except Refused as r:
            return self._finish(e, self._refusal(e, r.code, str(r), r.details))
        receipt = c.api.submit({"id": f"{e.adapter}/{e.command['id']}", **command}, encode(at))
        self._publish(c)
        self._finish(e, self._translate(e, receipt))

    # -- references

    def _resolve(self, e: _Entry, early: bool = False) -> str:
        """Set `e.item`, and return its course. `early`: the command was held, so the time of its route counts now."""
        by, value = _named(e.command.get("work"), "work")
        if "actor" in e.command:
            _named(e.command["actor"], "actor")
        if not isinstance(e.command.get("data", {}), dict):
            raise _invalid("`data` is not an object")
        link = None
        if by == "ref":
            link = self._store.link(e.adapter, value)
            if not link:
                raise _Hold(self._longest_hold(e.adapter), "NOT_OPEN", f"no work is linked to {value}")
            item = self._store.work(link["course"], link["work"])
            if e.command.get("course", item["course"]) != item["course"]:
                raise _invalid(f"{value} is work of another course")
        else:
            self._course(e)
            item = self._item(e, value)
        hold = item["hold"]
        if link and item["closed_reason"]:
            if self._store.successor(item, e.occurred):
                raise _Hold(hold, "CLOSED", f"{item['id']} has ended, and its next attempt is not linked yet")
        elif link and link["moved"] and e.occurred < item["opened_at"]:
            raise Refused(f"it happened before {item['id']} opened", "STALE")
        if early and not item["closed_reason"] and e.arrived + hold <= self.now:
            raise Refused(f"it came more than {encode(hold)} before its link", "NOT_OPEN")
        e.item, e.course = item, item["course"]
        if "actor" in e.command:
            self._actor(e, hold)
        return item["course"]

    def _longest_hold(self, adapter: str) -> timedelta:
        """The reference alone does not tell the course, so the longest time that any running course gives."""
        return max((c.rules.longest_hold(adapter) for c in self._live.values()), default=parse_duration(HOLD_EARLY))

    def _item(self, e: _Entry, id: str) -> dict:
        """Work named by its id, if it is this adapter's."""
        item = self._store.work(e.command["course"], id)
        if not item:
            raise Refused(f"{id} is not open", "NOT_OPEN")
        if item["adapter"] != e.adapter:
            raise Refused(f"{id} is not routed to {e.adapter}", "NOT_ALLOWED")
        return item

    def _actor(self, e: _Entry, hold: timedelta) -> str:
        by, value = _named(e.command["actor"], "actor")
        if by == "id":
            return value
        person = self._store.person(e.adapter, value)
        if person is None:
            raise _Hold(hold, "NOT_OPEN", f"no person is linked to {value}")
        return person

    def _link(self, e: _Entry, ref: str):
        by, id = _named(e.command.get("work"), "work")
        if by != "id":
            raise _invalid("work.link names the work by its id")
        self._course(e)
        item, old = self._item(e, id), self._store.link(e.adapter, ref)
        if old and (old["course"], old["work"]) == (item["course"], item["id"]):
            return
        if old and not self._store.work(old["course"], old["work"])["closed_reason"]:
            raise Refused(f"{ref} already names {old['work']}, which is open", "REF_IN_USE")
        self._store.set_link(e.adapter, ref, item["course"], item["id"])

    def _retry(self, adapter: str):
        """A link is new: the commands that waited for it go on, in order of arrival."""
        for row in self._store.waiting(adapter):
            e = self._entry(row)
            try:
                self._answer(e, early=True)
            except CourseStopped:
                continue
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
        held = e.receipt is not None
        e.until, e.expiry = None, (None, None)
        self._keep(e, "FINAL", receipt)
        if held:
            self._store.add_to_feed(e.adapter, e.course, body={"type": "command.settled", "course": e.course, "time": encode(self.now),
                                                               "cause": self._cause, "data": {"receipt": receipt}})

    def _publish(self, c: _Course):
        """Note what the engine did, and pass each event to those who may see it."""
        for f in c.api.take_fragments():
            self._store.add_fragment(c.name, f)
        for e in c.api.take_events():
            if e["type"] == "course.started":
                e["data"]["model"] = {"name": c.model, "version": c.version}
            at, n = timestamp(e["time"]), e.pop("seq")
            self._store.add_log(c.name, n, at, e["type"], e["cause"], e)
            if e["type"] == "work.opened":
                w = e["data"]["work"]
                route = c.rules.route(w["kind"], w["activity"], w["service"])
                self._store.open_work({"course": c.name, "id": w["id"], "activity": w["activity"], "member": w["member"], "group": w["group"],
                                       "kind": w["kind"], "adapter": route["to"], "hold": route["hold"],
                                       "opened_at": timestamp(w["openedAt"]), "due_at": timestamp(w["dueAt"]) if w["dueAt"] else None})
                to = [route["to"]]
            elif e["type"] in WORK:
                to = [self._store.work(c.name, e["data"]["work"])["adapter"]]
                if e["type"] == "work.closed":
                    self._store.close_work(c.name, e["data"]["work"], e["data"]["reason"])
            else:
                group = "trace" if e["type"].startswith("trace.") else "facts"
                to = [a for a, d in self.config.adapters.items() if group in d["observes"]]
            for adapter in to:
                self._store.add_to_feed(adapter, c.name, n)

    def _own(self, adapter: str, item: dict) -> dict:
        """Add this adapter's references, as they are now, to the work and to the people in it."""
        item["refs"] = self._store.refs(item["course"], item["id"])
        inside = {item["member"], *item.get("completeBy", []), *(p for ps in item.get("performers", {}).values() for p in ps)} - {None}
        item["people"] = self._store.people_refs(adapter, inside)
        return item


def checked_model(text: str) -> Tuple[M.Model, List[dict]]:
    """The model of a text, and the warnings. Refused if it breaks a rule of this engine."""
    model, issues = check_model(text)
    problems = [i.as_json() for i in issues]
    errors = [str(i) for i in issues if i.severity == "ERROR"]
    if errors:
        raise Refused(f"the model has {len(errors)} problems, such as: {errors[0]}", "INVALID_MODEL", problems=problems)
    return model, problems


def checked_rules(model: M.Model, text: str, config: EngineConfig) -> DeploymentRules:
    try:
        return DeploymentRules(model, text, config)
    except ConfigError as e:
        raise Refused(str(e), "INVALID_RULES", problems=e.problems) from e


def _root(model: M.Model) -> str:
    """The only process that no other process of the model uses."""
    used = {name for p in model.processes.values() for a in M.activities(p.sequence)
            for name in (a.calls, a.adaptive and a.adaptive.fallback)}
    candidates = [name for name in model.processes if name not in used]
    if len(candidates) != 1:
        found = f"several processes can be the course ({', '.join(candidates)})" if candidates else "every process is used by another one"
        raise _no_default_rules(f"{found}: send `rules` that name the course")
    return candidates[0]


def _course_of_default_rules(text: str, adapter: str) -> Optional[str]:
    """The root process, if these rules say no more than the default rules of this adapter do."""
    try:
        rules = M.load_yaml(text)
    except ModelError:                                                       # an older engine may have accepted it
        return None
    if isinstance(rules, dict) and set(rules) == {"course", "routes"} and rules["routes"] == [{"to": adapter}]:
        return rules["course"]
    return None


def _no_default_rules(message: str) -> Refused: return Refused(message, "INVALID_RULES", problems=[message])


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
