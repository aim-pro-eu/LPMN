"""Runtime records (docs/lpmn-runtime.md §1) and the typing of values that enter the engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from . import expr as X
from .expr import EvalError, LSet
from .model import Field, Model, Type, ValidationIssue
from .types import ELEMENTS, ENUMERATIONS


class Refused(Exception):
    """A command the engine does not accept. The state has not changed.

    `code` is one of docs/lpmn-api.md §4; `details` has the facts behind it, as JSON values.
    """

    def __init__(self, message: str, code: str = "INVALID_VALUE", **details):
        super().__init__(message)
        self.code, self.details = code, details


class Mastery(dict):
    """The whole mastery map of a person, as a value of an expression: competence → level, never changed."""
    def __hash__(self): return hash(frozenset(self.items()))


@dataclass(eq=False)
class Human:
    id: str
    attributes: Dict[str, Any] = field(default_factory=dict)
    mastery: Dict[str, float] = field(default_factory=dict)

    def __repr__(self): return self.id


@dataclass(eq=False)
class Group:
    label: Optional[str]
    members: LSet
    attributes: Dict[str, Any]
    id: Optional[str] = None                  # set when the group is registered

    def __repr__(self): return self.id or self.label or "<new group>"


@dataclass(eq=False)
class Artifact:
    type: str
    attributes: Dict[str, Any]
    id: Optional[str] = None
    authors: LSet = LSet()
    agents: List[str] = field(default_factory=list)
    activity: Optional[str] = None
    produced_in: Optional[str] = None
    created_at: Optional[datetime] = None
    previous: Optional["Artifact"] = None
    content: Optional[str] = None
    agent_id: Optional[str] = None            # the external system's identifier of the agent, if it gave one

    def __repr__(self): return self.id or f"<new {self.type}>"


@dataclass(eq=False)
class Course:
    attributes: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Prerequisite:
    index: int
    goal: Optional[str]


@dataclass(eq=False)
class Instance:
    """An activity instance (runtime §1.2)."""
    id: str
    activity: str
    process: str
    attempt: int
    subject: Optional[Human]
    group: Optional[Group]
    state: str = "READY"
    assignments: Dict[str, LSet] = field(default_factory=dict)
    agents: List[str] = field(default_factory=list)
    uses: LSet = LSet()
    outputs: Dict[str, Any] = field(default_factory=dict)
    done_by: List[str] = field(default_factory=list)
    waiting_for: Optional[str] = None         # PEOPLE, AGENTS, SERVICE, FRAGMENT, PROCESS or RESOURCES
    timed_out: bool = False
    agent_id: Optional[str] = None            # of the agent that last handed something in, if it was given
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None

    @property
    def people(self) -> LSet: return LSet.merge(self.assignments.values())

    def __repr__(self): return self.id


@dataclass(eq=False)
class ChoiceInstance:
    id: str
    options: List[str]
    choosers: LSet
    subject: Optional[Human]
    group: Optional[Group]
    offered_at: datetime
    state: str = "OPEN"
    branch: Optional[str] = None
    chosen_by: Optional[str] = None


@dataclass(eq=False)
class GeneratedFragment:
    """What a generator returned (runtime §1.8), for whoever stores it: the engine keeps only the one that is running."""
    instance: str
    uses: LSet                                # artifacts that the generating instance uses
    iteration: int
    attempt: int                              # within the iteration
    process: Any                              # as it was given
    state: Optional[Dict[str, Any]]           # what the generator was shown, as JSON
    issues: List[ValidationIssue]
    status: str                               # BOUND or DISCARDED: it is checked in the step in which it arrives
    generator: Optional[str]                  # None = the engine's default generator
    agent_id: Optional[str]
    created_at: datetime

    @property
    def valid(self) -> bool: return self.status == "BOUND"


@dataclass
class LogEntry:
    at: datetime
    action: str
    target: str
    actor: Optional[str] = None               # None = the engine
    details: Dict[str, Any] = field(default_factory=dict)
    agent_id: Optional[str] = None            # the external system's identifier of the agent

    def __str__(self):
        extra = " ".join(f"{k}={v!r}" for k, v in self.details.items())
        return f"{self.at:%Y-%m-%d %H:%M} {self.action:<20} {self.target} {extra}".rstrip()


# ------------------------------------------------------------------------------- typing of values

def conform(model: Model, t: Type, value: Any) -> Any:
    """Check a value against a type, with the promotions of metamodel §11. Raises EvalError."""
    if t.is_set:
        items = X.as_set(value)
        for v in items:
            _element(model, t.base, v)
        return items
    if value is None:
        if t.optional:
            return None
        raise EvalError(f"null where a {t} is expected")
    _element(model, t.base, value)
    return value


def _element(model, base, v):
    number = X.is_number(v) and X.is_usable(v)
    ok = {"Bool": isinstance(v, bool), "Int": number and isinstance(v, int), "Real": number,
          "String": isinstance(v, str), "Duration": isinstance(v, timedelta),
          "Timestamp": isinstance(v, datetime), "Human": isinstance(v, Human),
          "Group": isinstance(v, Group), "Artifact": isinstance(v, Artifact), "Mastery": isinstance(v, Mastery),
          "Prerequisite": isinstance(v, Prerequisite)}.get(base)
    if ok is None:
        if base in model.artifact_types:
            ok = isinstance(v, Artifact) and v.type == base
        elif base in ELEMENTS:
            kind = isinstance(v, X.ElementRef) and model.source.kinds.get(v.name)
            ok = kind == base or (kind, base) == ("Activity", "FlowNode")
        else:
            ok = isinstance(v, str) and v in (model.roles if base == "Role" else ENUMERATIONS.get(base, ()))
    if not ok:
        raise EvalError(f"{v!r} is not a {base}")


class Intake:
    """Turns the JSON-like values given by the host into runtime values.

    People, groups and existing artifacts are given by id. A new artifact is a mapping of its
    attributes (with `content` for the engine's content URI); a new group is
    {label, members, <attributes>}, and may name another group of the same output by its label.
    """

    def __init__(self, model: Model, humans: Dict[str, Human], groups: Dict[str, Group],
                 artifacts: Dict[str, Artifact]):
        self.model, self.humans, self.groups, self.artifacts = model, humans, groups, artifacts

    def value(self, t: Type, raw: Any, create: bool = False) -> Any:
        """`create` is true for activity outputs, where artifact and group values are new ones."""
        if raw is None:
            return conform(self.model, t, None)
        if t.is_set:
            if not isinstance(raw, (list, tuple)):
                raise EvalError(f"{raw!r} is not a list, for a {t}")
            if t.base == "Group" and create:
                return self.new_groups(raw)
            return LSet(self.one(t.base, r, create) for r in raw)
        if t.base == "Group" and create:
            return self.new_groups([raw]).items[0]
        return self.one(t.base, raw, create)

    def one(self, base: str, raw: Any, create: bool) -> Any:
        if base == "Human":
            return self.lookup(self.humans, raw, "person")
        if base == "Group":
            return self.lookup(self.groups, raw, "group")
        if base == "Artifact" or (base in self.model.artifact_types and not create):
            v = self.lookup(self.artifacts, raw, "artifact")
        elif base in self.model.artifact_types:
            if not isinstance(raw, dict):
                raise EvalError(f"a new {base} is a mapping of its attributes, not {raw!r}")
            rest = dict(raw)
            content = rest.pop("content", None) if "content" not in self.model.artifact_types[base] else None
            return Artifact(base, self.attributes(self.model.artifact_types[base], rest, base), content=content)
        elif base == "Duration":
            try:
                v = X.parse_duration(raw)
            except X.ExprSyntaxError as e:
                raise EvalError(str(e))
        elif base == "Timestamp":
            v = timestamp(raw)
        elif base in ELEMENTS:                                                # written as in an expression: "@name"
            v = X.ElementRef(raw[1:]) if isinstance(raw, str) and raw.startswith("@") else raw
        else:
            v = raw
        _element(self.model, base, v)
        return v

    @staticmethod
    def lookup(table, key, what):
        if not isinstance(key, str) or key not in table:
            raise EvalError(f"unknown {what} {key!r}")
        return table[key]

    def attributes(self, fields: Dict[str, Field], raw: Dict[str, Any], owner: str) -> Dict[str, Any]:
        """Values for the attributes of a new artifact; one left out is null until completion."""
        for k in raw:
            if k not in fields:
                raise EvalError(f"{owner} has no attribute {k}")
        return {k: self.value(f.type, raw[k]) if raw.get(k) is not None else None for k, f in fields.items()}

    def new_groups(self, raws: List[dict]) -> LSet:
        made: Dict[str, Group] = {}
        for i, r in enumerate(raws):
            if not isinstance(r, dict) or "members" not in r:
                raise EvalError(f"a new group is {{label, members, ...}}, not {r!r}")
            label = r.get("label") or f"group {i + 1}"
            if label in made:
                raise EvalError(f"two groups have the label {label!r}")
            made[label] = Group(label, self.value(Type("Human", True), r["members"]), {})
        peers = Intake(self.model, self.humans, {**self.groups, **made}, self.artifacts)
        fields = self.model.state["group"]
        for g, r in zip(made.values(), raws):
            for k in r:
                if k not in fields and k not in ("label", "members"):
                    raise EvalError(f"groups have no attribute {k}")
            g.attributes = {k: peers.value(f.type, r[k]) if k in r else UNSET for k, f in fields.items()}
        return LSet(made.values())


class _Unset:
    def __repr__(self): return "<default>"


UNSET = _Unset()                              # a group attribute that takes its default when registered


def timestamp(raw: Any) -> datetime:
    try:
        t = raw if isinstance(raw, datetime) else datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        raise EvalError(f"{raw!r} is not an ISO 8601 timestamp")
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
