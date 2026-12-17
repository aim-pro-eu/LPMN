"""Saves the live state of a course as JSON, and restores it
(specs/001-lpmn-execution-engine/contracts/snapshot.md).

A course is saved between two commands, when nothing is left to do: then its state is the tree of
frames, the timers, and the people, groups, artifacts and values they refer to. Every field of a
frame is declared in FRAMES; one that is not stops the saving, so that none is lost unnoticed.
"""
from __future__ import annotations

from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from . import engine as G
from . import model as M
from .expr import ElementRef, LSet
from .state import UNSET, Artifact, ChoiceInstance, Group, Human, Instance, Prerequisite

FORMAT = 1
CONVERSIONS: Dict[int, Any] = {}              # format → the function that makes a document of the next one of it
ACTIONS = ("time_out", "take_default", "finish")


class SnapshotError(ValueError):
    """The state cannot be saved, or the document cannot be restored."""


# How a field is written: "plain" JSON, a "value" of the language, a map of them, or in a way of its own.
COMMON = {"eng", "parent", "node", "children", "alive", "process", "member", "group", "counters", "unmet", "deadline", "work"}
ALWAYS = {"deadline": "value", "work": "plain"}
FRAMES: Dict[str, tuple] = {
    "process": (G.ProcessFrame, {"id": "plain", "state": "plain", "people": "values", "inputs": "values", "outputs": "values",
                                 "started": "values", "error": "pair", "counters": "counters"}),
    "sequence": (G.SeqFrame, {"nodes": "by path", "scope": "plain", "index": "plain"}),
    "if": (G.IfFrame, {}),
    "choice": (G.ChoiceFrame, {"choice": "choice"}),
    "parallel": (G.ParallelFrame, {}),
    "repeat": (G.RepeatFrame, {"iteration": "plain", "counters": "counters"}),
    "wait": (G.WaitFrame, {}),
    "update": (G.UpdateFrame, {}),
    "forEach": (G.ForEachFrame, {"queue": "frames", "total": "plain", "completed": "plain", "at_least": "plain", "fraction": "plain"}),
    "run": (G.RunFrame, {"element": "value", "state": "plain", "name": "plain", "counters": "counters"}),
    "activity": (G.ActivityFrame, {"instance": "instance", "held": "plain", "unmet": "value", "handling": "plain", "iteration": "plain", "attempts": "plain", "shown": "plain",
                                   "in_fallback": "plain", "fragment": "apart", "arguments_sent": "values", "asked_at": "value"}),
}
KINDS = {cls: kind for kind, (cls, _) in FRAMES.items()}
APART = ("by path", "apart")                                                 # not among the `fields` of the document

INSTANCE = {"id": "plain", "activity": "plain", "process": "plain", "attempt": "plain", "state": "plain", "assignments": "values",
            "agents": "plain", "uses": "value", "outputs": "values", "done_by": "plain", "waiting_for": "plain", "timed_out": "plain",
            "agent_id": "plain", "started_at": "value", "ended_at": "value"}                      # subject and group are the frame's
CHOICE = {"id": "plain", "options": "plain", "choosers": "value", "offered_at": "value", "state": "plain", "branch": "plain",
          "chosen_by": "plain"}
ARTIFACT = {"type": "plain", "attributes": "values", "authors": "value", "agents": "plain", "activity": "plain", "produced_in": "plain",
            "created_at": "value", "previous": "value", "content": "plain", "agent_id": "plain"}
GROUP = {"label": "plain", "members": "value", "attributes": "values"}
HUMAN = {"attributes": "values", "mastery": "plain"}
ENGINE = {"status", "now", "course", "humans", "groups", "artifacts", "closed", "completions", "root", "waiting", "pools", "work",
          "_ids", "_timers",                                                 # saved
          "instances", "choices", "_order", "_queue", "_intake",             # found again from the rest
          "model", "policy", "capacities", "on_work_opened", "history", "generated"}         # not state of the course
PARTS = ("format", "status", "now", "ids", "course", "humans", "groups", "artifacts", "completions", "closed", "pools", "waiting",
         "work", "timers", "new", "fragments", "frames")


# --------------------------------------------------------------------------------- nodes by path

def paths(process: M.Process, root) -> Dict[int, list]:
    """The path of every sequence and node of a process, by identity: names may be missing or made up."""
    out: Dict[int, list] = {}

    def sequence(nodes, path):
        out[id(nodes)] = path
        for i, n in enumerate(nodes):
            node(n, [*path, i])

    def node(n, path):
        out[id(n)] = path
        for label, nodes in _inside(n).items():
            sequence(nodes, [*path, label])
        for key, h in getattr(n, "handlers", {}).items():
            if h.do:
                node(h.do, [*path, key])
    sequence(process.sequence, [root])
    return out


def _inside(n) -> Dict[str, list]:
    return n.branches if isinstance(n, (M.If, M.Choice, M.Parallel)) else {
        "seq": n.sequence} if isinstance(n, (M.ForEach, M.Repeat)) else {}


def _at(process: M.Process, path: list):
    """The sequence or node at a path: the reverse of `paths`."""
    here: Any = process.sequence
    try:
        for step in path[1:]:
            if isinstance(here, list):
                here = here[step]
            elif isinstance(here, M.Activity):
                here = here.handlers[step].do
            else:
                here = _inside(here)[step]
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        raise SnapshotError(f"there is no node at {path}") from e
    return here


# ---------------------------------------------------------------------------------------- saving

def save(eng: "G.Engine") -> dict:
    """The document for an engine that has nothing left to do."""
    return _Saver(eng).document()


class _Saver:
    def __init__(self, eng):
        self.eng = eng
        self.new: List[dict] = []                                            # things handed in and not yet created
        self._numbers: Dict[int, int] = {}
        self._frames: Dict[int, int] = {}

    def document(self) -> dict:
        eng = self.eng
        if eng._queue:
            raise SnapshotError("a course can be saved only when it has nothing left to do")
        _all_declared(eng, ENGINE, "the engine")
        tree = []
        if eng.root:
            self._number(eng.root, tree)
        fragments, frames = self._tree(tree)
        timers = [{"at": self.value(due), "frame": self._frames[id(f)], "action": action}
                  for due, _, f, action in sorted(eng._timers, key=lambda t: t[:2]) if f.alive]
        table = lambda things, fields: {k: self.record(v, fields) for k, v in things.items()}
        return {"format": FORMAT, "status": eng.status, "now": self.value(eng.now), "ids": dict(eng._ids),
                "course": self.values(eng.course.attributes), "humans": table(eng.humans, HUMAN), "groups": table(eng.groups, GROUP),
                "artifacts": table(eng.artifacts, ARTIFACT), "completions": sorted([h.id, name] for h, name in eng.completions),
                "closed": dict(eng.closed), "pools": dict(eng.pools), "waiting": self.frames(eng.waiting),
                "work": self.frames(eng.work.values()), "timers": timers, "fragments": fragments, "frames": frames, "new": self.new}

    def _number(self, frame, tree):
        """Parents before children, and children in order."""
        self._frames[id(frame)] = len(tree) + 1
        tree.append(frame)
        for c in frame.children:
            self._number(c, tree)

    def _tree(self, tree):
        fragments, places, out = {}, {}, []
        for name, p in self.eng.model.processes.items():
            places.update(_kept_paths(self.eng.model, name, p))
        for f in tree:
            kind = KINDS[type(f)]
            fields = FRAMES[kind][1]
            _all_declared(f, COMMON | set(fields), f"a frame of kind {kind}")
            if kind == "process":
                path = [f.node.name]
                if isinstance(f.parent, G.ActivityFrame) and f.parent.fragment is not None:
                    key = f"{f.parent.instance.id}/{f.parent.iteration}"
                    path, fragments[key] = [{"fragment": key}], f.parent.fragment
                    places.update(paths(f.node, path[0]))
            else:
                path = places[id(f.nodes if kind == "sequence" else f.node)]
            out.append({"id": self._frames[id(f)], "parent": self._frames[id(f.parent)] if f.parent else None, "kind": kind, "node": path,
                        "fields": {k: self.field(getattr(f, k), how) for k, how in {**ALWAYS, **fields}.items() if how not in APART}})
        return fragments, out

    def frames(self, frames) -> List[int]: return [self._frames[id(f)] for f in frames]

    def record(self, thing, fields) -> dict: return {k: self.field(getattr(thing, k), how) for k, how in fields.items()}

    def field(self, v, how):
        if how == "plain":
            return dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v
        if how == "value" or v is None:
            return self.value(v)
        if how == "pair":
            return list(v)
        if how == "counters":                                                # of an activity, or of one of its handlers
            return [[*k, n] if isinstance(k, tuple) else [k, None, n] for k, n in v.items()]
        return {"values": self.values, "frames": self.frames, "instance": lambda i: self.record(i, INSTANCE),
                "choice": lambda c: self.record(c, CHOICE)}[how](v)

    def values(self, table) -> dict: return {k: self.value(v) for k, v in table.items()}

    def value(self, v) -> Any:
        if v is None or isinstance(v, (bool, int, float, str)):
            return v
        if isinstance(v, LSet):
            return {"set": [self.value(x) for x in v]}
        if isinstance(v, Human):
            return {"human": v.id}
        if isinstance(v, (Group, Artifact)):
            return {"group" if isinstance(v, Group) else "artifact": v.id} if v.id else {"new": self._new(v)}
        if isinstance(v, datetime):
            return {"time": v.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")}
        if isinstance(v, timedelta):
            return {"duration": [v.days, v.seconds, v.microseconds]}
        if isinstance(v, ElementRef):
            return {"element": v.name}
        if isinstance(v, Prerequisite):
            return {"prerequisite": [v.index, v.goal]}
        if v is UNSET:
            return {"default": True}
        raise SnapshotError(f"no form to save {v!r}")

    def _new(self, thing) -> int:
        """New things may refer to each other, also in a circle, so they have numbers."""
        if id(thing) not in self._numbers:
            self._numbers[id(thing)] = n = len(self.new)
            self.new.append({})
            kind, fields = ("group", GROUP) if isinstance(thing, Group) else ("artifact", ARTIFACT)
            self.new[n] = {"kind": kind, **self.record(thing, fields)}
        return self._numbers[id(thing)]


def _kept_paths(model, name, process):
    """The paths of a process of the model never change, so they are worked out once."""
    kept = model.__dict__.setdefault("_paths", {})
    if name not in kept:
        kept[name] = paths(process, name)
    return kept[name]


def _all_declared(thing, declared, what):
    forgotten = set(vars(thing)) - set(declared)
    if forgotten:
        raise SnapshotError(f"{what} has fields that are not declared in snapshot.py: {', '.join(sorted(forgotten))}")


# ------------------------------------------------------------------------------------- restoring

def restore(eng: "G.Engine", document: dict):
    """Put a new engine, made with the same model and settings, into the saved state."""
    found = document.get("format") if isinstance(document, dict) else None
    while found in CONVERSIONS:
        document = {**CONVERSIONS[found](document), "format": found + 1}
        found += 1
    if found != FORMAT:
        raise SnapshotError(f"the snapshot has format {found}, and this engine knows {FORMAT}")
    _Loader(eng, document).load()


class _Loader:
    def __init__(self, eng, document):
        self.eng, self.doc = eng, document
        self.frames: Dict[int, G.Frame] = {}

    def load(self):
        eng, d = self.eng, self.doc
        _exactly(d, PARTS, "the snapshot")
        # first the things, empty, so that they can refer to each other; then what is in them
        shell = {"group": lambda: Group(None, LSet(), {}), "artifact": lambda: Artifact("", {})}
        eng.humans.update({k: Human(k) for k in d["humans"]})
        eng.groups.update({k: shell["group"]() for k in d["groups"]})
        eng.artifacts.update({k: shell["artifact"]() for k in d["artifacts"]})
        self.new = [shell[_known(n.get("kind"), shell, "kind of new thing")]() for n in d["new"]]
        self.status, eng.status, eng.now = d["status"], d["status"], self.value(d["now"])
        for k, h in eng.humans.items():
            self.record(h, HUMAN, d["humans"][k], k)
            _exactly(h.attributes, eng.model.state["member"], k)
        for k, g in eng.groups.items():
            g.id = k
            self.record(g, GROUP, d["groups"][k], k)
            _exactly(g.attributes, eng.model.state["group"], k)
        for k, a in eng.artifacts.items():
            a.id = k
            self.record(a, ARTIFACT, d["artifacts"][k], k)
        for n, thing in zip(d["new"], self.new):
            self.record(thing, GROUP if isinstance(thing, Group) else ARTIFACT, {k: v for k, v in n.items() if k != "kind"}, "a new thing")
        eng.course.attributes = self.values(d["course"])
        if d["status"] != "CREATED":
            _exactly(eng.course.attributes, eng.model.state["course"], "the course")
        eng._ids, eng.closed, eng.pools = Counter(d["ids"]), dict(d["closed"]), dict(d["pools"])
        eng.completions = {(self.find(eng.humans, h, "person"), name) for h, name in d["completions"]}

        self.fragments = {k: M.read_fragment(eng.model, raw) for k, raw in d["fragments"].items()}
        for f in d["frames"]:
            self.frame(f)
        for f in d["frames"]:                                                # a queue names frames that come after it
            if f["kind"] == "forEach":
                self.of(f["id"]).queue = deque(self.of(n) for n in f["fields"]["queue"])
        eng.waiting = [self.of(n) for n in d["waiting"]]
        eng.work = {self.of(n).work: self.of(n) for n in d["work"]}
        for t in d["timers"]:
            _exactly(t, ("at", "frame", "action"), "a timer")
            frame = self.of(t["frame"])
            if t["action"] not in ACTIONS or not hasattr(frame, t["action"]):
                raise SnapshotError(f"unknown action {t['action']!r} of a timer")
            eng._timers.append((self.value(t["at"]), next(eng._order), frame, t["action"]))      # sorted, so a heap

    def of(self, number) -> "G.Frame": return self.find(self.frames, number, "frame")

    def frame(self, d):
        _exactly(d, ("id", "parent", "kind", "node", "fields"), "a frame")
        cls, declared = FRAMES[_known(d["kind"], FRAMES, "kind of frame")]
        fields = {k: how for k, how in {**ALWAYS, **declared}.items() if how not in APART}
        _exactly(d["fields"], fields, f"a frame of kind {d['kind']}")
        f, parent = cls.__new__(cls), None if d["parent"] is None else self.of(d["parent"])
        path = d["node"]
        if not isinstance(path, list) or not path:
            raise SnapshotError(f"{path!r} is not a path to a node")
        process = self.find(self.fragments, path[0].get("fragment"), "fragment") if isinstance(path[0], dict) else self.find(
            self.eng.model.processes, path[0], "process")
        here = process if d["kind"] == "process" else _at(process, path)
        if isinstance(here, list) != (d["kind"] == "sequence"):
            raise SnapshotError(f"{path} is not the place of a frame of kind {d['kind']}")
        G.Frame.__init__(f, self.eng, parent, None if d["kind"] == "sequence" else here)
        if d["kind"] == "sequence":
            f.nodes = here
        if d["kind"] == "process":                                           # nothing is inherited across a call
            f.process, f.member, f.group, f.unmet = f, None, None, None
            if isinstance(path[0], dict):
                parent.fragment = self.doc["fragments"][path[0]["fragment"]]
            if parent is None:
                self.eng.root, f.alive = f, self.status == "RUNNING"
        self.frames[d["id"]] = f
        for k, how in fields.items():
            if how != "frames":
                setattr(f, k, self.field(d["fields"][k], how, f))
        if d["kind"] == "run":
            setattr(f, f.node.binds, f.element)
        elif d["kind"] == "activity":
            self.eng.instances[f.instance.id] = f
        elif d["kind"] == "choice" and f.choice:
            self.eng.choices[f.choice.id] = f

    def record(self, thing, fields, d, what):
        _exactly(d, fields, what)
        for k, how in fields.items():
            setattr(thing, k, self.field(d[k], how))

    def field(self, v, how, frame=None):
        if how == "plain" or v is None:
            return v
        if how == "value":
            return self.value(v)
        if how == "values":
            return self.values(v)
        if how == "pair":
            return tuple(v)
        if how == "counters":
            return Counter({(name if handler is None else (name, handler)): n for name, handler, n in v})
        cls, fields = {"instance": (Instance, INSTANCE), "choice": (ChoiceInstance, CHOICE)}[how]
        thing = cls.__new__(cls)
        self.record(thing, fields, v, f"the {how} of a frame")
        thing.subject, thing.group = frame.member, frame.group
        return thing

    def values(self, table) -> dict: return {k: self.value(v) for k, v in table.items()}

    def value(self, v) -> Any:
        if not isinstance(v, (dict, list)):
            return v
        kind, x = next(iter(v.items())) if isinstance(v, dict) and len(v) == 1 else (None, None)
        eng = self.eng
        if kind == "set":
            return LSet(self.value(i) for i in x)
        if kind in ("human", "group", "artifact"):
            return self.find({"human": eng.humans, "group": eng.groups, "artifact": eng.artifacts}[kind], x, kind)
        if kind == "new":
            return self.new[x]
        if kind == "time":
            return datetime.fromisoformat(x)
        if kind == "duration":
            return timedelta(*x)
        if kind == "element":
            return ElementRef(x)
        if kind == "prerequisite":
            return Prerequisite(*x)
        if kind == "default":
            return UNSET
        raise SnapshotError(f"unknown kind of value: {v!r}")

    @staticmethod
    def find(table, key, what):
        if key not in table:
            raise SnapshotError(f"there is no {what} {key!r}")
        return table[key]


def _known(value, table, what):
    if value not in table:
        raise SnapshotError(f"unknown {what} {value!r}")
    return value


def _exactly(found, wanted, what):
    """Nothing is skipped or guessed."""
    unknown, missing = set(found) - set(wanted), set(wanted) - set(found)
    if unknown or missing:
        raise SnapshotError(f"{what}: " + "; ".join(f"{why} {', '.join(sorted(map(str, names)))}"
                                                    for why, names in (("unknown", unknown), ("missing", missing)) if names))
