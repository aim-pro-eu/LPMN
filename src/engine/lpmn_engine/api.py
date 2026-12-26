"""The engine side of the LPMN Engine API (docs/lpmn-api.md): JSON messages in, JSON messages out.

One `CourseApi` is one course. Its only caller is the gateway, or a host that plays its part: it
passes the time, and names work and people by their LPMN ids. Adapters, references, routes and
grace periods are the gateway's business.

`save` gives the state as JSON, and `restore` makes a course of it. A host that stores the state, the
new events (`take_events`) and the receipt together therefore never has one without the others.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from . import expr as X
from . import model as M
from . import progress, snapshot
from .engine import ActivityFrame, ChoiceFrame, Engine, ForEachFrame
from .expr import ElementRef, EvalError, LSet
from .types import ELEMENTS, ENUMERATIONS
from .state import UNSET, Artifact, Group, Human, Prerequisite, Refused, timestamp

KINDS = {"PEOPLE": "PERFORM", "AGENTS": "AGENT", "SERVICE": "SERVICE", "FRAGMENT": "GENERATE"}

# runtime log (§1.10) → event type; everything not listed is trace
EVENTS = {"WORK_OPENED": "work.opened", "WORK_UPDATED": "work.updated", "WORK_CLOSED": "work.closed",
          "PERSON_ENROLLED": "person.enrolled", "GROUP_FORMED": "group.formed",
          "ARTIFACT_PRODUCED": "artifact.produced", "STATE_UPDATED": "state.changed",
          "EVIDENCE_RECORDED": "evidence.recorded"}


# ------------------------------------------------------------------------------- values as JSON

def encode(v: Any) -> Any:
    """Runtime value → JSON. People, groups and artifacts become their ids; new ones, their content."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, Human):
        return v.id
    if isinstance(v, Artifact):
        return v.id or {**encode(v.attributes), **({"content": v.content} if v.content else {})}
    if isinstance(v, Group):
        return v.id or {"label": v.label, "members": encode(v.members),
                        **{k: x.label if isinstance(x, Group) and not x.id else encode(x)
                           for k, x in v.attributes.items() if x is not UNSET}}
    if isinstance(v, (LSet, list, tuple)):
        return [encode(x) for x in v]
    if isinstance(v, dict):
        return {k: encode(x) for k, x in v.items()}
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(v, timedelta):
        return f"{v.total_seconds():f}".rstrip("0").rstrip(".") + "s"
    if isinstance(v, ElementRef):
        return "@" + v.name
    if isinstance(v, Prerequisite):
        return v.goal or v.index
    raise TypeError(f"no JSON form for {v!r}")


def schema(model: M.Model, t: M.Type, create: bool = False, given=()) -> dict:
    """JSON Schema of a value as `Intake` takes it. `create`: artifacts and groups are new ones.

    `x-lpmn-type` marks an id: it names a `Human`, a `Group`, an `Artifact` or a type of artifact.
    """
    def one(base):
        simple = {"Bool": {"type": "boolean"}, "Int": {"type": "integer"}, "Real": {"type": "number"},
                  "String": {"type": "string"}, "Timestamp": {"type": "string", "format": "date-time"},
                  "Duration": {"type": "string", "pattern": f"^{X.DURATION_RE.pattern}$"},
                  "Human": {"type": "string", "description": "id of a person", "x-lpmn-type": "Human"},
                  "Artifact": {"type": "string", "description": "id of an artifact", "x-lpmn-type": "Artifact"}}
        if base in simple:
            return simple[base]
        if base == "Group":
            if not create:
                return {"type": "string", "description": "id of a group", "x-lpmn-type": "Group"}
            attributes = {k: schema(model, f.type) for k, f in model.state["group"].items()}
            for k, f in model.state["group"].items():
                if f.type.base == "Group":
                    attributes[k]["description"] = "id of a group, or label of one in the same output"
            return {"type": "object", "required": ["members"], "additionalProperties": False, "properties": {
                "label": {"type": "string"}, "members": schema(model, M.Type("Human", True)), **attributes}}
        if base in model.artifact_types:
            if not create:
                return {"type": "string", "description": f"id of a {base}", "x-lpmn-type": base}
            fields = model.artifact_types[base]
            return {"type": "object", "additionalProperties": False,
                    "properties": {"content": {"type": "string", "format": "uri"},
                                   **{k: schema(model, f.type) for k, f in fields.items()}},
                    "required": [k for k, f in fields.items()
                                 if not f.type.optional and not f.type.is_set and k not in given]}
        if base in ELEMENTS:
            return {"type": "string", "pattern": "^@", "description": f"@ and the name of a {base}"}
        return {"type": "string", "enum": list(model.roles if base == "Role" else ENUMERATIONS[base])}
    s = {"type": "array", "items": one(t.base)} if t.is_set else dict(one(t.base))
    if t.optional:
        s["type"] = [s["type"], "null"]
        if "enum" in s:
            s["enum"] = [*s["enum"], None]
    return s


# ---------------------------------------------------------------------------------------- course

class CourseApi:
    def __init__(self, model: M.Model, course: str, agents: Optional[Dict[str, int]] = None,
                 completion: Optional[dict] = None):
        self.model, self.course_id = model, course
        self.engine = Engine(model, agents=agents, completion=completion)
        self._feed: List[dict] = []
        self._before = 0                                                     # events from before the course was restored
        self._receipts: Dict[str, tuple] = {}
        self._logged = 0
        self._opened: Dict[str, dict] = {}                                   # items as they were when opened
        self.engine.on_work_opened = self._open

    def _open(self, id: str, frame):
        item = self._opened[id] = self._item(id, frame)
        if item["kind"] == "GENERATE":
            frame.shown = item["input"]["state"]                             # it stays as it is while the generator works (runtime §3.8)

    def save(self) -> dict:
        """The live state, as JSON. Events and receipts are not in it: whoever saves the state keeps those."""
        return {**snapshot.save(self.engine), "seq": self.seq}

    @classmethod
    def restore(cls, model: M.Model, course: str, saved: dict, **config) -> "CourseApi":
        """The course as it was when saved. `model` and `config` must be the ones it was created with."""
        api = cls(model, course, **config)
        rest = dict(saved)
        api._before = rest.pop("seq", 0)
        snapshot.restore(api.engine, rest)
        return api

    # -- commands

    def submit(self, command: dict, at: str) -> dict:
        """Apply one command that arrived at `at`. Timers due by then fire first.

        The same command again returns the same receipt and does nothing.
        """
        try:
            command = json.loads(json.dumps(command, allow_nan=False))
        except (TypeError, ValueError):
            command = None
        if not isinstance(command, dict) or not isinstance(command.get("id"), str) or not command["id"]:
            return {"command": None, "status": "REFUSED", "code": "INVALID_COMMAND",
                    "message": "a command is a JSON object with an `id`", "seq": self.seq}
        id = command["id"]
        if id in self._receipts:
            known, receipt = self._receipts[id]
            return dict(receipt) if known == command else {
                "command": id, "status": "REFUSED", "code": "ID_REUSED", "seq": self.seq,
                "message": "this id was used for another command"}
        self._advance(_time(at))
        receipt = {"command": id, "status": "ACCEPTED"}
        try:
            self._apply(command, at)
        except Refused as e:
            receipt.update(status="REFUSED", code=e.code, message=str(e))
            if e.details:
                receipt["details"] = e.details
        self._publish(id)
        receipt.update(seq=self.seq, nextWakeup=self.next_wakeup)
        self._receipts[id] = (command, receipt)
        return dict(receipt)

    def tick(self, at: str) -> dict:
        """Time has passed. To be called at `nextWakeup`."""
        self._advance(_time(at))
        return {"seq": self.seq, "nextWakeup": self.next_wakeup}

    def _advance(self, at: datetime):
        """Clocks of different machines may disagree a little; the course never goes back in time."""
        if self.engine.status == "RUNNING" and at > self.engine.now:
            self.engine.advance(encode(at))
            self._publish(None)

    def _apply(self, c: dict, at: str):
        type_, data = c.get("type"), c.get("data", {})
        if type_ not in COMMANDS:
            raise Refused(f"unknown command type {type_!r}", "INVALID_COMMAND")
        _shape(data, dict, "data")
        unknown = set(data) - set(COMMANDS[type_])
        if unknown:
            raise Refused(f"{type_} has no {', '.join(sorted(unknown))}", "INVALID_COMMAND")
        if type_ == "course.start":
            return self._course_start(data, at)
        agent_id(c)
        getattr(self, "_" + type_.replace(".", "_"))(c, data)

    def _course_start(self, d, at):
        _shape(d.get("process"), str, "process")
        people = _shape(d.get("people"), dict, "people")
        for role, ids in people.items():
            _strings(ids, f"people.{role}")
        for key in ("members", "course", "inputs"):
            _shape(d.get(key, {}), dict, key)
        for p, values in d.get("members", {}).items():
            _shape(values, dict, f"members.{p}")
        self.engine.start(d["process"], people, members=d.get("members"), course=d.get("course"),
                          inputs=d.get("inputs"), now=encode(timestamp(at)))

    def _course_enrol(self, c, d):
        self.engine.add_person(_shape(d.get("person"), str, "person"), _strings(d.get("roles"), "roles"),
                               _shape(d.get("attributes", {}), dict, "attributes"))

    def _work_contribute(self, c, d):
        work, kind = self._target(c)
        if kind not in ("PERFORM", "AGENT"):
            raise Refused(f"{work} is answered in one step, with work.complete", "INVALID_COMMAND")
        outputs = _shape(d.get("outputs"), dict, "outputs")
        if not outputs:
            raise Refused("no outputs", "INVALID_COMMAND")
        self.engine.contribute(work, outputs, self._actor(c, kind), self._agent(c, kind))

    def _work_complete(self, c, d):
        work, kind = self._target(c)
        outputs, agent = _shape(d.get("outputs", {}), dict, "outputs"), self._agent(c, kind)
        if kind in ("PERFORM", "AGENT"):
            return self.engine.complete(work, outputs, self._actor(c, kind), agent)
        if kind == "SERVICE":
            return self.engine.service_succeeded(work, outputs)
        name = "option" if kind == "CHOOSE" else "process"
        extra = [k for k in outputs if k != name]
        if extra:
            raise Refused(f"{work} accepts only `{name}`", "INVALID_VALUE", problems={k: "unknown" for k in extra})
        if outputs.get(name) is None:
            raise Refused(f"still to hand in: {name}", "INCOMPLETE", missing=[name])
        if kind == "CHOOSE":
            self.engine.choose(work, outputs["option"], self._actor(c, kind))
        else:
            self.engine.provide_fragment(self.engine.work[work].instance.id, outputs["process"], agent)

    def _work_fail(self, c, d):
        work, kind = self._target(c)
        code, message = _shape(d.get("code"), str, "code"), _shape(d.get("message", ""), str, "message")
        detail, agent = f"{code}: {message}" if message else code, self._agent(c, kind)
        if kind == "SERVICE":
            self.engine.service_failed(work, detail)
        elif kind == "AGENT":
            actor = self._actor(c, kind)
            if actor not in self.engine.work[work].instance.agents:
                raise Refused(f"{actor} does not do {work}", "NOT_ALLOWED")
            self.engine.agent_failed(work, detail, agent)
        elif kind == "GENERATE":
            self.engine.generation_failed(self.engine.work[work].instance.id, detail, agent)
        else:
            raise Refused("the work of people does not fail", "NOT_ALLOWED")

    def _target(self, c):
        if self.engine.status != "RUNNING":
            raise Refused(f"the course is {self.engine.status}",
                          "NOT_STARTED" if self.engine.status == "CREATED" else "COURSE_ENDED")
        work = _shape(_shape(c.get("work"), dict, "work").get("id"), str, "work.id")
        frame = self.engine._open(work)
        return work, self._kind(frame)

    def _actor(self, c, kind) -> str:
        """Who did the work. It may be left out if only one agent profile can have done it (API §4)."""
        if "actor" not in c and kind == "AGENT":
            profiles = self.engine.work[c["work"]["id"]].instance.agents
            if len(profiles) == 1:
                return profiles[0]
        return _shape(_shape(c.get("actor"), dict, "actor").get("id"), str, "actor.id")

    def _agent(self, c, kind) -> Optional[str]:
        """Who did the work, if it was done for an agent profile (API §4)."""
        agent = agent_id(c)
        if agent is not None and kind not in ("AGENT", "GENERATE"):
            if kind != "PERFORM" or self._actor(c, kind) not in self.engine.work[c["work"]["id"]].instance.agents:
                raise Refused("`agent` is only for work that is done for an agent profile", "INVALID_COMMAND")
        return agent

    # -- events

    @property
    def seq(self) -> int: return self._before + len(self._feed)

    @property
    def status(self) -> str: return self.engine.status

    @property
    def now(self) -> Optional[datetime]: return self.engine.now

    @property
    def next_wakeup(self) -> Optional[str]:
        return encode(self.engine.next_timer()) if self.engine.status == "RUNNING" else None

    def events(self, after: int = 0, limit: Optional[int] = None) -> List[dict]:
        """The events with `seq` above `after`, in order."""
        if after < self._before:
            raise ValueError(f"the events up to {self._before} are from before the course was restored")
        chunk = self._feed[after - self._before:]
        return json.loads(json.dumps(chunk if limit is None else chunk[:limit]))

    def take_events(self) -> List[dict]:
        """The events since the last time, for a caller that stores them and the receipts: they are then forgotten here."""
        out = self.events(after=self._before)
        self._before, self._feed, self._logged = self.seq, [], 0
        self.engine.history.clear()
        self._receipts.clear()
        return out

    def take_fragments(self) -> List[dict]:
        """The generated processes since the last time, refused ones included, for a caller that stores them (runtime §1.8)."""
        out = [{"instance": f.instance, "iteration": f.iteration, "attempt": f.attempt, "process": f.process,
                "input": {"state": f.state, "uses": [_artifact(a) if isinstance(a, Artifact) else encode(a) for a in f.uses]},
                "validation": {"valid": f.valid, "issues": [i.as_json() for i in f.issues]}, "status": f.status,
                "generator": f.generator, "agentId": f.agent_id, "createdAt": encode(f.created_at)} for f in self.engine.generated]
        self.engine.generated.clear()
        return out

    def _publish(self, cause: Optional[str]):
        """Turn what the engine logged since the last call into numbered events."""
        eng = self.engine
        for e in eng.history[self._logged:]:
            type_, data = EVENTS.get(e.action), {"target": e.target, **encode(e.details)}
            if e.action in ("PROCESS_STARTED", "PROCESS_ENDED") and e.target == eng.root.id:
                type_ = "course.started" if e.action == "PROCESS_STARTED" else "course.ended"
            elif e.action == "WORK_OPENED":
                data = {"work": self._opened.pop(e.target)}
            elif e.action in ("WORK_UPDATED", "WORK_CLOSED"):
                data["work"] = data.pop("target")
            elif e.action == "ARTIFACT_PRODUCED":
                data = _artifact(eng.artifacts[e.target])
            elif e.action == "GROUP_FORMED":
                data = {"group": data.pop("target"), **data}
            elif e.action in ("STATE_UPDATED", "EVIDENCE_RECORDED"):
                data["source"] = data.pop("target")
                if data.get("operator") == "ADD":                              # a growing set is not repeated
                    data = {k: v for k, v in data.items() if k not in ("old", "new")}
            if e.actor:
                data["actor"] = e.actor
            if e.agent_id:
                data["agentId"] = e.agent_id
            self._feed.append({"seq": self.seq + 1, "type": type_ or "trace." + e.action.lower(),
                               "course": self.course_id, "time": encode(e.at), "cause": cause, "data": data})
        self._logged = len(eng.history)

    # -- queries

    def work(self, kind: Optional[str] = None, activity: Optional[str] = None,
             performer: Optional[str] = None) -> dict:
        """The open work items, and the position in the feed they are valid for."""
        items = [self._item(w, f) for w, f in self.engine.work.items()]
        return {"seq": self.seq, "items": [
            i for i in items if kind in (None, i["kind"]) and activity in (None, i["activity"])
            and (performer is None or any(performer in ps for ps in i["performers"].values()))]}

    def course(self) -> dict:
        eng = self.engine
        people = eng.root.people if eng.root else {}
        return {"seq": self.seq, "course": self.course_id, "model": self.model.name, "status": eng.status,
                "error": encode(eng.root.error) if eng.root and eng.root.error else None,
                "now": encode(eng.now), "nextWakeup": self.next_wakeup, "people": encode(people),
                "outputs": encode(eng.root.outputs) if eng.root else {},
                "state": {"course": encode(eng.course.attributes),
                          "members": {h.id: {**encode(h.attributes), "mastery": dict(h.mastery)}
                                      for h in eng.humans.values()},
                          "groups": {g.id: {"label": g.label, "members": encode(g.members), **encode(g.attributes)}
                                     for g in eng.groups.values()}},
                # api §2, *The state of a course*
                "competences": [{"name": n, "title": self.model.competence_titles.get(n)} for n in self.model.competences],
                "progress": progress.progress(eng), "runs": encode(progress.runs(eng)),
                "artifactTypes": [{"name": n, "title": self.model.artifact_type_titles.get(n), "attributes": list(fields)}
                                  for n, fields in self.model.artifact_types.items()],
                "artifacts": [_artifact(a) for a in eng.artifacts.values()]}      # in the order recorded

    # -- work items

    @staticmethod
    def _kind(frame) -> str:
        return "CHOOSE" if isinstance(frame, ChoiceFrame) else KINDS[frame.instance.waiting_for]

    def _item(self, id: str, frame) -> dict:
        kind, eng, node = self._kind(frame), self.engine, frame.node
        item = {"id": id, "course": self.course_id, "kind": kind, "activity": node.name, "title": node.title,
                "description": node.description, "member": encode(frame.member), "group": encode(frame.group),
                "dueAt": encode(due(frame)),
                # what does not apply to the kind stays empty (API §3, The keys)
                "uses": [], "resources": [], "agents": [], "capabilities": {}, "completeBy": [], "contributeBy": [],
                "doneBy": [], "outputs": {}, "service": None, "input": None, "state": None}
        if kind == "CHOOSE":
            c = frame.choice
            return {**item, "attempt": 1, "performers": {"CHOOSER": encode(c.choosers)},
                    "completeBy": encode(c.choosers), "openedAt": encode(c.offered_at),
                    "accepts": {"option": {"type": "String", "required": True,
                                           "schema": {"type": "string", "enum": c.options}}}}
        i = frame.instance
        item.update(attempt=i.attempt, performers=encode(i.assignments), agents=i.agents,
                    capabilities=self._capabilities(i.agents),
                    uses=[_artifact(a) if isinstance(a, Artifact) else encode(a) for a in i.uses],
                    resources=[{"name": r, **{k: v for k, v in eng.model.resources[r].items()
                                              if k in ("type", "title", "uri", "description")}}
                               for r in node.resources],
                    openedAt=encode(i.started_at))
        outputs = {k: {"type": str(f.type), "required": not f.type.optional,
                       "schema": schema(eng.model, f.type, True, getattr(f, "given", ()))}
                   for k, f in eng.model.outputs_of(node).items()}
        if kind == "GENERATE":
            spec = node.adaptive
            item["openedAt"] = encode(frame.asked_at)
            item["accepts"] = {"process": {"type": "Process", "required": True, "schema": {"type": "object"}}}
            item["input"] = {"generator": spec.generator, "iteration": frame.iteration,
                             "maxIterations": spec.max_iterations, "goals": self._goals(frame),
                             "constraints": spec.constraints, "performers": encode(i.assignments),
                             "outputs": {k: o["type"] for k, o in outputs.items()},
                             "state": self._generator_state(frame) if frame.shown is None else frame.shown}
            item["capabilities"] = self._capabilities([*i.agents, *([spec.generator] if spec.generator else [])])
            return item
        item["accepts"] = outputs
        if kind == "SERVICE":
            item["service"], item["input"] = node.invokes, encode(frame.arguments_sent)
            return item
        item["outputs"], item["doneBy"] = encode(i.outputs), list(i.done_by)
        if kind == "PERFORM":
            item["completeBy"] = encode(eng.policy.completers(i))
            item["contributeBy"] = encode(eng.policy.contributors(i))
        else:
            item["completeBy"] = item["contributeBy"] = list(i.agents)
            item["state"] = self._visible_state(frame)
        return item

    def _goals(self, frame) -> List[dict]:
        try:
            names = [g.name for g in frame.goals()]
        except EvalError:
            names = []
        return [{"goal": g, "competence": self.model.goals[g][0], "targetLevel": self.model.goals[g][1]}
                for g in names]

    def _visible_state(self, frame) -> Dict[str, Any]:
        """The state an agent sees: of the member and group it works for, and of the course (runtime §3.4.2)."""
        out = {}
        if frame.member:
            out["member.mastery"] = dict(frame.member.mastery)
            out.update({f"member.{k}": encode(v) for k, v in frame.member.attributes.items()})
        if frame.group:
            out["group.members"] = encode(frame.group.members)
            out.update({f"group.{k}": encode(v) for k, v in frame.group.attributes.items()})
        out.update({f"course.{k}": encode(v) for k, v in self.engine.course.attributes.items()})
        return out

    def _generator_state(self, frame) -> Dict[str, Any]:
        """The state passed to a generator: `adaptive.reads`, or all the activity sees (runtime §3.8)."""
        process = {**frame.process.inputs, **frame.process.outputs}
        visible = {**self._visible_state(frame), **{f"process.{k}": encode(v) for k, v in process.items()}}
        if frame.node.adaptive.reads is None:
            return visible
        out = {}
        for root, attr, key in frame.node.adaptive.reads:
            if key:
                out[f"{root}.{attr}[@{key}]"] = frame.member.mastery.get(key, 0.0)
            else:
                out[f"{root}.{attr}"] = visible.get(f"{root}.{attr}")
        return out

    def _capabilities(self, profiles: List[str]) -> Dict[str, List[str]]:
        return {p: list(self.model.agents[p].get("capabilities") or []) for p in profiles if p in self.model.agents}


COMMANDS = {"course.start": ("process", "people", "members", "course", "inputs"),
            "course.enrol": ("person", "roles", "attributes"),
            "work.contribute": ("outputs",), "work.complete": ("outputs",), "work.fail": ("code", "message")}


def due(frame) -> Optional[datetime]:
    """The first deadline that would end this work: its own, or one of a block or call around it."""
    found, f = [], frame
    while f is not None:
        counts = f is frame or isinstance(f, ForEachFrame) or (isinstance(f, ActivityFrame) and not f.handling)
        if counts and f.deadline:
            found.append(f.deadline)
        f = f.parent
    return min(found, default=None)


def _artifact(a: Artifact) -> dict:
    return {"artifact": a.id, "type": a.type, "attributes": encode(a.attributes), "authors": encode(a.authors),
            "agents": list(a.agents), "activity": a.activity, "createdAt": encode(a.created_at),
            "previous": encode(a.previous), "content": a.content, **({"agentId": a.agent_id} if a.agent_id else {})}


def _time(at) -> datetime:
    """The host's own clock: a wrong value is a bug of the host, not a refusal."""
    try:
        return timestamp(at)
    except EvalError as e:
        raise ValueError(str(e)) from e


def agent_id(command: dict) -> Optional[str]:
    """The `agent` of a command, which only answers to work can have (API §4)."""
    if "agent" not in command:
        return None
    agent = command["agent"]
    if command.get("type") not in ("work.contribute", "work.complete", "work.fail"):
        raise Refused("only answers to work have an `agent`", "INVALID_COMMAND")
    if not isinstance(agent, str) or not 0 < len(agent) <= 200:
        raise Refused("`agent` is a text of at most 200 characters", "INVALID_COMMAND")
    return agent


def _shape(value, type_, name):
    if not isinstance(value, type_):
        raise Refused(f"`{name}` is missing or is not {'an object' if type_ is dict else 'text'}", "INVALID_COMMAND")
    return value


def _strings(value, name) -> List[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise Refused(f"`{name}` is missing or is not a list of ids", "INVALID_COMMAND")
    return value
