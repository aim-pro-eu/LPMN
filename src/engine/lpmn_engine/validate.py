"""The validation rules of LPMN (docs/lpmn-metamodel.md §12), for models and for generated fragments.

Each problem names the section of its rule. Rules marked *(checked at runtime)* are the engine's,
and the constraints and soundness of a fragment are checked where it is received (engine.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

from . import expr as X
from . import model as M
from .types import (BOOL, BUILT_IN_TYPES, ENUMERATIONS, INT, ORDERED, PEOPLE, REAL, TIMESTAMP, Scope, Type, Typing)

IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
ROLE_RE = re.compile(r"[A-Z][A-Z0-9_]*")
PASCAL_CASE_RE = re.compile(r"[A-Z][A-Za-z0-9]*")
CAMEL_CASE_RE = re.compile(r"[a-z][A-Za-z0-9]*")
KEBAB_CASE_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
BUILT_IN_ATTRIBUTES = {"member": ("mastery", "groups"), "group": ("members",),
                       "artifact": ("authors", "activity", "createdAt", "previous")}


@dataclass(frozen=True)
class Where:
    """The surroundings of a node."""
    process: M.Process
    roots: frozenset
    scopes: Tuple[list, ...]                  # the sequences a jump may go to, from the outermost (§12.6)
    parallel: bool = False                    # inside a forEach whose runs go together
    unmet: bool = False                       # inside an onUnmet handler

    def scope(self, output=None, activity=True) -> Scope:
        variables = {"$attempt": INT} if activity else {}
        if self.unmet:
            variables["$unmet"] = Type("Prerequisite", True)
        return Scope(self.roots, self.process, variables, output)


def validate(model: M.Model, processes, source: M.Source, fragment=False) -> List[M.ValidationIssue]:
    """Every rule broken by a model, or by a fragment generated on top of one."""
    return _Validator(model, list(processes), source, fragment).run()


class _Validator:
    def __init__(self, model, processes, source, fragment):
        self.model, self.processes, self.source, self.fragment = model, processes, source, fragment
        kinds = {**model.source.kinds, **source.kinds} if fragment else source.kinds
        self.typing = Typing(model, kinds)
        self.issues: List[M.ValidationIssue] = []

    def run(self):
        self.names()
        if not self.fragment:
            self.declarations()
        for p in self.processes:
            self.process(p)
        self.recursion()
        return self.issues

    # -- reporting

    def issue(self, rule, element, message, slot=None, severity="ERROR"):
        places = self.source.places
        place = places.get((element, slot)) or places.get((element,))
        self.issues.append(self.source.issue(rule, element, message, severity, place))

    def slot(self, tree, scope: Scope, want: Optional[Type], element, slot):
        """An expression type-checks against the type of its slot (§12.8)."""
        if tree is not None and tree is not M.MISSING:
            for message in self.typing.check(tree, scope, want):
                self.issue("12.8", element, message, slot)

    def known(self, names, table, what, element, slot):
        """References name elements that exist."""
        for n in names:
            if n is not None and n not in table:
                self.issue("12.1", element, f"unknown {what} {n}", slot)

    # -- §12.1 names

    def names(self):
        first: Dict[str, M.Declared] = {}
        for d in self.source.declared:
            def wrong(message, rule="12.1", severity="ERROR"):
                self.issues.append(self.source.issue(rule, d.name, message, severity, d.place))
            if not IDENTIFIER_RE.fullmatch(d.name):
                wrong(f"{d.name!r} is not an identifier")
            elif d.name in first and first[d.name].kind == d.kind == "Role" and d.name in ("TRAINER", "LEARNER"):
                wrong("is predefined, and not declared again")
            elif d.name in first:
                wrong(f"the name {d.name} is used twice: it is already a {first[d.name].kind.lower()}")
            elif d.kind == "Role" and not ROLE_RE.fullmatch(d.name):
                wrong("a role name is in capitals")
            elif d.kind == "Artifact type" and (not PASCAL_CASE_RE.fullmatch(d.name) or d.name in BUILT_IN_TYPES):
                wrong("an artifact type name is in PascalCase and not the name of a built-in type")
            elif d.kind in ("Attribute", "Output") and not CAMEL_CASE_RE.fullmatch(d.name):
                wrong("the name of an attribute or output is in camelCase", "notation 1", "WARNING")
            first.setdefault(d.name, d)

    def declarations(self):
        m = self.model
        for n, (competence, _) in m.goals.items():
            self.known([competence], m.competences, "competence", n, "competence")
        for n, parent in m.competences.items():
            self.known([parent], m.competences, "competence", n, "parent")
        for n, a in m.agents.items():
            for c in a["capabilities"]:
                if not KEBAB_CASE_RE.fullmatch(c):
                    self.issue("12.1", n, f"the capability {c!r} is not in kebab-case", "capabilities")
        for scope, fields in m.state.items():
            self.fields(fields, BUILT_IN_ATTRIBUTES.get(scope, ()))
            for f in fields.values():
                if f.default is None and not f.type.optional and not f.provided:
                    self.issue("notation 3.3", f.name, "an attribute of the state has a `default`, or an optional type, or is `provided`")
        for fields in m.artifact_types.values():
            self.fields(fields, BUILT_IN_ATTRIBUTES["artifact"])
        for inputs, outputs in m.services.values():
            self.fields(inputs)
            self.fields(outputs)
        if not m.processes:
            self.issue("12.2", m.name, "a model has at least one process")

    def fields(self, fields: Dict[str, M.Field], built_in=()):
        for f in fields.values():
            if f.name in built_in:
                self.issue("12.1", f.name, f"the attribute {f.name} is built in, and not declared")
            self.slot(f.default, Scope(), self.type(f), f.name, "default")

    def type(self, f: M.Field) -> Optional[Type]:
        """The declared type, or None after reporting that there is no such type."""
        base = f.type.base
        if base.startswith("Set<") or (f.type.is_set and base.startswith("Set")):
            return self.issue("12.1", f.name, f"`{base}`: no type is a set of sets", "type")
        if base not in BUILT_IN_TYPES and base not in self.model.artifact_types and base != "nothing":
            hint = f"; an optional type is written `{base[:-1]} | null`" if base.endswith("?") else ""
            return self.issue("metamodel 11", f.name, f"unknown type `{base}`{hint}", "type")
        return f.type

    # -- §12.2 processes and flow

    def process(self, p: M.Process):
        self.known(p.roles, self.model.roles, "role", p.name, "roles")
        self.known(p.goals, self.model.goals, "goal", p.name, "goals")
        self.known(p.strategies, self.model.strategies, "strategy", p.name, "strategies")
        self.fields(p.inputs)
        self.fields(p.outputs)
        for f in p.outputs.values():
            if f.default is None and not f.type.optional:
                self.issue("12.5", f.name, "an output of a process is optional or has a default value")
        if self.fragment:
            self.no_required_inputs(p, p.name, "a generated fragment")
        self.filled(p.sequence, p.name, "the sequence of a process", "sequence")
        self.sequence(p.sequence, Where(p, frozenset(("course", "process")), (p.sequence,)))

    def filled(self, nodes, element, what, slot):
        if not nodes and element not in self.source.unread:
            self.issue("12.2", element, f"{what} has at least one node", slot)

    def no_required_inputs(self, p: M.Process, element, what):
        for f in p.inputs.values():
            if f.default is None and not f.type.optional:
                self.issue("12.3", element, f"{what} has no required inputs, but {p.name} requires {f.name}", "fallback")

    def sequence(self, nodes, where: Where):
        for n in nodes:
            getattr(self, "n_" + type(n).__name__)(n, where)

    def n_Update(self, n: M.Update, w: Where):
        if not n.effects:
            self.issue("metamodel 5.3", n.name, "an update step has at least one effect")
        self.effects(n, w, w.scope(activity=False))

    def n_Wait(self, n: M.Wait, w: Where):
        if (n.after is None) == (n.at is None):
            self.issue("12.2", n.name, "a wait has exactly one of `after` and `at`")
        self.slot(n.at, w.scope(activity=False), TIMESTAMP, n.name, "at")

    def n_If(self, n: M.If, w: Where):
        self.slot(n.condition, w.scope(activity=False), BOOL, n.name, "if")
        for b in n.branches.values():
            self.sequence(b, w)

    def n_Parallel(self, n: M.Parallel, w: Where):
        if len(n.branches) < 2:
            self.issue("12.2", n.name, "a parallel block has at least two branches")
        for label, b in n.branches.items():
            self.filled(b, n.name, f"the branch {label!r} of a parallel block", f"branch {label}")
            self.sequence(b, replace(w, scopes=(*w.scopes, b)))

    def n_Choice(self, n: M.Choice, w: Where):
        if len(n.branches) < 2:
            self.issue("12.2", n.name, "a choice has at least two branches")
        if (n.timeout is None) != (n.default is None):
            self.issue("12.2", n.name, "a choice has `timeout` if and only if it has `default`")
        elif n.default is not None and n.default not in n.branches:
            self.issue("12.2", n.name, f"`default`: {n.default!r} is not the label of a branch", "default")
        self.slot(n.by, w.scope(activity=False), PEOPLE, n.name, "by")
        for b in n.branches.values():
            self.sequence(b, w)

    def n_Repeat(self, n: M.Repeat, w: Where):
        self.slot(n.until, w.scope(activity=False), BOOL, n.name, "until")
        self.filled(n.sequence, n.name, "a repeat block", "repeat")
        self.sequence(n.sequence, replace(w, scopes=(*w.scopes, n.sequence)))

    def n_ForEach(self, n: M.ForEach, w: Where):
        scope = w.scope(activity=False)
        self.slot(n.over, scope, None, n.name, "forEach")
        if n.binds is None:
            found = self.typing.infer(n.over, scope)
            if found and n.over is not M.MISSING:
                self.issue("12.2", n.name, f"`forEach` gives a set of people or of groups, not {found}", "forEach")
        elif n.binds in w.roots:
            self.issue("12.2", n.name, f"nested `forEach` blocks both bind `{n.binds}`", "forEach")
        inner = replace(w, roots=w.roots | ({n.binds} if n.binds else {"member", "group"}),
                        scopes=(n.sequence,), parallel=w.parallel or not n.sequential)       # a jump stays in its run
        if n.order_by is not None:
            if not n.sequential:
                self.issue("12.2", n.name, "`orderBy` appears only with `concurrency: SEQUENTIAL`", "orderBy")
            self.slot(n.order_by, inner.scope(activity=False), None, n.name, "orderBy")
            key = self.typing.infer(n.order_by, inner.scope(activity=False))
            if key and (key.is_set or key.base not in (*ORDERED, "String")):
                self.issue("12.2", n.name, f"`orderBy` has a type that can be ordered, not {key}", "orderBy")
        self.slot(n.at_least, scope, INT, n.name, "atLeast")
        self.slot(n.fraction, scope, REAL, n.name, "fraction")
        if n.fraction and n.fraction[0] == "lit" and X.is_number(n.fraction[1]) and not 0 <= n.fraction[1] <= 1:
            self.issue("metamodel 5.4", n.name, "`fraction` is between 0 and 1", "fraction")
        self.filled(n.sequence, n.name, "a forEach block", "sequence")
        self.sequence(n.sequence, inner)

    def recursion(self):
        """No cycle of calls (§12.2). A fallback counts as a call: it too would never end."""
        named = {**self.model.processes, **{p.name: p for p in self.processes}}
        calls = {n: [c for a in M.activities(p.sequence) for c in (a.calls, a.adaptive and a.adaptive.fallback) if c in named]
                 for n, p in named.items()}
        done = set()

        def visit(n, path):
            if n in path:
                self.issue("12.2", n, "the process calls itself: " + " → ".join([*path[path.index(n):], n]))
            elif n not in done:
                for c in calls[n]:
                    visit(c, [*path, n])
                done.add(n)
        for p in self.processes:
            visit(p.name, [])

    # -- §12.3 activities

    def n_Activity(self, a: M.Activity, w: Where):
        m, scope = self.model, w.scope()
        own = {**m.processes, **({} if self.fragment else {p.name: p for p in self.processes})}
        self.known([a.calls], own, "process", a.name, "calls")
        self.known([a.invokes], m.services, "service", a.name, "invokes")
        self.known(a.agents, m.agents, "agent", a.name, "agents")
        self.known(a.resources, m.resources, "resource", a.name, "resources")
        self.known(a.performers, m.roles, "role", a.name, "performers")
        content = [k for k in ("calls", "adaptive", "invokes") if getattr(a, k)]
        if len(content) > 1:
            self.issue("12.3", a.name, f"an activity has at most one of calls, adaptive and invokes, not {' and '.join(content)}")
        if not content:
            unread = self.source.unread
            if not a.type and (a.name, "type") not in unread:
                self.issue("12.3", a.name, "an activity without calls, adaptive or invokes has a `type`")
            if not a.performers and not a.agents and (a.name, "performers") not in unread:
                self.issue("12.3", a.name, "nobody does this activity: it has no performers and no agents")
            if a.agents and not a.performers and "onError" not in a.handlers:
                self.issue("12.6", a.name, "agents do this activity and it has no `onError`: if one fails, the process fails",
                           "agents", "WARNING")
        if a.invokes and a.performers:
            self.issue("12.3", a.name, "an activity with `invokes` has no performers", "performers")
        if a.outputs and (a.calls or a.invokes):
            self.issue("12.3", a.name, "this activity has no `outputs`: they are those of "
                       + (f"the process {a.calls}" if a.calls else f"the service {a.invokes}"))
        self.arguments(a, own, scope)
        if a.adaptive:
            self.adaptive(a, w, own, scope)
        for role, people in a.performers.items():
            self.slot(people, scope, PEOPLE, a.name, f"performers.{role}")
        self.slot(a.goals, scope, Type("Goal", True), a.name, "goals")
        self.uses(a, scope)
        for i, (test, goal) in enumerate(a.requires):
            self.slot(test, scope, BOOL, a.name, f"requires.{i}")
            self.known([goal], m.goals, "goal", a.name, f"requires.{i}")
        outputs = self.outputs_of(a, own)
        self.outputs(a, scope, outputs)
        self.effects(a, w, w.scope(outputs))
        self.handlers(a, w)

    def outputs_of(self, a: M.Activity, processes) -> Dict[str, M.Field]:
        """As `Model.outputs_of`, but empty if the process does not exist, which is reported elsewhere."""
        source = a.calls or (a.adaptive and a.adaptive.fallback)
        if source:
            return processes[source].outputs if source in processes else {}
        if a.invokes:
            return self.model.services[a.invokes][1] if a.invokes in self.model.services else {}
        return {o.name: o for o in a.outputs}

    def arguments(self, a, processes, scope):
        if a.arguments and not (a.calls or a.invokes):
            self.issue("12.3", a.name, "`with` appears only with `calls` or `invokes`", "with")
        target = a.calls or a.invokes
        if target in processes:
            inputs = processes[target].inputs
        elif target in self.model.services:
            inputs = self.model.services[target][0]
        else:
            return
        for k, value in a.arguments.items():
            if k not in inputs:
                self.issue("12.3", a.name, f"`with` gives {k}, which {target} does not take", f"with.{k}")
            else:
                self.slot(value, scope, inputs[k].type, a.name, f"with.{k}")
        for f in inputs.values():
            if f.name not in a.arguments and f.default is None and not f.type.optional:
                self.issue("12.3", a.name, f"`with` does not give {f.name}, which {target} requires", "with")

    def uses(self, a, scope):
        self.slot(a.uses, scope, None, a.name, "uses")
        found = a.uses and self.typing.infer(a.uses, scope)
        if found and found.base not in ("Artifact", "nothing", "null", *self.model.artifact_types):
            self.issue("12.8", a.name, f"`uses` gives artifacts, not {found}", "uses")

    # -- §12.7 adaptation

    def adaptive(self, a, w, processes, scope):
        spec, m = a.adaptive, self.model
        if a.goals is None:
            self.issue("12.3", a.name, "an adaptive activity has `goals`", "adaptive")
        if spec.fallback and a.outputs:
            self.issue("12.3", a.name, f"this activity has no `outputs`: they are those of the fallback {spec.fallback}")
        self.known([spec.fallback], processes, "process", a.name, "fallback")
        if spec.fallback in processes:
            self.no_required_inputs(processes[spec.fallback], a.name, "a fallback")
        self.known([spec.generator], m.agents, "agent", a.name, "generator")
        for key, table, what in (("agents", m.agents, "agent"), ("resources", m.resources, "resource"),
                                 ("strategies", m.strategies, "strategy")):
            self.known(spec.constraints.get(key) or [], table, what, a.name, key)
        self.slot(spec.until, scope, BOOL, a.name, "until")
        if spec.until is None and "member" not in w.roots:
            self.issue("12.8", a.name, "an adaptive activity outside a `forEach` over people has `until`: the default reads `member`", "adaptive")
        for i, path in enumerate(spec.reads or []):
            problem = self.path_problem(path, w)
            if problem:
                self.issue("12.7", a.name, f"`reads`: {problem}", f"reads.{i}")

    def path_problem(self, path, w: Where) -> Optional[str]:
        """What is wrong with a state path (expressions §7), if anything."""
        root, attribute, key = path
        text = f"{root}.{attribute}" + (f"[@{key}]" if key else "")
        if root not in w.roots:
            return f"`{text}` is not available here"
        if root == "member" and attribute == "mastery":
            return f"`{text}` names the unknown competence {key}" if key and key not in self.model.competences else None
        known = {**w.process.inputs, **w.process.outputs} if root == "process" else self.model.state[root]
        return f"`{text}` does not exist" if key or attribute not in known else None

    # -- §12.5 outputs, effects and state

    def outputs(self, a: M.Activity, scope: Scope, fields):
        for o in a.outputs:
            self.slot(o.default, Scope(), self.type(o), o.name, "default")
            declared = self.model.artifact_types.get(o.type.base)
            if declared is None and (o.authors is not None or o.given or o.previous is not None):
                self.issue("12.5", o.name, "only an output of an artifact type has `authors`, `given` and `previous`")
                continue
            self.slot(o.authors, scope, PEOPLE, o.name, "authors")
            reading = replace(scope, output=fields)
            for k, value in o.given.items():
                if k not in declared:
                    self.issue("12.5", o.name, f"`given`: {o.type.base} has no attribute {k}", f"given.{k}")
                else:
                    self.slot(value, reading, declared[k].type, o.name, f"given.{k}")
                self.not_itself(o, value, f"given.{k}")
            self.slot(o.previous, reading, Type(o.type.base, optional=True), o.name, "previous")
            self.not_itself(o, o.previous, "previous")
            self.slot(o.ensure, reading, BOOL, o.name, "ensure")

    def not_itself(self, o, tree, slot):
        if tree is not None and o.name in X.outputs_read(tree):
            self.issue("12.5", o.name, f"`{slot.split('.')[0]}` does not read its own output", slot)

    def effects(self, n, w: Where, scope: Scope):
        for i, e in enumerate(n.effects):
            slot = f"effects.{i}"
            problem = self.target_problem(e, w)
            if problem:
                self.issue("12.5", n.name, f"`{e.text}` {problem}", slot)
                self.slot(e.value, scope, None, n.name, slot)
                continue
            root, attribute, key = e.target
            want = self.typing.attributes("Human" if root == "member" else "Group" if root == "group" else root,
                                          w.scope())[attribute]
            want = REAL if key else want
            self.slot(e.value, scope, Type(want.base, True) if e.op == "ADD" else want, n.name, slot)
            if w.parallel and e.op == "SET" and root == "process":
                self.issue("12.5", n.name, f"`{e.text}`: concurrent runs write an output of the process with `+=`", slot)
            if w.parallel and e.op == "SET" and root == "course":
                self.issue("12.5", n.name, f"`{e.text}`: concurrent runs overwrite each other", slot, "WARNING")

    def target_problem(self, e: M.Effect, w: Where) -> Optional[str]:
        root, attribute, key = e.target
        if root not in w.roots:
            return f"writes `{root}`, which is not available here"
        problem = self.path_problem(e.target, w)
        if problem or (root == "process" and attribute not in w.process.outputs):
            if root == "process" and attribute in w.process.inputs:
                return "writes an input of the process, which is read-only"
            return "writes a path that does not exist"
        if attribute == "mastery" and root == "member":
            return "adds to something that is not a set" if e.op == "ADD" else None
        field = (w.process.outputs if root == "process" else self.model.state[root])[attribute]
        if field.provided:
            return "writes a provided attribute"
        if e.op == "ADD" and not field.type.is_set:
            return "adds to something that is not a set"
        return None

    # -- §12.6 handlers

    def handlers(self, a: M.Activity, w: Where):
        if bool(a.requires) != ("onUnmet" in a.handlers):
            self.issue("12.6", a.name, "an activity has `requires` if and only if it has `onUnmet`")
        if "onTimeout" in a.handlers and a.timeout is None:
            self.issue("12.3", a.name, "an activity with `onTimeout` has `timeout`", "onTimeout")
        if a.handlers.get("onTimeout") == M.Handler():
            self.issue("notation 8", a.name, "an empty `onTimeout` changes nothing: the flow goes on after a timeout anyway",
                       "onTimeout", "WARNING")
        for key, h in a.handlers.items():
            if h.exhausted == "PROCEED" and key != "onUnmet":
                self.issue("12.6", a.name, f"`{key}`: PROCEED appears only on `onUnmet`", key)
            if h.jump_to and not any(M.find_path(s, h.jump_to) for s in w.scopes):
                self.issue("12.6", a.name, f"`{key}.jumpTo`: {h.jump_to} cannot be reached from here", f"{key}.jumpTo")
            if not h.do:
                continue
            goals = h.do.goals
            if key == "onUnmet" and h.do.adaptive and goals and ("var", "unmet") in X.walk(goals) and not all(
                    goal for _, goal in a.requires):
                self.issue("12.6", a.name, "the remediation works towards `goals($unmet)`, so every prerequisite has a `goal`", key)
            self.n_Activity(h.do, replace(w, unmet=w.unmet or key == "onUnmet"))
