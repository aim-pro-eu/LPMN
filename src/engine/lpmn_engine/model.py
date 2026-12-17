"""Loads an LPMN v5 YAML model and expands every shorthand of notation §9.

The loader parses every expression and checks the names and the structure the engine relies on.
It is not the full validator of metamodel §12: run src/tools/check_v5.py as well.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

import yaml

from . import expr as X


class ModelError(ValueError):
    def __init__(self, issues: List[str]):
        super().__init__("\n".join(issues))
        self.issues = issues


# --------------------------------------------------------------------------------------- classes

@dataclass(frozen=True)
class Type:
    base: str
    is_set: bool = False
    optional: bool = False

    @classmethod
    def parse(cls, text: Any) -> "Type":
        t = str(text).strip()
        bare = re.sub(r"\s*\|\s*null$", "", t)
        m = re.fullmatch(r"Set<\s*(\w+)\s*>", bare)
        return cls(m.group(1) if m else bare, bool(m), bare != t)

    def __str__(self):
        return (f"Set<{self.base}>" if self.is_set else self.base) + (" | null" if self.optional else "")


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
    at_least: Optional[int] = None
    fraction: Optional[float] = None
    timeout: Optional[timedelta] = None


@dataclass
class Repeat(Node):
    sequence: List[Node] = field(default_factory=list)
    until: Any = None
    max_iterations: int = 1


@dataclass
class Process(Node):
    roles: Dict[str, Tuple[int, Optional[int]]] = field(default_factory=dict)
    inputs: Dict[str, Field] = field(default_factory=dict)
    outputs: Dict[str, Field] = field(default_factory=dict)
    sequence: List[Node] = field(default_factory=list)


@dataclass
class Model:
    name: str
    roles: List[str]
    goals: Dict[str, Tuple[str, float]]       # goal -> competence, target level
    competences: List[str]
    artifact_types: Dict[str, Dict[str, Field]]
    state: Dict[str, Dict[str, Field]]        # member, group, course
    agents: Dict[str, dict]
    services: Dict[str, Tuple[Dict[str, Field], Dict[str, Field]]]
    resources: Dict[str, dict]
    processes: Dict[str, Process]
    elements: set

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
                                           "tag:yaml.org,2002:int", "tag:yaml.org,2002:float")]
    for c, rs in yaml.SafeLoader.yaml_implicit_resolvers.items()}
for _tag, _re, _first in (("bool", r"true|True|TRUE|false|False|FALSE", "tTfF"),
                          ("int", r"[-+]?[0-9]+", "-+0123456789"),
                          ("float", r"[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?", "-+.0123456789")):
    _Yaml12.add_implicit_resolver(f"tag:yaml.org,2002:{_tag}", re.compile(f"^(?:{_re})$"), list(_first))


def _no_duplicates(loader, node, deep=False):
    keys = [loader.construct_object(k, deep=True) for k, _ in node.value]
    for k in keys:
        if keys.count(k) > 1:
            raise ModelError([f"line {node.start_mark.line + 1}: key {k!r} is written twice"])
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


_Yaml12.add_constructor("tag:yaml.org,2002:map", _no_duplicates)


def load_yaml(text: str) -> dict:
    return yaml.load(text, Loader=_Yaml12)


# ---------------------------------------------------------------------------------------- loader

BUILTIN = {"member": {"mastery", "groups"}, "group": {"members"},
           "artifact": {"authors", "activity", "createdAt", "previous"}}
NODE_KEYS = {"activity": Activity, "update": Update, "wait": Wait, "if": If, "parallel": Parallel,
             "choice": Choice, "repeat": Repeat}


@dataclass(frozen=True)
class _Ctx:
    process: str
    roots: frozenset                           # course, process, and member/group inside a block
    member: bool = False


class Loader:
    def __init__(self, raw: dict, base: Optional[Model] = None):
        self.raw, self.base, self.issues, self.auto = raw, base, [], 0
        self.elements = set(base.elements) if base else set()
        self.own: set = set()

    def issue(self, where, text): self.issues.append(f"{where}: {text}")

    def element(self, name, where):
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]\w*", name):
            self.issue(where, f"{name!r} is not an identifier")
        elif name in self.own:
            self.issue(where, f"the name {name} is used twice")
        self.own.add(name)
        self.elements.add(name)
        return name

    def auto_name(self, kind):
        self.auto += 1
        return f"_{kind}_{self.auto}"

    # -- expressions

    def _parse(self, parser, source, where):
        try:
            return parser(source)
        except X.ExprSyntaxError as e:
            self.issue(where, str(e))
            return None

    def expr(self, source, where, ctx: _Ctx, outputs=None, variables=()):
        tree = self._parse(X.parse, source, where)
        if tree is not None:
            self.pending.append((tree, where, ctx, outputs, frozenset(variables)))
        return tree

    def duration(self, source, where):
        return None if source is None else self._parse(X.parse_duration, source, where)

    def fields(self, raws, where, cls=Field) -> Dict[str, Field]:
        out = {}
        for r in raws or []:
            name = self.element(r["name"], where)
            default = None
            if "default" in r:
                default = self._parse(X.parse, r["default"], f"{where}.{name}")
            out[name] = cls(name, Type.parse(r["type"]), default, bool(r.get("provided")))
        return out

    # -- model

    def load(self) -> Model:
        raw, self.pending = self.raw, []
        named = lambda key: {self.element(r["name"], key): r for r in raw.get(key) or []}
        state = raw.get("state") or {}
        services = {n: (self.fields(s.get("inputs"), n), self.fields(s.get("outputs"), n))
                    for n, s in named("services").items()}
        self.model = Model(
            name=raw.get("model", ""),
            roles=["TRAINER", "LEARNER"] + list(named("roles")),
            goals={n: (g["competence"], g.get("targetLevel", 1.0)) for n, g in named("goals").items()},
            competences=list(named("competences")),
            artifact_types={n: self.fields(t.get("attributes"), n) for n, t in named("artifactTypes").items()},
            state={k: self.fields(state.get(k), f"state.{k}") for k in ("member", "group", "course")},
            agents=named("agents"), services=services, resources=named("resources"),
            processes={}, elements=self.elements)
        named("strategies")
        for p in raw.get("processes") or []:
            self.process(p)
        if not self.model.processes:
            self.issue("model", "no processes")
        self.finish()
        return self.model

    def fragment(self, raw: dict) -> Process:
        """Load a generated process on top of a model. Its names are its own (metamodel §10)."""
        self.model, self.pending = self.base, []
        p = self.process(raw, register=False)
        self.finish(p)
        return p

    def finish(self, fragment: Optional[Process] = None):
        processes = {**self.model.processes, **({fragment.name: fragment} if fragment else {})}
        for p in ([fragment] if fragment else self.model.processes.values()):
            self.structure(p, p.sequence, [p.sequence])
        if self.issues:
            raise ModelError(self.issues)
        m = self.model
        for tree, where, ctx, outputs, variables in self.pending:
            proc = processes[ctx.process]
            attrs = {"member": BUILTIN["member"] | set(m.state["member"]),
                     "group": BUILTIN["group"] | set(m.state["group"]),
                     "course": set(m.state["course"]),
                     "process": set(proc.inputs) | set(proc.outputs)}
            if outputs is not None:
                attrs["output"] = set(m.outputs_of(outputs))
                variables = variables | {"output"}
            for e in X.check(tree, X.Names(self.elements, ctx.roots, variables | {"attempt"}, attrs)):
                self.issue(where, e)
        if not fragment:
            self.recursion()
        if self.issues:
            raise ModelError(self.issues)

    def recursion(self):
        calls: Dict[str, set] = {}
        for p in self.model.processes.values():
            calls[p.name] = {c for a in activities(p.sequence)
                             for c in (a.calls, a.adaptive and a.adaptive.fallback) if c}

        def visit(n, seen):
            if n in seen:
                self.issue(n, "the process calls itself")
                return
            for c in calls[n]:
                visit(c, seen | {n})
        for n in calls:
            visit(n, frozenset())

    def process(self, raw, register=True) -> Process:
        name = self.element(raw["process"], "process")
        roles = {}
        for role, n in (raw.get("roles") or {}).items():
            lo, _, hi = str(n).partition("..")
            roles[role] = (int(lo), None if hi == "*" else int(hi or lo))
        p = Process(name, raw.get("title", ""), raw.get("description", ""), roles,
                    self.fields(raw.get("inputs"), name), self.fields(raw.get("outputs"), name))
        if register:
            self.model.processes[name] = p
        ctx = _Ctx(name, frozenset(("course", "process")))
        p.sequence = self.sequence(raw.get("sequence"), name, ctx)
        return p

    def sequence(self, raws, where, ctx) -> List[Node]:
        return [self.node(r, f"{where}[{i}]", ctx) for i, r in enumerate(raws or [])]

    def node(self, r: dict, where, ctx) -> Node:
        if "forEach" in r and ("activity" in r or "update" in r):              # notation §9.1
            outer = {k: r[k] for k in ("forEach", "concurrency", "orderBy", "completion") if k in r}
            inner = {k: v for k, v in r.items() if k not in outer}
            return self.for_each({**outer, "sequence": [inner]}, where, ctx)
        if "forEach" in r:
            return self.for_each(r, where, ctx)
        kind = next((k for k in NODE_KEYS if k in r), None)
        if kind is None:
            self.issue(where, f"not a node: {sorted(r)}")
            return Update("invalid")
        return getattr(self, "n_" + kind)(r, where, ctx)

    def block_name(self, r, kind, where):
        return self.element(r["name"], where) if r.get("name") else self.auto_name(kind)

    def n_if(self, r, where, ctx):
        n = If(self.block_name(r, "if", where), condition=self.expr(r["if"], where, ctx))
        n.branches = {"THEN": self.sequence(r.get("then"), where, ctx),
                      "ELSE": self.sequence(r.get("else"), where, ctx)}
        return n

    def n_parallel(self, r, where, ctx):
        n = Parallel(self.block_name(r, "parallel", where))
        n.branches = {str(k): self.sequence(v, f"{where}.{k}", ctx) for k, v in r["parallel"].items()}
        return n

    def n_choice(self, r, where, ctx):
        n = Choice(self.block_name(r, "choice", where), r.get("title", ""), r.get("description", ""), by=self.expr(r.get("by"), where, ctx),
                   timeout=self.duration(r.get("timeout"), where), default=r.get("default"))
        n.branches = {str(k): self.sequence(v, f"{where}.{k}", ctx) for k, v in r["choice"].items()}
        if (n.timeout is None) != (n.default is None) or n.default not in (None, *n.branches):
            self.issue(where, "a choice needs both `timeout` and a `default` that is one of its labels, or neither")
        return n

    def n_repeat(self, r, where, ctx):
        n = Repeat(self.block_name(r, "repeat", where), until=self.expr(r["until"], where, ctx),
                   max_iterations=r["maxIterations"])
        n.sequence = self.sequence(r["repeat"], where, ctx)
        return n

    def for_each(self, r, where, ctx):
        n = ForEach(self.block_name(r, "forEach", where), over=self.expr(r["forEach"], where, ctx))
        n.sequential = r.get("concurrency") == "SEQUENTIAL"
        n.binds = {"Human": "member", "Group": "group"}.get(self.element_type(n.over, ctx, {}))
        if n.binds is None:
            self.issue(where, f"cannot tell whether `{r['forEach']}` gives people or groups")
            n.binds = "member"
        if n.binds in ctx.roots:
            self.issue(where, f"nested forEach blocks both bind `{n.binds}`")
        inner = _Ctx(ctx.process, ctx.roots | {n.binds})
        if "orderBy" in r:
            n.order_by = self.expr(r["orderBy"], where, inner)
        c = r.get("completion") or {}
        n.at_least, n.fraction = c.get("atLeast"), c.get("fraction")
        n.timeout = self.duration(c.get("timeout"), where)
        n.sequence = self.sequence(r["sequence"], where, inner)
        return n

    def element_type(self, tree, ctx, bound) -> Optional[str]:
        """Human, Group or the declared type of the elements of an expression, if it can be told."""
        if tree is None:
            return None
        kind = tree[0]
        if kind == "root":
            return {"member": "Human", "group": "Group"}.get(tree[1])
        if kind == "bound":
            return bound.get(tree[1])
        if kind == "call" and tree[1] == "people":
            return "Human"
        if kind == "set" and tree[1]:
            return self.element_type(tree[1][0], ctx, bound)
        if kind == "pred" and tree[1] == "filter":
            return self.element_type(tree[3], ctx, bound)
        if kind == "value" and tree[1] == "collect":
            return self.element_type(tree[4], ctx, {**bound, tree[2]: self.element_type(tree[3], ctx, bound)})
        if kind == "nav":
            attr = tree[2]
            if attr in ("members", "authors"):
                return "Human"
            if attr == "groups" and tree[1] != ("root", "course"):
                return "Group"
            if tree[1] == ("root", "course"):
                f = self.model.state["course"].get(attr)
            elif tree[1] == ("root", "process"):
                p = self.model.processes.get(ctx.process)
                f = p and (p.inputs.get(attr) or p.outputs.get(attr))
            else:
                owner = self.element_type(tree[1], ctx, bound)
                f = {"Human": self.model.state["member"], "Group": self.model.state["group"]}.get(
                    owner, self.model.artifact_types.get(owner, {})).get(attr)
            return f.type.base if f else None
        return None

    def effects(self, raws, where, ctx, activity) -> List[Effect]:
        out = []
        for text in raws or []:
            parsed = self._parse(X.parse_effect, text, where)
            if parsed is None:
                continue
            (root, attr, key), op, value = parsed
            self.pending.append((value, where, ctx, activity, frozenset()))
            p = self.model.processes.get(ctx.process)
            f = (self.model.state.get(root, {}).get(attr) if root != "process" else p and p.outputs.get(attr))
            mastery = root == "member" and attr == "mastery" and key in self.model.competences
            if root not in ctx.roots:
                self.issue(where, f"`{text}` writes `{root}`, which is not available here")
            elif not mastery and root == "process" and p is None:
                pass                                                    # a fragment: checked at runtime
            elif not mastery and f is None:
                self.issue(where, f"`{text}` writes a path that does not exist")
            elif f and f.provided:
                self.issue(where, f"`{text}` writes a provided attribute")
            elif op == "ADD" and not (f and f.type.is_set):
                self.issue(where, f"`{text}` adds to something that is not a set")
            out.append(Effect((root, attr, key), op, value, str(text)))
        return out

    def reads(self, raws, where, ctx) -> List[Tuple[str, str, Optional[str]]]:
        """The state paths passed to a fragment generator (metamodel §12.7)."""
        if not isinstance(raws, list) or not raws:
            self.issue(where, "`reads` is a list of at least one state path; leave it out to pass everything")
            return []
        out = []
        for text in raws:
            path = self._parse(X.parse_path, text, where)
            if path is None:
                continue
            root, attr, key = path
            process = self.model.processes.get(ctx.process)
            if root not in ctx.roots:
                self.issue(where, f"`reads` names `{text}`, which is not available here")
            elif root == "member" and attr == "mastery":
                if key and key not in self.model.competences:
                    self.issue(where, f"`reads` names the unknown competence {key}")
            elif key or (attr not in self.model.state.get(root, {}) if root != "process"
                         else process and attr not in {**process.inputs, **process.outputs}):
                self.issue(where, f"`reads` names `{text}`, which does not exist")
            out.append(path)
        return out

    def n_update(self, r, where, ctx):
        n = Update(self.element(r["update"], where), r.get("title", ""))
        n.effects = self.effects(r.get("effects"), n.name, ctx, None)
        return n

    def n_wait(self, r, where, ctx):
        n = Wait(self.element(r["wait"], where), r.get("title", ""), after=self.duration(r.get("after"), where))
        if "at" in r:
            n.at = self.expr(r["at"], where, ctx)
        if (n.after is None) == (n.at is None):
            self.issue(where, "a wait has exactly one of `after` and `at`")
        return n

    def goal_set(self, raw, where, ctx, variables=()):
        if raw is None:
            return None
        if isinstance(raw, list):
            raw = ["@" + str(g).lstrip("@") for g in raw]                      # notation §9.5
        return self.expr(raw, where, ctx, variables=variables)

    def n_activity(self, r, where, ctx, handled=()):
        name = where = self.element(r["activity"], where)
        a = Activity(name, r.get("title", ""), r.get("description", ""), type=r.get("type"), modality=r.get("modality"),
                     calls=r.get("calls"), invokes=r.get("invokes"), agents=list(r.get("agents") or []),
                     resources=list(r.get("resources") or []), duration=self.duration(r.get("duration"), where),
                     timeout=self.duration(r.get("timeout"), where))
        a.goals = self.goal_set(r.get("goals"), where, ctx, handled)
        a.arguments = {k: self.expr(v, where, ctx) for k, v in (r.get("with") or {}).items()}
        people = r.get("performers") or {}
        if isinstance(people, list):                                           # notation §9.2
            people = {role: f"people({role})" for role in people}
        a.performers = {role: self.expr(v, where, ctx) for role, v in people.items()}
        for role in a.performers:
            if role not in self.model.roles:
                self.issue(where, f"unknown role {role}")
        a.uses = self.expr(r["uses"], where, ctx) if "uses" in r else None
        for q in r.get("requires") or []:
            q = q if isinstance(q, dict) else {"if": q}                        # notation §9.6
            a.requires.append((self.expr(q["if"], where, ctx), q.get("goal")))
        for o in r.get("outputs") or []:
            f = Output(self.element(o["name"], where), Type.parse(o["type"]))
            f.authors = self.expr(o["authors"], where, ctx, a) if "authors" in o else None
            f.given = {k: self.expr(v, where, ctx, a) for k, v in (o.get("given") or {}).items()}
            f.previous = self.expr(o["previous"], where, ctx, a) if "previous" in o else None
            f.ensure = self.expr(o["ensure"], where, ctx, a) if "ensure" in o else None
            a.outputs.append(f)
        if "adaptive" in r:
            d = r["adaptive"] or {}
            a.adaptive = Adaptive(d.get("constraints") or {}, d.get("generator"),
                                  self.expr(d["until"], where, ctx) if "until" in d else None,
                                  d.get("maxIterations", 1), d.get("fallback"),
                                  self.reads(d["reads"], where, ctx) if "reads" in d else None)
            if a.adaptive.until is None and "member" not in ctx.roots:
                self.issue(where, "an adaptive activity outside a forEach over people needs `until`")
        a.effects = self.effects(r.get("effects"), where, ctx, a)
        for key in ("onUnmet", "onTimeout", "onError"):
            if key in r:
                h = r[key] or {}
                a.handlers[key] = Handler(
                    self.n_activity(h["do"], where, ctx, ("unmet",) if key == "onUnmet" else ())
                    if "do" in h else None, h.get("jumpTo"), h.get("maxAttempts", 1), h.get("exhausted", "FAIL"))
        self.activity_rules(a)
        return a

    def activity_rules(self, a: Activity):
        known = (("calls", a.calls, {p["process"] for p in self.raw.get("processes") or []} | set(self.model.processes)),
                 ("invokes", a.invokes, self.model.services),
                 ("fallback", a.adaptive and a.adaptive.fallback,
                  {p["process"] for p in self.raw.get("processes") or []} | set(self.model.processes)))
        for key, value, where in known:
            if value and value not in where:
                self.issue(a.name, f"{key} names {value}, which does not exist")
        for kind, names, where in (("agent", a.agents, self.model.agents),
                                   ("resource", a.resources, self.model.resources),
                                   ("goal", [g for _, g in a.requires if g], self.model.goals)):
            for n in names:
                if n not in where:
                    self.issue(a.name, f"unknown {kind} {n}")
        if sum(map(bool, (a.calls, a.adaptive, a.invokes))) > 1:
            self.issue(a.name, "at most one of calls, adaptive and invokes")
        if not (a.calls or a.adaptive or a.invokes or a.performers or a.agents):
            self.issue(a.name, "nobody does this activity: it has no performers and no agents")
        if bool(a.requires) != ("onUnmet" in a.handlers):
            self.issue(a.name, "`requires` and `onUnmet` go together")
        if "onTimeout" in a.handlers and not a.timeout:
            self.issue(a.name, "`onTimeout` without `timeout`")

    def structure(self, p: Process, nodes: List[Node], scopes: List[List[Node]]):
        """Check arguments and handlers. `scopes` are the sequences of the enclosing scopes."""
        for n in nodes:
            if isinstance(n, Activity):
                self.activity_structure(n, scopes)
            elif isinstance(n, (If, Choice)):
                for b in n.branches.values():
                    self.structure(p, b, scopes)
            elif isinstance(n, Parallel):
                for b in n.branches.values():
                    self.structure(p, b, scopes + [b])
            elif isinstance(n, ForEach):
                self.structure(p, n.sequence, [n.sequence])                    # a jump stays in its run
            elif isinstance(n, Repeat):
                self.structure(p, n.sequence, scopes + [n.sequence])

    def activity_structure(self, a: Activity, scopes):
        if a.calls in self.model.processes or a.invokes in self.model.services:
            inputs = self.model.processes[a.calls].inputs if a.calls else self.model.services[a.invokes][0]
            for k in a.arguments:
                if k not in inputs:
                    self.issue(a.name, f"`with` gives {k}, which {a.calls or a.invokes} does not take")
            for f in inputs.values():
                if f.name not in a.arguments and f.default is None and not f.type.optional:
                    self.issue(a.name, f"`with` does not give the required input {f.name}")
        for key, h in a.handlers.items():
            if h.jump_to and h.jump_to != a.name and not any(find_path(s, h.jump_to) for s in scopes):
                self.issue(a.name, f"{key}.jumpTo: {h.jump_to} cannot be reached from here")
            if h.exhausted == "PROCEED" and key != "onUnmet":
                self.issue(a.name, "`PROCEED` is only for onUnmet")
            if h.do:
                self.activity_structure(h.do, scopes)


def activities(nodes: List[Node]):
    """Every activity of a sequence, at any depth, handlers' `do` included."""
    for n in nodes:
        if isinstance(n, Activity):
            yield n
            for h in n.handlers.values():
                if h.do:
                    yield from activities([h.do])
        elif isinstance(n, (If, Choice, Parallel)):
            for b in n.branches.values():
                yield from activities(b)
        elif isinstance(n, (ForEach, Repeat)):
            yield from activities(n.sequence)


def load_model(text: str) -> Model:
    return Loader(load_yaml(text)).load()


def load_fragment(model: Model, raw: dict) -> Process:
    return Loader({"processes": [raw]}, base=model).fragment(raw)
