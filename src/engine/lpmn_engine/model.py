"""Reads an LPMN v5 YAML model (docs/lpmn-notation.md) and expands every shorthand of its §9.

The reader reports what it cannot read: wrong shapes, unknown keys and texts that are no expression.
The rules of metamodel §12 are in validate.py. `load_model` applies both. `read_model` only reads:
it is for models that were stored after validation, which a later and stricter validator must not stop.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

import yaml

from . import expr as X
from .types import ENUMERATIONS, Scope, Type, Typing


@dataclass(frozen=True)
class ValidationIssue:
    """One problem of a model (runtime §1.8). `rule` is a section of metamodel §12, such as "12.5",
    or names another document, such as "notation 1.1"."""
    rule: str
    message: str
    element: Optional[str] = None
    severity: str = "ERROR"                   # ERROR | WARNING
    line: Optional[int] = None
    column: Optional[int] = None

    def __str__(self): return f"{self.element}: {self.message}" if self.element else self.message

    def as_json(self) -> dict:
        return {"rule": self.rule, "severity": self.severity, "element": self.element, "message": self.message,
                "line": self.line, "column": self.column}


class ModelError(ValueError):
    """The model is not valid. `issues` has every problem found."""

    def __init__(self, issues: List[ValidationIssue]):
        super().__init__("\n".join(map(str, issues)))
        self.issues = issues


# --------------------------------------------------------------------------------------- classes

@dataclass
class Field:
    name: str
    type: Type
    default: Any = None                       # expression tree, or None when there is no default
    provided: bool = False


@dataclass
class Output(Field):
    authors: Any = None
    given: Dict[str, Any] = field(default_factory=dict)
    previous: Any = None
    ensure: Any = None


@dataclass
class Effect:
    target: Tuple[str, str, Optional[str]]
    op: str                                   # SET | ADD
    value: Any
    text: str


@dataclass
class Node:
    name: str
    title: str = ""
    description: str = ""


@dataclass
class Handler:
    do: Optional["Activity"] = None
    jump_to: Optional[str] = None
    max_attempts: int = 1
    exhausted: str = "FAIL"


@dataclass
class Adaptive:
    constraints: Dict[str, Any]
    generator: Optional[str]
    until: Any
    max_iterations: int
    fallback: Optional[str]
    reads: Optional[List[Tuple[str, str, Optional[str]]]] = None   # None: all the activity sees


@dataclass
class Activity(Node):
    type: Optional[str] = None
    modality: Optional[str] = None
    goals: Any = None
    calls: Optional[str] = None
    adaptive: Optional[Adaptive] = None
    invokes: Optional[str] = None
    arguments: Dict[str, Any] = field(default_factory=dict)
    performers: Dict[str, Any] = field(default_factory=dict)
    agents: List[str] = field(default_factory=list)
    requires: List[Tuple[Any, Optional[str]]] = field(default_factory=list)
    duration: Optional[timedelta] = None
    timeout: Optional[timedelta] = None
    resources: List[str] = field(default_factory=list)
    uses: Any = None
    outputs: List[Output] = field(default_factory=list)
    effects: List[Effect] = field(default_factory=list)
    handlers: Dict[str, Handler] = field(default_factory=dict)   # onUnmet, onTimeout, onError


@dataclass
class Update(Node):
    effects: List[Effect] = field(default_factory=list)


@dataclass
class Wait(Node):
    after: Optional[timedelta] = None
    at: Any = None


@dataclass
class If(Node):
    condition: Any = None
    branches: Dict[str, List[Node]] = field(default_factory=dict)   # THEN, ELSE


@dataclass
class Parallel(Node):
    branches: Dict[str, List[Node]] = field(default_factory=dict)


@dataclass
class Choice(Node):
    branches: Dict[str, List[Node]] = field(default_factory=dict)
    by: Any = None
    timeout: Optional[timedelta] = None
    default: Optional[str] = None


@dataclass
class ForEach(Node):
    over: Any = None
    binds: str = "member"                     # member | group
    sequence: List[Node] = field(default_factory=list)
    sequential: bool = False
    order_by: Any = None
    at_least: Any = None
    fraction: Any = None
    timeout: Optional[timedelta] = None


@dataclass
class Repeat(Node):
    sequence: List[Node] = field(default_factory=list)
    until: Any = None
    max_iterations: int = 1


@dataclass
class Process(Node):
    roles: Dict[str, Tuple[int, Optional[int]]] = field(default_factory=dict)
    goals: List[str] = field(default_factory=list)
    strategies: List[str] = field(default_factory=list)
    inputs: Dict[str, Field] = field(default_factory=dict)
    outputs: Dict[str, Field] = field(default_factory=dict)
    sequence: List[Node] = field(default_factory=list)


@dataclass(frozen=True)
class Declared:
    """A name that an element was given, and where."""
    name: str
    kind: str
    place: Optional[Tuple[int, int]] = None


@dataclass
class Source:
    """What the validator needs to know about the text: every name given, in order, and the line and
    column of each element and slot, as (element, slot) or (element,). A fragment has its own."""
    declared: List[Declared] = field(default_factory=list)
    places: Dict[tuple, Tuple[int, int]] = field(default_factory=dict)
    unnamed: Dict[str, str] = field(default_factory=dict)         # names made up for blocks → their kind
    unread: set = field(default_factory=set)      # what could not be read: elements with such a node, (element, slot)

    @property
    def kinds(self) -> Dict[str, str]: return {d.name: d.kind for d in self.declared}

    def issue(self, rule, element, message, severity="ERROR", place=None) -> ValidationIssue:
        if element in self.unnamed:
            element = f"{self.unnamed[element]} block"
        return ValidationIssue(rule, message, element, severity, *(place or (None, None)))


@dataclass
class Model:
    name: str
    roles: List[str]
    goals: Dict[str, Tuple[str, float]]       # goal -> competence, target level
    competences: Dict[str, Optional[str]]     # competence -> its parent
    strategies: List[str]
    artifact_types: Dict[str, Dict[str, Field]]
    state: Dict[str, Dict[str, Field]]        # member, group, course
    agents: Dict[str, dict]
    services: Dict[str, Tuple[Dict[str, Field], Dict[str, Field]]]
    resources: Dict[str, dict]
    processes: Dict[str, Process]
    source: Source
    competence_titles: Dict[str, Optional[str]] = field(default_factory=dict)   # null: the model gives none
    artifact_type_titles: Dict[str, Optional[str]] = field(default_factory=dict)  # likewise

    def outputs_of(self, a: Activity) -> Dict[str, Field]:
        """The fields of the activity's $output."""
        if a.calls:
            return self.processes[a.calls].outputs
        if a.invokes:
            return self.services[a.invokes][1]
        if a.adaptive and a.adaptive.fallback:
            return self.processes[a.adaptive.fallback].outputs
        return {o.name: o for o in a.outputs}


def find_path(nodes: List[Node], target: str) -> Optional[list]:
    """Where `target` is in a scope: [index] or [index, branch, index, ...].

    Only `if` and `choice` branches are entered: parallel branches, runs and iterations are scopes
    of their own, which a jump never enters from outside (metamodel §12.6).
    """
    for i, n in enumerate(nodes):
        if n.name == target:
            return [i]
        if isinstance(n, (If, Choice)):
            for label, branch in n.branches.items():
                sub = find_path(branch, target)
                if sub:
                    return [i, label] + sub
    return None


# ---------------------------------------------------------------------------------- YAML 1.2 core

class _Yaml12(yaml.SafeLoader):
    """PyYAML reads YAML 1.1, where a choice labelled `No` is false and 2026-12-16 is a date."""


_Yaml12.yaml_implicit_resolvers = {
    c: [(t, r) for t, r in rs if t not in ("tag:yaml.org,2002:bool", "tag:yaml.org,2002:timestamp",
                                           "tag:yaml.org,2002:int", "tag:yaml.org,2002:float",
                                           "tag:yaml.org,2002:merge", "tag:yaml.org,2002:value")]
    for c, rs in yaml.SafeLoader.yaml_implicit_resolvers.items()}
for _tag, _re, _first in (("bool", r"true|True|TRUE|false|False|FALSE", "tTfF"),
                          ("int", r"[-+]?[0-9]+", "-+0123456789"),
                          ("float", r"[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?", "-+.0123456789")):
    _Yaml12.add_implicit_resolver(f"tag:yaml.org,2002:{_tag}", re.compile(f"^(?:{_re})$"), list(_first))
_Yaml12.add_constructor("tag:yaml.org,2002:int", lambda loader, node: int(node.value))     # 010 is ten, not eight
_Yaml12.add_constructor("tag:yaml.org,2002:float", lambda loader, node: float(node.value))

MAX_TEXT, MAX_DEPTH, MAX_VALUES = 1024 * 1024, 60, 100_000   # hostile input ends here; SCN02 has 2,500 values


class LocatedMap(dict):
    """A YAML mapping that knows where it and each of its values are written."""
    place: Optional[Tuple[int, int]] = None
    places: Dict[Any, Tuple[int, int]] = {}


class LocatedList(list):
    place: Optional[Tuple[int, int]] = None
    places: Dict[Any, Tuple[int, int]] = {}


class _Reading:
    """Turns the YAML nodes of one text into values, and goes on after a problem."""

    def __init__(self):
        self.issues: List[ValidationIssue] = []
        self.values = 0

    def problem(self, message, mark):
        self.issues.append(ValidationIssue("notation 1", message, None, "ERROR", mark.line + 1, mark.column + 1))

    def read(self, text: str) -> Any:
        if len(text.encode("utf-8", "replace")) > MAX_TEXT:
            raise ModelError([ValidationIssue("notation 1", f"the text is longer than {MAX_TEXT} bytes")])
        loader = None
        try:
            loader = _Yaml12(text)
            node = loader.get_single_node()
            value = self.value(loader, node, 1) if node else None
        except yaml.MarkedYAMLError as e:
            self.problem(f"not valid YAML: {e.problem or e.context}", e.problem_mark or e.context_mark)
        except yaml.YAMLError as e:                                          # a character YAML does not allow
            self.issues.append(ValidationIssue("notation 1", f"not valid YAML: {e}".splitlines()[0]))
        except RecursionError:
            self.issues.append(ValidationIssue("notation 1", f"nested more than {MAX_DEPTH} deep"))
        finally:
            if loader:
                loader.dispose()
        if self.issues:
            raise ModelError(self.issues)
        return value

    def value(self, loader, node, depth) -> Any:
        self.values += 1                                                     # an alias counts each time it is used
        if depth > MAX_DEPTH or self.values > MAX_VALUES:
            what = f"nested more than {MAX_DEPTH} deep" if depth > MAX_DEPTH else f"more than {MAX_VALUES} values"
            mark = node.start_mark
            raise ModelError([*self.issues, ValidationIssue("notation 1", what, None, "ERROR", mark.line + 1, mark.column + 1)])
        place = (node.start_mark.line + 1, node.start_mark.column + 1)
        if isinstance(node, yaml.ScalarNode):
            try:
                return loader.construct_object(node)
            except (yaml.YAMLError, ValueError):
                return self.problem(f"cannot read {node.value[:40]!r} with the tag {node.tag}", node.start_mark)
        if isinstance(node, yaml.SequenceNode):
            out = LocatedList(self.value(loader, n, depth + 1) for n in node.value)
            out.places = {i: (n.start_mark.line + 1, n.start_mark.column + 1) for i, n in enumerate(node.value)}
        else:
            out = LocatedMap()
            out.places = {}
            for k, v in node.value:
                if not isinstance(k, yaml.ScalarNode):
                    self.problem("a key is a text", k.start_mark)
                    continue
                key = self.value(loader, k, depth + 1)
                if key in out:
                    self.problem(f"key {key!r} is written twice", k.start_mark)
                out[key] = self.value(loader, v, depth + 1)
                out.places[key] = (k.start_mark.line + 1, k.start_mark.column + 1)
        out.place = place
        return out


def load_yaml(text: str) -> Any:
    """The value of a YAML 1.2 text. Raises ModelError with every problem found."""
    return _Reading().read(text)


# ---------------------------------------------------------------------------------------- reader

TEXTS = {"title", "description"}
RUN_KEYS = {"forEach", "concurrency", "orderBy", "completion"}
ELEMENT_KEYS = {"name"} | TEXTS
def titles(raw: Dict[str, dict]) -> Dict[str, Optional[str]]:
    """The `title` of each element, or None. A bad title has already been reported by `elements`."""
    return {n: None if e.get("title") in (None, "") or isinstance(e["title"], (dict, list)) else str(e["title"])
            for n, e in raw.items()}


MODEL_KEYS = TEXTS | {"model", "roles", "competences", "goals", "strategies", "artifactTypes", "state", "agents",
                      "services", "resources", "processes"}
PROCESS_KEYS = TEXTS | {"process", "roles", "goals", "strategies", "inputs", "outputs", "sequence"}
ACTIVITY_KEYS = TEXTS | {"activity", "type", "calls", "adaptive", "invokes", "with", "performers", "agents", "modality",
                         "duration", "timeout", "goals", "requires", "uses", "resources", "outputs", "effects",
                         "onUnmet", "onTimeout", "onError"}
NODE_KEYS = {                                                                 # notation §1.1
    "activity": ACTIVITY_KEYS,
    "update": TEXTS | {"update", "effects"},
    "wait": TEXTS | {"wait", "after", "at"},
    "if": ELEMENT_KEYS | {"if", "then", "else"},
    "parallel": ELEMENT_KEYS | {"parallel"},
    "choice": ELEMENT_KEYS | {"choice", "by", "timeout", "default"},
    "repeat": ELEMENT_KEYS | {"repeat", "until", "maxIterations"},
    "forEach": ELEMENT_KEYS | RUN_KEYS | {"sequence"},
}
KINDS = {"activity": "Activity", "competences": "Competence", "goals": "Goal", "strategies": "Strategy",
         "agents": "AgentProfile", "services": "Service", "resources": "Resource", "roles": "Role",
         "artifactTypes": "Artifact type"}
CONSTRAINT_KEYS = {"maxActivities", "maxDuration", "modalities", "types", "requiredTypes", "lastType", "agents",
                   "resources", "strategies"}
CARDINALITY_RE = re.compile(r"(\d+)(?:\.\.(\d+|\*))?")
MISSING = ("lit", None)                       # stands for an expression that could not be read


class Reader:
    """Reads one model, or one fragment on top of a model."""

    def __init__(self):
        self.issues: List[ValidationIssue] = []
        self.source = Source()

    # -- problems and places

    def problem(self, rule, element, message, place=None):
        self.issues.append(self.source.issue(rule, element, message, place=place))

    @staticmethod
    def place(raw, key=None) -> Optional[Tuple[int, int]]:
        return getattr(raw, "places", {}).get(key) or getattr(raw, "place", None)

    def note(self, raw, key, element, slot=None):
        """Remember where a slot of an element is written."""
        place = self.place(raw, key)
        if place:
            self.source.places[element, slot or key] = place

    # -- shapes

    def mapping(self, raw, keys, element, rule="notation 1", place=None) -> dict:
        if raw is None:
            return {}
        if not isinstance(raw, dict):
            self.problem(rule, element, f"expected a mapping, found {_short(raw)}", place)
            return {}
        for k in raw:
            if keys is not None and k not in keys:
                self.problem(rule, element, f"unknown key `{k}`", self.place(raw, k))
        return raw

    def sequence_of(self, raw, key, element, rule="notation 1") -> list:
        value = raw.get(key)
        if value is None:
            return []
        if not isinstance(value, list):
            self.problem(rule, element, f"`{key}` is a list, not {_short(value)}", self.place(raw, key))
            return []
        return value

    def names(self, raw, key, element, rule="notation 1") -> List[str]:
        """A list of references to elements, or of labels."""
        out = []
        for i, v in enumerate(self.sequence_of(raw, key, element, rule)):
            if isinstance(v, str):
                out.append(v)
            else:
                self.problem(rule, element, f"`{key}` holds names, not {_short(v)}", self.place(raw[key], i))
        self.note(raw, key, element)
        return out

    def text(self, raw, key, element, rule="notation 1") -> Optional[str]:
        value = raw.get(key)
        if value is None:
            return None
        self.note(raw, key, element)
        if not isinstance(value, str):
            self.problem(rule, element, f"`{key}` is a text, not {_short(value)}", self.place(raw, key))
            return None
        return value

    def texts(self, raw, element) -> Tuple[str, str]:
        """`title` and `description`: free text, so a bare number is taken as it is written."""
        out = []
        for key in ("title", "description"):
            value = raw.get(key)
            if isinstance(value, (dict, list)):
                self.problem("notation 1", element, f"`{key}` is a text, not {_short(value)}", self.place(raw, key))
                value = None
            out.append("" if value is None else str(value))
        return out[0], out[1]

    def number(self, raw, key, element, rule, default=None, minimum=None, maximum=None, whole=True):
        value = raw.get(key)
        if value is None:
            return default
        self.note(raw, key, element)
        if isinstance(value, bool) or not isinstance(value, int if whole else (int, float)) or (
                minimum is not None and value < minimum) or (maximum is not None and value > maximum):
            limits = f" of at least {minimum}" if maximum is None else f" from {minimum} to {maximum}"
            self.problem(rule, element, f"`{key}` is {'an integer' if whole else 'a number'}"
                                        f"{limits if minimum is not None else ''}, not {_short(value)}", self.place(raw, key))
            return default
        return value

    def flag(self, raw, key, element) -> bool:
        value = raw.get(key, False)
        if not isinstance(value, bool):
            self.problem("notation 1", element, f"`{key}` is true or false, not {_short(value)}", self.place(raw, key))
            return False
        return value

    def literal(self, raw, key, element, enumeration, rule="notation 1") -> Optional[str]:
        """A literal of one enumeration, or of several."""
        value = raw.get(key)
        if value is None:
            return None
        self.note(raw, key, element)
        literals = [v for e in enumeration.split() for v in ENUMERATIONS[e]]
        if value not in literals:
            self.problem(rule, element, f"`{key}` is one of {', '.join(literals)}, not {_short(value)}", self.place(raw, key))
            self.source.unread.add((element, key))
            return None
        return value

    def duration(self, raw, key, element) -> Optional[timedelta]:
        value = raw.get(key)
        if value is None:
            return None
        self.note(raw, key, element)
        try:
            return X.parse_duration(value)
        except (X.ExprSyntaxError, OverflowError) as e:
            self.problem("notation 1", element, f"`{key}`: {e}", self.place(raw, key))
            return timedelta(0)

    def expression(self, raw, key, element, slot=None, parser=X.parse):
        """The tree of the expression at `raw[key]`; None if the key is missing."""
        if key not in raw if isinstance(raw, dict) else key >= len(raw):
            return None
        self.note(raw, key, element, slot)
        try:
            return parser(raw[key])
        except X.ExprSyntaxError as e:
            self.problem("expressions 2", element, str(e), self.place(raw, key))
            return None

    def required(self, raw, key, element, slot=None):
        """An expression the node cannot do without."""
        if raw.get(key) is None:
            self.problem("notation 1.1", element, f"`{key}` is missing", self.place(raw))
            return MISSING
        return self.expression(raw, key, element, slot) or MISSING

    # -- names

    def declare(self, raw, key, kind, owner=None) -> str:
        """The name of an element. Whether it is a good one is for the validator to say (metamodel §12.1)."""
        name, place = raw.get(key), self.place(raw, key)
        if name is None:
            self.problem("12.1", owner, f"a name is missing: `{key}`", place)
            return self.invent(kind, place)
        if not isinstance(name, str):
            self.problem("12.1", owner, f"{_short(name)} is not an identifier", place)
            return self.invent(kind, place)
        self.source.declared.append(Declared(name, kind, place))
        if place:
            self.source.places.setdefault((name,), place)
        return name

    def invent(self, kind, place) -> str:
        name = f"_{kind}_{len(self.source.unnamed) + 1}"
        self.source.unnamed[name] = kind
        if place:
            self.source.places[name,] = place
        return name

    def block_name(self, raw, kind) -> str:
        if raw.get("name") is None:
            return self.invent(kind, self.place(raw))
        return self.declare(raw, "name", "FlowNode")

    # -- model

    def model(self, raw) -> Model:
        if not isinstance(raw, dict):
            self.problem("notation 1", None, "a model is a YAML mapping that starts with `model:`", self.place(raw))
            raw = {}
        self.mapping(raw, MODEL_KEYS, "model", "notation 3")
        name = self.declare(raw, "model", "Model", "model")
        self.texts(raw, name)
        self.source.declared += [Declared("TRAINER", "Role"), Declared("LEARNER", "Role")]
        roles = list(self.elements(raw, "roles", set()))
        raw_competences = self.elements(raw, "competences", {"parent"})
        competences = {n: self.text(c, "parent", n) for n, c in raw_competences.items()}
        goals = {}
        for n, g in self.elements(raw, "goals", {"competence", "targetLevel", "bloomLevel"}).items():
            for key in ("competence", "targetLevel"):
                if g.get(key) is None:
                    self.problem("notation 3.1", n, f"`{key}` is missing", self.place(g))
            self.literal(g, "bloomLevel", n, "EBloomLevel")
            goals[n] = (self.text(g, "competence", n), self.number(g, "targetLevel", n, "notation 3.1", 1.0, 0, 1, False))
        strategies = list(self.elements(raw, "strategies", set()))
        raw_types = self.elements(raw, "artifactTypes", {"attributes"})
        types = {n: self.fields(t, "attributes", n) for n, t in raw_types.items()}
        scopes = self.mapping(raw.get("state"), {"member", "group", "course"}, "state", "notation 3.3", self.place(raw, "state"))
        state = {k: self.fields(scopes, k, f"state.{k}", True) for k in ("member", "group", "course")}
        agents = self.elements(raw, "agents", {"capabilities"})
        for n, a in agents.items():
            a["capabilities"] = self.names(a, "capabilities", n)
        services = {n: (self.fields(s, "inputs", n), self.fields(s, "outputs", n))
                    for n, s in self.elements(raw, "services", {"inputs", "outputs"}).items()}
        out = Model(name, ["TRAINER", "LEARNER", *roles], goals, competences, strategies, types, state, agents,
                    services, self.resources(raw), {}, self.source, titles(raw_competences), titles(raw_types))
        for p in self.sequence_of(raw, "processes", "model", "notation 4"):
            process = self.process(p)
            if process:
                out.processes[process.name] = process
        return out

    def elements(self, raw, key, keys) -> Dict[str, dict]:
        out = {}
        for i, e in enumerate(self.sequence_of(raw, key, "model", "notation 3")):
            if not isinstance(e, dict):
                self.problem("notation 3", "model", f"`{key}` holds mappings with a `name`, not {_short(e)}", self.place(raw[key], i))
                continue
            name = self.declare(e, "name", KINDS[key], key)
            self.mapping(e, ELEMENT_KEYS | keys, name, "notation 3")
            self.texts(e, name)
            out[name] = e
        return out

    def resources(self, raw) -> Dict[str, dict]:
        out = self.elements(raw, "resources", {"type", "uri", "modality", "duration", "capacity"})
        for n, r in out.items():
            self.literal(r, "type", n, "EResourceType EPhysicalResourceType", "notation 3.4")
            self.literal(r, "modality", n, "EModality")
            self.duration(r, "duration", n)
            physical = r.get("type") in ENUMERATIONS["EPhysicalResourceType"]
            needs, never = ("capacity", "uri") if physical else ("uri", "capacity")
            if r.get("type") is None:
                self.problem("notation 3.4", n, "`type` is missing", self.place(r))
            elif r.get(needs) is None or r.get(never) is not None:
                self.problem("notation 3.4", n, f"a resource of type {r['type']} has `{needs}` and no `{never}`", self.place(r))
            r["capacity"] = self.number(r, "capacity", n, "notation 3.4", None, 0)
        return out

    def fields(self, raw, key, owner, state=False) -> Dict[str, Field]:
        """The attributes of a state scope, an artifact type, a process or a service."""
        out = {}
        for i, r in enumerate(self.sequence_of(raw, key, owner, "notation 3.3")):
            if not isinstance(r, dict):
                self.problem("notation 3.3", owner, f"an attribute has `name` and `type`, not {_short(r)}", self.place(raw[key], i))
                continue
            name = self.declare(r, "name", "Attribute", owner)
            self.mapping(r, ELEMENT_KEYS | {"type", "default"} | ({"provided"} if state else set()), name, "notation 3.3")
            out[name] = Field(name, self.type(r, name), self.expression(r, "default", name), state and self.flag(r, "provided", name))
        return out

    def type(self, raw, name) -> Type:
        self.note(raw, "type", name)
        if raw.get("type") is None:
            self.problem("notation 3.3", name, "`type` is missing", self.place(raw))
            return Type("nothing", True)
        return Type.parse(raw["type"])

    # -- processes and nodes

    def process(self, raw) -> Optional[Process]:
        if not isinstance(raw, dict) or "process" not in raw:
            self.problem("notation 4", "model", "a process starts with `process: <name>`", self.place(raw))
            return None
        name = self.declare(raw, "process", "Process", "model")
        self.mapping(raw, PROCESS_KEYS, name, "notation 4")
        self.note(raw, "sequence", name)
        roles = {}
        cast = self.mapping(raw.get("roles"), None, name, "notation 4", self.place(raw, "roles"))
        for role, n in cast.items():
            m = CARDINALITY_RE.fullmatch(str(n)) if not isinstance(n, bool) else None
            low, high = (int(m[1][:9]), m[2] or m[1]) if m else (0, "*")
            roles[role] = (low, None if high == "*" else int(high[:9]))
            self.note(cast, role, name, f"roles.{role}")
            if not m or (roles[role][1] is not None and roles[role][1] < low):
                self.problem("notation 9.3", name, f"the cardinality of {role} is n, n..m or n..*, not {_short(n)}", self.place(cast, role))
        return Process(name, *self.texts(raw, name), roles, self.names(raw, "goals", name), self.names(raw, "strategies", name),
                       self.fields(raw, "inputs", name), self.fields(raw, "outputs", name), self.sequence(raw, "sequence", name))

    def sequence(self, raw, key, element) -> List[Node]:
        lines = self.sequence_of(raw, key, element, "notation 1.1")
        nodes = [self.node(r, self.place(lines, i), element) for i, r in enumerate(lines)]
        if None in nodes or (key in raw and raw[key] is not None and not isinstance(raw[key], list)):
            self.source.unread.add(element)
        return [n for n in nodes if n]

    def node(self, r, place, element) -> Optional[Node]:
        found = [k for k in NODE_KEYS if isinstance(r, dict) and k in r]
        if "forEach" in found and len(found) == 2 and found[0] in ("activity", "update"):      # notation §9.1
            outer = LocatedMap({k: r[k] for k in RUN_KEYS if k in r})
            inner = LocatedMap({k: v for k, v in r.items() if k not in RUN_KEYS})
            for part in (outer, inner):
                part.place, part.places = self.place(r), getattr(r, "places", {})
            outer["sequence"] = LocatedList([inner])
            return self.n_forEach(outer, element)
        if len(found) != 1:
            self.problem("notation 1.1", element, f"a node has exactly one of {', '.join(NODE_KEYS)}; found "
                                                  f"{', '.join(found) if found else 'none'}", self.place(r) or place)
            return None
        kind = found[0]
        named = r[kind] if kind in ("activity", "update", "wait") and isinstance(r[kind], str) else r.get("name")
        self.mapping(r, NODE_KEYS[kind], named if isinstance(named, str) else element, "notation 1.1")
        return getattr(self, "n_" + kind)(r, element)

    def n_if(self, r, element):
        n = If(self.block_name(r, "if"), *self.texts(r, element))
        n.condition = self.required(r, "if", n.name)
        if r.get("then") is None:
            self.problem("notation 7.1", n.name if r.get("name") else element, "an `if` block has `then`", self.place(r))
        n.branches = {"THEN": self.sequence(r, "then", n.name), "ELSE": self.sequence(r, "else", n.name)}
        return n

    def branches(self, r, key, name) -> Dict[str, List[Node]]:
        labelled = self.mapping(r[key], None, name, "notation 1.1", self.place(r, key))
        for label in labelled:
            self.note(labelled, label, name, f"branch {label}")
        return {str(label): self.sequence(labelled, label, name) for label in labelled}

    def n_parallel(self, r, element):
        n = Parallel(self.block_name(r, "parallel"), *self.texts(r, element))
        n.branches = self.branches(r, "parallel", n.name)
        return n

    def n_choice(self, r, element):
        n = Choice(self.block_name(r, "choice"), *self.texts(r, element))
        n.by, n.timeout = self.required(r, "by", n.name), self.duration(r, "timeout", n.name)
        n.default = None if r.get("default") is None else str(r["default"])
        self.note(r, "default", n.name)
        n.branches = self.branches(r, "choice", n.name)
        return n

    def n_repeat(self, r, element):
        n = Repeat(self.block_name(r, "repeat"), *self.texts(r, element))
        n.until = self.required(r, "until", n.name)
        if r.get("maxIterations") is None:
            self.problem("12.2", n.name, "`maxIterations` is missing", self.place(r))
        n.max_iterations = self.number(r, "maxIterations", n.name, "12.2", 1, 1)
        self.note(r, "repeat", n.name)
        n.sequence = self.sequence(r, "repeat", n.name)
        return n

    def n_forEach(self, r, element):
        n = ForEach(self.block_name(r, "forEach"), *self.texts(r, element))
        n.over, n.order_by = self.required(r, "forEach", n.name), self.expression(r, "orderBy", n.name)
        n.sequential = self.literal(r, "concurrency", n.name, "EConcurrency") == "SEQUENTIAL"
        c = self.mapping(r.get("completion"), {"atLeast", "fraction", "timeout"}, n.name, "notation 7.4", self.place(r, "completion"))
        if "completion" in r and len(c) != 1:
            self.problem("12.2", n.name, "`completion` has exactly one of atLeast, fraction and timeout", self.place(r, "completion"))
        n.at_least, n.fraction = self.expression(c, "atLeast", n.name), self.expression(c, "fraction", n.name)
        n.timeout = self.duration(c, "timeout", n.name)
        self.note(r, "sequence", n.name)
        n.sequence = self.sequence(r, "sequence", n.name)
        return n

    def effects(self, r, element) -> List[Effect]:
        out, lines = [], self.sequence_of(r, "effects", element, "notation 5.4")
        for i, text in enumerate(lines):
            parsed = self.expression(lines, i, element, f"effects.{len(out)}", X.parse_effect)
            if parsed:
                out.append(Effect(*parsed, str(text)))
        return out

    def n_update(self, r, element):
        name = self.declare(r, "update", "FlowNode", element)
        return Update(name, *self.texts(r, name), self.effects(r, name))

    def n_wait(self, r, element):
        name = self.declare(r, "wait", "FlowNode", element)
        return Wait(name, *self.texts(r, name), self.duration(r, "after", name), self.expression(r, "at", name))

    def n_activity(self, r, element):
        name = self.declare(r, "activity", "Activity", element)
        a = Activity(name, *self.texts(r, name), type=self.literal(r, "type", name, "EActivityType"),
                     modality=self.literal(r, "modality", name, "EModality"), calls=self.text(r, "calls", name),
                     invokes=self.text(r, "invokes", name), agents=self.names(r, "agents", name),
                     resources=self.names(r, "resources", name), duration=self.duration(r, "duration", name),
                     timeout=self.duration(r, "timeout", name), uses=self.expression(r, "uses", name))
        a.goals = self.goals(r, name)
        arguments = self.mapping(r.get("with"), None, name, "notation 5.6", self.place(r, "with"))
        a.arguments = {k: self.expression(arguments, k, name, f"with.{k}") or MISSING for k in arguments}
        a.performers = self.performers(r, name)
        for i, q in enumerate(self.sequence_of(r, "requires", name, "notation 5.8")):
            if not isinstance(q, dict):                                        # notation §9.6
                a.requires.append((self.expression(r["requires"], i, name, f"requires.{i}") or MISSING, None))
                continue
            self.mapping(q, {"if", "goal"}, name, "notation 5.8")
            a.requires.append((self.required(q, "if", name, f"requires.{i}"), self.text(q, "goal", name)))
        for i, o in enumerate(self.sequence_of(r, "outputs", name, "notation 5.4")):
            if isinstance(o, dict):
                a.outputs.append(self.output(o, name))
            else:
                self.problem("notation 5.4", name, f"an output has `name` and `type`, not {_short(o)}", self.place(r["outputs"], i))
        if "adaptive" in r:
            a.adaptive = self.adaptive(r, name)
        a.effects = self.effects(r, name)
        for key in ("onUnmet", "onTimeout", "onError"):
            if key in r:
                self.note(r, key, name)
                a.handlers[key] = self.handler(r, key, name)
        return a

    def goals(self, r, name):
        listed = r.get("goals")
        if isinstance(listed, list):                                           # notation §9.5
            marked = LocatedMap(goals=["@" + str(g).lstrip("@") for g in listed])
            marked.places = {"goals": self.place(r, "goals")}
            return self.expression(marked, "goals", name)
        return self.expression(r, "goals", name)

    def performers(self, r, name) -> Dict[str, Any]:
        people = r.get("performers")
        if isinstance(people, list):                                           # notation §9.2
            for i, role in enumerate(people):
                self.note(people, i, name, f"performers.{role}")
                if people.index(role) != i:
                    self.problem("12.4", name, f"the role {role} is listed twice", self.place(people, i))
            return {str(role): ("call", "people", (("const", str(role)),)) for role in people}
        if not isinstance(people, (dict, type(None))):
            self.source.unread.add((name, "performers"))
        people = self.mapping(people, None, name, "notation 5.2", self.place(r, "performers"))
        return {role: self.expression(people, role, name, f"performers.{role}") or MISSING for role in people}

    def output(self, o, activity) -> Output:
        name = self.declare(o, "name", "Output", activity)
        self.mapping(o, ELEMENT_KEYS | {"type", "default", "authors", "given", "previous", "ensure"}, name, "notation 5.4")
        given = self.mapping(o.get("given"), None, name, "notation 5.5", self.place(o, "given"))
        return Output(name, self.type(o, name), self.expression(o, "default", name), False, self.expression(o, "authors", name),
                      {k: self.expression(given, k, name, f"given.{k}") or MISSING for k in given},
                      self.expression(o, "previous", name), self.expression(o, "ensure", name))

    def adaptive(self, r, name) -> Adaptive:
        self.note(r, "adaptive", name)
        d = self.mapping(r["adaptive"], {"constraints", "generator", "reads", "until", "maxIterations", "fallback"}, name,
                         "notation 5.7", self.place(r, "adaptive"))
        constraints = self.mapping(d.get("constraints"), CONSTRAINT_KEYS, name, "notation 5.7", self.place(d, "constraints"))
        self.number(constraints, "maxActivities", name, "notation 5.7", None, 0)
        self.duration(constraints, "maxDuration", name)
        self.literal(constraints, "lastType", name, "EActivityType")
        lists = {}
        for key, enumeration in (("modalities", "EModality"), ("types", "EActivityType"), ("requiredTypes", "EActivityType"),
                                 ("agents", None), ("resources", None), ("strategies", None)):
            if key in constraints:
                lists[key] = self.names(constraints, key, name, "notation 5.7")
            for v in lists.get(key, ()):
                if enumeration and v not in ENUMERATIONS[enumeration]:
                    self.problem("notation 5.7", name, f"`{key}`: {v} is not a {enumeration}", self.place(constraints, key))
        reads = None
        if "reads" in d:
            self.note(d, "reads", name)
            lines, reads = self.sequence_of(d, "reads", name, "notation 5.7"), []
            for i, _ in enumerate(lines):
                path = self.expression(lines, i, name, f"reads.{len(reads)}", X.parse_path)
                if path:
                    reads.append(path)
            if d["reads"] is None or d["reads"] == []:
                self.problem("notation 5.7", name, "`reads` is a list of at least one state path; leave it out to pass "
                                                   "everything", self.place(d, "reads"))
        return Adaptive({**constraints, **lists}, self.text(d, "generator", name), self.expression(d, "until", name),
                        self.number(d, "maxIterations", name, "notation 5.7", 1, 1), self.text(d, "fallback", name), reads)

    def handler(self, r, key, name) -> Handler:
        h = self.mapping(r[key], {"do", "jumpTo", "maxAttempts", "exhausted"}, name, "notation 8", self.place(r, key))
        self.note(h, "jumpTo", name, f"{key}.jumpTo")
        do = h.get("do")
        if do is not None and (not isinstance(do, dict) or "activity" not in do):
            self.problem("notation 8", name, f"`{key}.do` is an activity", self.place(h, "do"))
            do = None
        if do is not None:
            self.mapping(do, ACTIVITY_KEYS, name, "notation 8")
        return Handler(self.n_activity(do, name) if do else None, self.text(h, "jumpTo", name),
                       self.number(h, "maxAttempts", name, "notation 8", 1, 1),
                       self.literal(h, "exhausted", name, "EExhausted") or "FAIL")


def _short(value) -> str:
    """A value in a message: never the whole of a long one."""
    text = {dict: "a mapping", list: "a list"}.get(type(value)) or ("a mapping" if isinstance(value, dict) else
                                                                    "a list" if isinstance(value, list) else repr(value))
    return text if len(text) <= 60 else text[:57] + "..."


# --------------------------------------------------------------------------- walking a process

def children(n: Node) -> List[List[Node]]:
    """The sequences inside a block."""
    if isinstance(n, (If, Choice, Parallel)):
        return list(n.branches.values())
    return [n.sequence] if isinstance(n, (ForEach, Repeat)) else []


def activities(nodes: List[Node]):
    """Every activity of a sequence, at any depth, handlers' `do` included."""
    for n in nodes:
        if isinstance(n, Activity):
            yield n
            for h in n.handlers.values():
                if h.do:
                    yield from activities([h.do])
        for inner in children(n):
            yield from activities(inner)


def bind_runs(typing: Typing, process: Process, nodes: List[Node], roots=frozenset(("course", "process"))):
    """Say for every `forEach` whether its element is `member` or `group`, from the type of its expression."""
    for n in nodes:
        inner = roots
        if isinstance(n, ForEach):
            over = typing.infer(n.over, Scope(roots, process))
            n.binds = {"Human": "member", "Group": "group"}.get(over.base if over else None)
            inner = roots | {n.binds}
        for sequence in children(n):
            bind_runs(typing, process, sequence, inner)


def _read(text: str) -> Tuple[Model, Reader]:
    reader = Reader()
    model = reader.model(load_yaml(text))
    typing = Typing(model, model.source.kinds)
    for p in model.processes.values():
        bind_runs(typing, p, p.sequence)
    return model, reader


def read_model(text: str) -> Model:
    """A model that was validated when it was stored."""
    model, reader = _read(text)
    if reader.issues:
        raise ModelError(reader.issues)
    return model


def check_model(text: str) -> Tuple[Optional[Model], List[ValidationIssue]]:
    """Every problem of a model, warnings included, in the order of the text."""
    from .validate import validate
    try:
        model, reader = _read(text)
    except ModelError as e:
        return None, e.issues
    issues = reader.issues + validate(model, model.processes.values(), model.source)
    return model, sorted(dict.fromkeys(issues), key=lambda i: (i.line or 0, i.column or 0))


def load_model(text: str) -> Model:
    """Read and validate a model."""
    model, issues = check_model(text)
    _raise_errors(issues)
    return model


def _raise_errors(issues: List[ValidationIssue]):
    errors = [i for i in issues if i.severity == "ERROR"]
    if errors:
        raise ModelError(errors)


def _read_fragment(model: Model, raw: dict) -> Tuple[Optional[Process], Reader]:
    reader = Reader()
    process = reader.process(raw)
    if process:
        bind_runs(Typing(model, {**model.source.kinds, **reader.source.kinds}), process, process.sequence)
    return process, reader


def read_fragment(model: Model, raw: dict) -> Process:
    """A fragment that was validated when it arrived."""
    process, reader = _read_fragment(model, raw)
    _raise_errors(reader.issues)
    return process


def check_fragment(model: Model, raw: dict) -> Tuple[Optional[Process], List[ValidationIssue]]:
    """A generated process on top of a model, and every problem of it, warnings included. It is a model of its own,
    so its names are its own (metamodel §10)."""
    from .validate import validate
    process, reader = _read_fragment(model, raw)
    issues = reader.issues + (validate(model, [process], reader.source, fragment=True) if process else [])
    return process, list(dict.fromkeys(issues))
