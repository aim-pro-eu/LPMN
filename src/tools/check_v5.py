#!/usr/bin/env python3
"""Structural check of LPMN draft-5 models (lpmn-metamodel.md §12, the rules that need no full type checker).

Usage: python3 check_v5.py FILE.yaml [FILE.yaml ...]

Checks the YAML notation (kind keys, shorthands), names (identifiers, unique in the whole model, as Jjodel
requires), the block structure, handler jumps, effect targets, roles, calls and inputs, artifact outputs,
and reports draft-4 keys with their draft-5 replacement.
Expressions (lpmn-expressions.md) are checked lexically (binder syntax, roots, `member`/`group` scope), not type-checked.
Exit status 1 if any file has an error. Warnings do not fail.
"""
import re
import sys

import yaml

PREDEFINED_ROLES = {"TRAINER", "LEARNER"}
HANDLERS = ("onUnmet", "onTimeout", "onError")
EXHAUSTED = ("FAIL", "SKIP", "PROCEED")
ACTIVITY_TYPES = {"LECTURE", "STUDY", "EXERCISE", "ASSESSMENT", "DISCUSSION", "FEEDBACK", "APPROVAL",
                  "GROUP_FORMATION"}
MODALITIES = {"IN_PERSON", "ONLINE_SYNC", "ONLINE_ASYNC"}
BUILTIN_TYPES = {"Bool", "Int", "Real", "String", "Duration", "Timestamp", "Human", "Group", "Artifact",
                 "Role", "Competence", "Goal", "Strategy", "Activity", "FlowNode", "Resource", "Service",
                 "AgentProfile", "Prerequisite", "EModality", "EActivityType", "EBloomLevel"}

NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

MODEL_KEYS = {"model", "title", "description", "roles", "competences", "goals", "strategies",
              "artifactTypes", "state", "agents", "services", "resources", "processes"}
PROCESS_KEYS = {"process", "title", "description", "roles", "goals", "strategies", "inputs", "outputs",
                "sequence"}
FOREACH_KEYS = {"forEach", "concurrency", "orderBy", "completion"}
ACTIVITY_KEYS = {"activity", "title", "description", "type", "calls", "adaptive", "invokes", "with",
                 "performers", "agents", "modality", "duration", "timeout", "goals", "requires", "uses",
                 "resources", "outputs", "effects"} | set(HANDLERS) | FOREACH_KEYS
UPDATE_KEYS = {"update", "title", "description", "effects"} | FOREACH_KEYS
WAIT_KEYS = {"wait", "title", "description", "after", "at"}
BLOCK_KEYS = {
    "if": {"if", "then", "else", "name", "title", "description"},
    "parallel": {"parallel", "name", "title", "description"},
    "choice": {"choice", "by", "timeout", "default", "name", "title", "description"},
    "foreach": {"forEach", "sequence", "concurrency", "orderBy", "completion", "name", "title", "description"},
    "repeat": {"repeat", "until", "maxIterations", "name", "title", "description"},
}
HANDLER_KEYS = {"do", "jumpTo", "maxAttempts", "exhausted"}
ADAPTIVE_KEYS = {"constraints", "generator", "reads", "until", "maxIterations", "fallback"}
CONSTRAINT_KEYS = {"maxActivities", "maxDuration", "modalities", "types", "requiredTypes", "lastType",
                   "agents", "resources", "strategies"}
OUTPUT_KEYS = {"name", "type", "default", "description", "authors", "given", "previous", "ensure"}
ATTRIBUTE_KEYS = {"name", "type", "default", "provided", "description"}

# draft-4 key -> draft-5 replacement (reported wherever the key appears)
V4_KEYS = {
    "documentation": "description",
    "stateSchema": "state: { member, group, course }",
    "learnerAttributes": "state.member",
    "groupAttributes": "state.group",
    "contextAttributes": "state.course",
    "interface": "the keys directly under the process (people -> roles)",
    "tools": "services (of the model; agent profiles have none)",
    "input": "with",
    "prerequisites": "requires",
    "onPrerequisiteFailed": "onUnmet",
    "contributes": "goals",
    "estimatedDuration": "duration",
    "exitCondition": "until",
    "taskTypes": "types",
    "requiredTaskTypes": "requiredTypes",
    "lastTaskType": "lastType",
    "decision": "if / then / else",
    "exclusive": "choice",
    "timer": "wait",
    "deadline": "completion.timeout",
    "condition": "if",
    "set": "given",
    "id": "name (an element's name is its identifier; free text goes in `title`)",
}
ELEMENT_LISTS = ("roles", "competences", "goals", "strategies", "artifactTypes", "agents", "services", "resources")
ELEMENT_KEYS = {"name", "title", "description"}
AGENT_KEYS = ELEMENT_KEYS | {"capabilities"}
RESOURCE_KEYS = ELEMENT_KEYS | {"type", "uri", "modality", "duration", "capacity"}

EFFECT_RE = re.compile(r"^\s*((?:member|group|course|process)\.[A-Za-z_][A-Za-z0-9_]*(?:\[@[^\]]+\])?)"
                       r"\s*(\+=|=)(?!=)\s*(.+)$", re.S)
STRING_RE = re.compile(r'"(?:[^"\\]|\\.)*"')
CARD_RE = re.compile(r"^(\d+)(\.\.(\d+|\*))?$")


def strip_strings(expr):
    return STRING_RE.sub('""', str(expr))


def base_type(t):
    """'ToolCard | null' -> ('ToolCard', True); 'Set<X>' -> ('Set<X>', False)."""
    t = str(t).strip()
    opt = False
    if re.search(r"\|\s*null\s*$", t):
        opt, t = True, re.sub(r"\s*\|\s*null\s*$", "", t)
    return t, opt


def set_elem(t):
    m = re.match(r"^Set<\s*(.+?)\s*>$", t)
    return m.group(1) if m else None


class Checker:
    def __init__(self, path):
        self.path = path
        self.errors, self.warnings = [], []

    def err(self, where, msg):
        self.errors.append(f"{where}: {msg}")

    def warn(self, where, msg):
        self.warnings.append(f"{where}: {msg}")

    def name(self, n, where, kind):
        """Register an element name: an identifier, unique in the whole model (metamodel §12.1)."""
        if n is None:
            return
        if not isinstance(n, str) or not NAME_RE.fullmatch(n):
            self.err(where, f"{kind} name {n!r} is not an identifier ([A-Za-z_][A-Za-z0-9_]*)")
        elif n in self.names:
            self.err(where, f"{kind} name {n} is already the name of the {self.names[n]}: names are unique in the model")
        else:
            self.names[n] = f"{kind} at {where}"

    # ------------------------------------------------------------------ helpers
    def v4_keys(self, obj, where):
        """Report draft-4 keys anywhere in a mapping (not inside expressions)."""
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in V4_KEYS and not re.search(r"\.(parallel|choice)$", where):  # labels are free text
                    self.err(where, f"`{k}` is draft 4: use {V4_KEYS[k]}")
                self.v4_keys(v, f"{where}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                self.v4_keys(v, f"{where}[{i}]")

    def check_expr(self, expr, where, ctx, slot="expression"):
        """Lexical checks of one expression. ctx = set of bound roots ('people', 'groups')."""
        if expr is None:
            return
        if isinstance(expr, list):
            for e in expr:
                self.check_expr(e, where, ctx, slot)
            return
        if isinstance(expr, (bool, int, float)):
            return
        e = strip_strings(expr)
        for b in re.finditer(r"\b(all|any|count|filter|collect|avg)\s*\(", e):
            rest, depth, i = e[b.end():], 1, 0
            while i < len(rest) and depth:
                depth += {"(": 1, ")": -1}.get(rest[i], 0)
                i += 1
            body = rest[:i - 1] if depth == 0 else rest
            name = b.group(1)
            if re.match(r"\s*[a-z_]\w*\s+in\b.*?\s:\s", body, re.S):
                self.err(where, f"{slot} `{expr}` uses the draft-4 binder `:`; write `where` (all/any/count/"
                                "filter) or `e for x in S` (collect/avg)")
            elif name in ("all", "any", "count", "filter"):
                if not re.match(r"\s*[a-z_]\w*\s+in\b.+\bwhere\b", body, re.S):
                    self.err(where, f"{slot} `{expr}`: write `{name}(x in S where p)`")
            elif not re.search(r"\bfor\s+[a-z_]\w*\s+in\b", body):
                self.err(where, f"{slot} `{expr}`: write `{name}(e for x in S)`")
        if re.search(r"\bcontext\.", e):
            self.err(where, f"{slot} `{expr}`: `context` is draft 4; use `course`")
        if "$missing" in e:
            self.err(where, f"{slot} `{expr}`: `$missing` is draft 4; use `$unmet`")
        if e.count("(") != e.count(")") or e.count("[") != e.count("]"):
            self.err(where, f"{slot} `{expr}`: unbalanced brackets")
        if re.search(r"(?<![.$])\blearner\b", e):
            self.err(where, f"{slot} `{expr}`: the root `learner` is now `member`")
        if re.search(r"(?<![.$])\bmember\b", e) and "people" not in ctx:
            self.err(where, f"{slot} `{expr}` reads `member` outside a forEach over people")
        if re.search(r"\bgroup\b(?!s)", e) and "groups" not in ctx:
            self.err(where, f"{slot} `{expr}` reads `group` outside a forEach over groups")

    def element_kind(self, expr):
        """Does a forEach expression range over people or groups? Uses declared types where it can."""
        e = strip_strings(expr)
        m = re.match(r"^\s*filter\s*\(\s*\w+\s+in\s+(.+?)\s+where\b", e)
        if m:
            e = m.group(1)
        m = re.match(r"^\s*(member|group|course)\.(\w+)\s*$", e)
        if m:
            t = self.attr_types.get(m.group(1), {}).get(m.group(2))
            if t:
                el = set_elem(base_type(t)[0])
                if el == "Group":
                    return "groups"
                if el == "Human":
                    return "people"
        if "people(" in e or ".members" in e:
            return "people"
        return "groups" if re.search(r"\bgroups?\b", e) else "people"

    # ------------------------------------------------------------------ model
    def run(self):
        with open(self.path) as f:
            model = yaml.safe_load(f)
        if not isinstance(model, dict):
            self.err("file", "a model is a YAML mapping")
            return
        self.v4_keys(model, "model")
        if "process" in model:
            self.err("model", "a model lists its processes under `processes:`, even when there is one")
        for k in set(model) - MODEL_KEYS:
            if k not in V4_KEYS:
                self.err("model", f"unknown key `{k}`")
        if "model" not in model:
            self.err("model", "`model: <name>` is missing")
        self.names = {}
        self.name(model.get("model"), "model", "model")
        for r in PREDEFINED_ROLES:
            self.name(r, "roles", "predefined role")
        for k in ELEMENT_LISTS:
            for e in model.get(k) or []:
                if not isinstance(e, dict) or "name" not in e:
                    self.err(k, f"an element has a `name`: {e!r}")
                    continue
                self.name(e["name"], k, k[:-1] if k != "competences" else "competence")

        self.roles = set(PREDEFINED_ROLES)
        for r in model.get("roles") or []:
            rid = r.get("name", "")
            if not re.fullmatch(r"[A-Z][A-Z0-9_]*", str(rid)):
                self.err("roles", f"role name {rid!r} is not in capitals")
            if rid in PREDEFINED_ROLES:
                self.err("roles", f"{rid} is predefined; do not declare it")
            self.roles.add(rid)
        self.goals = {g.get("name") for g in model.get("goals") or []}
        comps = self.competences = {c.get("name") for c in model.get("competences") or []}
        for g in model.get("goals") or []:
            if g.get("competence") not in comps:
                self.err(f"goal {g.get('name')}", f"competence {g.get('competence')} is not declared")
        for c in model.get("competences") or []:
            if c.get("parent") is not None and c["parent"] not in comps:
                self.err(f"competence {c.get('name')}", f"parent {c['parent']} is not declared")
        self.strategies = {s.get("name") for s in model.get("strategies") or []}
        self.services = {s.get("name"): s for s in model.get("services") or []}
        self.agents = {a.get("name"): a for a in model.get("agents") or []}
        self.resources = {r.get("name") for r in model.get("resources") or []}
        for sid, sv in self.services.items():
            for k in ("inputs", "outputs"):
                for a in sv.get(k) or []:
                    self.check_attribute(a, f"service {sid}.{k}")

        self.artifact_types = {}
        for t in model.get("artifactTypes") or []:
            tid = t.get("name", "")
            if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", str(tid)) or tid in BUILTIN_TYPES:
                self.err("artifactTypes", f"artifact type name {tid!r} is not PascalCase or clashes with a built-in type")
            attrs = {}
            for a in t.get("attributes") or []:
                self.check_attribute(a, f"artifactType {tid}")
                if a.get("name") in ("authors", "activity", "createdAt", "previous"):
                    self.err(f"artifactType {tid}", f"attribute name {a.get('name')} is built in")
                attrs[a.get("name")] = a.get("type")
            self.artifact_types[tid] = attrs

        state = model.get("state") or {}
        for k in set(state) - {"member", "group", "course"}:
            self.err("state", f"unknown scope `{k}` (member, group, course)" + (": `learner` is now `member`" if k == "learner" else ""))
        self.attr_types, self.provided = {}, set()
        for scope in ("member", "group", "course"):
            names = {}
            for a in state.get(scope) or []:
                self.check_attribute(a, f"state.{scope}", state_attr=True)
                n = a.get("name")
                if n in names:
                    self.err(f"state.{scope}", f"duplicate attribute {n}")
                if (scope, n) in {("group", "members"), ("member", "mastery"), ("member", "groups")}:
                    self.err(f"state.{scope}", f"attribute name {n} is built in")
                names[n] = a.get("type")
                if a.get("provided"):
                    self.provided.add(f"{scope}.{n}")
            self.attr_types[scope] = names

        for r in model.get("resources") or []:
            for k in set(r) - RESOURCE_KEYS - set(V4_KEYS):
                self.err(f"resource {r.get('name')}", f"unknown key `{k}`")
        for aid, a in self.agents.items():
            for k in set(a) - AGENT_KEYS - set(V4_KEYS):
                self.err(f"agent {aid}", f"unknown key `{k}`")
            for c in a.get("capabilities") or []:
                if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(c)):
                    self.err(f"agent {aid}", f"capability {c!r} is not in kebab-case")

        procs = model.get("processes") or []
        if not procs:
            self.err("model", "no process")
        self.processes = {p.get("process"): p for p in procs if isinstance(p, dict)}
        self.calls_graph = {}
        for p in procs:
            self.check_process(p)

        def cyc(n, stack):
            if n in stack:
                return True
            return any(cyc(m, stack | {n}) for m in self.calls_graph.get(n, ()))
        for n in self.calls_graph:
            if cyc(n, frozenset()):
                self.err(f"process {n}", "cycle through `calls`")

    def check_attribute(self, a, where, state_attr=False, output=False):
        if not isinstance(a, dict) or "name" not in a or "type" not in a:
            self.err(where, f"an attribute has `name` and `type`: {a!r}")
            return
        self.name(a["name"], where, "output" if output else "attribute")
        allowed = OUTPUT_KEYS if output else ATTRIBUTE_KEYS
        for k in set(a) - allowed:
            if k not in V4_KEYS:
                self.err(where, f"attribute {a['name']}: unknown key `{k}`")
        if not re.fullmatch(r"[a-z][A-Za-z0-9]*", str(a["name"])):
            self.err(where, f"attribute name {a['name']!r} is not camelCase")
        t = str(a["type"])
        if t.endswith("?"):
            self.err(where, f"attribute {a['name']}: type `{t}` is draft 4; write `{t[:-1]} | null`")
        bt, opt = base_type(t)
        if set_elem(bt) and set_elem(set_elem(bt) or ""):
            self.err(where, f"attribute {a['name']}: sets do not nest")
        if "provided" in a and not state_attr:
            self.err(where, f"attribute {a['name']}: `provided` only on state attributes")

    # ------------------------------------------------------------------ processes
    def check_process(self, p):
        pname = p.get("process", "?")
        where = f"process {pname}"
        self.name(p.get("process"), where, "process")
        for k in set(p) - PROCESS_KEYS:
            if k not in V4_KEYS:
                self.err(where, f"unknown key `{k}`")
        for r, c in (p.get("roles") or {}).items():
            if r not in self.roles:
                self.err(where, f"role {r} is not declared")
            if not CARD_RE.match(str(c)):
                self.err(where, f"role {r}: cardinality {c!r} is n, n..m or n..*")
        for g in p.get("goals") or []:
            if g not in self.goals:
                self.err(where, f"goal {g} is not declared")
        for s in p.get("strategies") or []:
            if s not in self.strategies:
                self.err(where, f"strategy {s} is not declared")
        ins = {i.get("name") for i in p.get("inputs") or []}
        outs = {}
        for i in p.get("inputs") or []:
            self.check_attribute(i, f"{where}.inputs")
        for o in p.get("outputs") or []:
            self.check_attribute(o, f"{where}.outputs")
            if "default" not in o and not base_type(o.get("type"))[1]:
                self.err(where, f"output {o.get('name')} is optional or has a default")
            outs[o.get("name")] = o.get("type")
        seq = p.get("sequence")
        if not isinstance(seq, list) or not seq:
            self.err(where, "`sequence` is missing or empty")
            return
        self.proc = {"name": pname, "outputs": outs}
        nodes = []
        self.walk(seq, f"{where}.sequence", (), nodes, ())
        ids = {}
        for node, kind, path, fes in nodes:
            nid = node.get(kind) if kind in ("activity", "update", "wait") else node.get("name")
            if nid:
                self.name(nid, where, kind if kind in ("activity", "update", "wait") else f"{kind} block")
                ids[nid] = (node, kind, path)
        self.calls_graph[pname] = set()
        for node, kind, path, fes in nodes:
            if kind == "activity":
                self.check_activity(node, path, fes, f"{where}/{node['activity']}", ids)
            elif kind == "update":
                self.check_effects(node, fes, f"{where}/{node['update']}")

    def node_kind(self, node, w):
        kinds = [k for k in ("activity", "update", "wait", "if", "parallel", "choice", "repeat") if k in node]
        for k in ("decision", "exclusive", "timer"):
            if k in node:
                kinds.append(k)
        if "forEach" in node and not ({"activity", "update"} & set(node)):
            kinds.append("foreach")
        if len(kinds) != 1:
            self.err(w, f"a node has exactly one kind key (activity, update, wait, if, parallel, choice, "
                        f"forEach, repeat); found {kinds or 'none'}")
            return None
        if kinds[0] in ("decision", "exclusive", "timer"):
            return None  # reported by v4_keys
        return kinds[0]

    def walk(self, seq, where, path, out, fes):
        """Collect (node, kind, path, fes). path: block markers for jump checks.
        fes: tuple of (element kind, concurrency) of enclosing forEach blocks, the shorthand included."""
        if not isinstance(seq, list):
            self.err(where, "a sequence is a list of nodes")
            return
        for i, node in enumerate(seq):
            w = f"{where}[{i}]"
            if not isinstance(node, dict):
                self.err(w, "a node is a mapping")
                continue
            kind = self.node_kind(node, w)
            if kind is None:
                continue
            ctx = {k for k, _ in fes}
            if kind in BLOCK_KEYS:
                for k in set(node) - BLOCK_KEYS[kind]:
                    if k not in V4_KEYS:
                        self.err(w, f"a {kind} block has unknown key `{k}`")
            if kind in ("activity", "update"):
                allowed = ACTIVITY_KEYS if kind == "activity" else UPDATE_KEYS
                for k in set(node) - allowed:
                    if k not in V4_KEYS:
                        self.err(w, f"{kind} {node[kind]}: unknown key `{k}`")
                if not node.get(kind):
                    self.err(w, f"an {kind} has a name")
                if "forEach" in node:  # shorthand: a forEach block around this node (notation §9.1)
                    ek = self.check_foreach_keys(node, w, fes)
                    fpath = path + (("F", id(node)),)
                    out.append((node, kind, fpath, fes + ((ek, node.get("concurrency", "PARALLEL")),)))
                else:
                    for k in ("concurrency", "orderBy", "completion"):
                        if k in node:
                            self.err(w, f"`{k}` only with forEach")
                    out.append((node, kind, path, fes))
                continue
            out.append((node, kind, path, fes))
            if kind == "wait":
                if not node.get("wait"):
                    self.err(w, "a wait has a name")
                if ("after" in node) == ("at" in node):
                    self.err(w, "a wait has exactly one of `after` and `at`")
                if "at" in node:
                    self.check_expr(node["at"], w, ctx, "at")
            elif kind == "if":
                self.check_expr(node["if"], w, ctx, "if")
                if "then" not in node:
                    self.err(w, "an if block has `then`")
                for j, part in enumerate(("then", "else")):
                    body = node.get(part) or []
                    self.walk(body, f"{w}.{part}", path + (("I", id(node), j),), out, fes)
            elif kind == "parallel":
                br = node["parallel"]
                if not isinstance(br, dict) or len(br) < 2:
                    self.err(w, "parallel is a map of at least two labelled branches")
                    continue
                for label, body in br.items():
                    if not isinstance(body, list) or not body:
                        self.err(f"{w}.parallel[{label}]", "every parallel branch is a non-empty list")
                        continue
                    self.walk(body, f"{w}.parallel[{label}]", path + (("P", id(node), label),), out, fes)
            elif kind == "choice":
                br = node["choice"]
                if ("timeout" in node) != ("default" in node):
                    self.err(w, "a choice block has `timeout` if and only if it has `default`")
                if not node.get("by"):
                    self.err(w, "a choice block has `by`: who chooses")
                else:
                    self.check_expr(node["by"], w, ctx, "by")
                if not isinstance(br, dict) or len(br) < 2:
                    self.err(w, "choice is a map of at least two labelled options")
                    continue
                if "default" in node and node["default"] not in br:
                    self.err(w, f"`default` {node['default']!r} is not one of the options")
                for label, body in br.items():
                    self.walk(body or [], f"{w}.choice[{label}]", path + (("X", id(node), label),), out, fes)
            elif kind == "foreach":
                ek = self.check_foreach_keys(node, w, fes)
                body = node.get("sequence")
                if not isinstance(body, list) or not body:
                    self.err(w, "a forEach block has a non-empty sequence")
                    continue
                self.walk(body, f"{w}.sequence", path + (("F", id(node)),), out,
                          fes + ((ek, node.get("concurrency", "PARALLEL")),))
            elif kind == "repeat":
                body = node["repeat"]
                if isinstance(body, dict):
                    self.err(w, "`repeat:` holds the sequence; `until` and `maxIterations` are sibling keys "
                                "(draft 4 nested them)")
                    continue
                if "until" not in node:
                    self.err(w, "a repeat block has `until`")
                else:
                    self.check_expr(node["until"], w, ctx, "until")
                mi = node.get("maxIterations")
                if not isinstance(mi, int) or mi < 1:
                    self.err(w, "a repeat block has `maxIterations`, an integer of at least 1")
                if not isinstance(body, list) or not body:
                    self.err(w, "a repeat block has a non-empty sequence")
                    continue
                self.walk(body, f"{w}.repeat", path + (("R", id(node)),), out, fes)

    def check_foreach_keys(self, node, w, fes):
        ctx = {k for k, _ in fes}
        self.check_expr(node["forEach"], w, ctx, "forEach")
        ek = self.element_kind(node["forEach"])
        if ek in ctx:
            self.err(w, f"forEach over {ek} inside a forEach over {ek}")
        conc = node.get("concurrency", "PARALLEL")
        if conc not in ("PARALLEL", "SEQUENTIAL"):
            self.err(w, "concurrency is PARALLEL or SEQUENTIAL")
        if "orderBy" in node:
            if conc != "SEQUENTIAL":
                self.err(w, "`orderBy` only with concurrency: SEQUENTIAL")
            self.check_expr(node["orderBy"], w, ctx | {ek}, "orderBy")
        comp = node.get("completion")
        if comp is not None:
            if not isinstance(comp, dict) or len(comp) != 1 or set(comp) - {"atLeast", "fraction", "timeout"}:
                self.err(w, "completion has exactly one of atLeast, fraction, timeout")
        return ek

    # ------------------------------------------------------------------ activities
    def check_activity(self, a, path, fes, where, ids, top=True):
        ctx = {k for k, _ in fes}
        content = [k for k in ("calls", "adaptive", "invokes") if k in a]
        if len(content) > 1:
            self.err(where, f"at most one of calls/adaptive/invokes, found {content}")
        perf = a.get("performers")
        if isinstance(perf, list):
            for r in perf:
                if not isinstance(r, str) or r not in self.roles:
                    self.err(where, f"performer role {r!r} is not declared (a list holds role ids)")
        elif isinstance(perf, dict):
            for r, b in perf.items():
                if r not in self.roles:
                    self.err(where, f"performer role {r} is not declared")
                self.check_expr(b, where, ctx, f"performers.{r}")
            if perf and all(str(v).strip() == f"people({k})" for k, v in perf.items()):
                self.warn(where, f"every performer is people(R): write `performers: [{', '.join(perf)}]`")
        elif perf is not None:
            self.err(where, "performers is a list of roles or a map from role to people")
        agents = a.get("agents") or []
        for ag in agents:
            if ag not in self.agents:
                self.err(where, f"agent {ag} is not declared")
        if not content:
            if "type" not in a:
                self.err(where, "an activity has a `type` (unless it calls a process or is adaptive)")
            if not perf and not agents:
                self.err(where, "an activity has performers or agents; an engine step is `update: <id>`")
            if agents and not perf and "onError" not in a:
                self.warn(where, "agents do this activity and it has no `onError`: if they fail, the process fails")
        if "type" in a and a["type"] not in ACTIVITY_TYPES:
            self.err(where, f"unknown activity type {a['type']}")
        if "modality" in a and a["modality"] not in MODALITIES:
            self.err(where, f"unknown modality {a['modality']}")
        if "invokes" in a:
            if a["invokes"] not in self.services:
                self.err(where, f"invokes unknown service {a['invokes']}")
            if perf:
                self.err(where, "an invokes activity has no performers")
            if a.get("outputs"):
                self.err(where, "an invokes activity has no outputs: they are the service's")
        if "calls" in a:
            self.calls_graph[self.proc["name"]].add(a["calls"])
            if a["calls"] not in self.processes:
                self.err(where, f"calls unknown process {a['calls']}")
            if a.get("outputs"):
                self.err(where, "a calls activity has no outputs: they are the called process's")
        if "adaptive" in a:
            ad = a["adaptive"] or {}
            for k in set(ad) - ADAPTIVE_KEYS:
                self.err(where, f"adaptive: unknown key `{k}`" + (" (goals go on the activity)" if k == "goals" else ""))
            for k in set(ad.get("constraints") or {}) - CONSTRAINT_KEYS:
                if k not in V4_KEYS:
                    self.err(where, f"adaptive.constraints: unknown key `{k}`")
            if "goals" not in a:
                self.err(where, "an adaptive activity has `goals`")
            if ad.get("fallback") and a.get("outputs"):
                self.err(where, "an adaptive activity with a fallback has no outputs: they are the fallback's")
            if ad.get("fallback") and ad["fallback"] not in self.processes:
                self.warn(where, f"fallback process {ad['fallback']} is not in this file")
            if ad.get("generator") and ad["generator"] not in self.agents:
                self.err(where, f"generator {ad['generator']} is not a declared agent profile")
            if "reads" in ad:
                self.check_reads(ad["reads"], where, ctx)
            if "until" in ad:
                self.check_expr(ad["until"], where, ctx, "until")
            elif "people" not in ctx:
                self.warn(where, "adaptive outside a forEach over people: the default `until` reads `member`")
        if "with" in a:
            if not ({"calls", "invokes"} & set(a)):
                self.err(where, "`with` only with calls or invokes")
            target = self.processes.get(a.get("calls")) or self.services.get(a.get("invokes")) or {}
            params = {i.get("name"): i for i in target.get("inputs") or []}
            for k, v in (a["with"] or {}).items():
                if target and k not in params:
                    self.err(where, f"with.{k} is not an input of {a.get('calls') or a.get('invokes')}")
                self.check_expr(v, where, ctx, f"with.{k}")
        if "calls" in a and a["calls"] in self.processes:
            for i in self.processes[a["calls"]].get("inputs") or []:
                if "default" not in i and not base_type(i.get("type"))[1] and i.get("name") not in (a.get("with") or {}):
                    self.err(where, f"required input {i.get('name')} of {a['calls']} is not given in `with`")
        for k in ("goals",):
            g = a.get(k)
            if isinstance(g, list):
                for x in g:
                    if x not in self.goals:
                        self.err(where, f"goal {x} is not declared")
            elif g is not None:
                self.check_expr(g, where, ctx, "goals")
        for r in a.get("resources") or []:
            if r not in self.resources:
                self.err(where, f"resource {r} is not declared")
        if "uses" in a:
            self.check_expr(a["uses"], where, ctx, "uses")
        if "duration" in a and isinstance(a["duration"], dict):
            self.err(where, "duration is one value; draft 4's `max` is now `timeout`")
        # requires
        req = a.get("requires") or []
        for r in req:
            if isinstance(r, dict):
                for k in set(r) - {"if", "goal"}:
                    if k not in V4_KEYS:
                        self.err(where, f"requires: unknown key `{k}`")
                self.check_expr(r.get("if"), where, ctx, "requires")
                if "goal" in r and r["goal"] not in self.goals:
                    self.err(where, f"requires: goal {r['goal']} is not declared")
            else:
                self.check_expr(r, where, ctx, "requires")
        if bool(req) != ("onUnmet" in a) and top:
            self.err(where, "`requires` if and only if `onUnmet`")
        if "onTimeout" in a and "timeout" not in a:
            self.err(where, "onTimeout needs `timeout`")
        # outputs
        for o in a.get("outputs") or []:
            self.check_attribute(o, f"{where}.outputs", output=True)
            bt, _ = base_type(o.get("type"))
            at = bt if bt in self.artifact_types else set_elem(bt)
            is_artifact = at in self.artifact_types
            if ("authors" in o or "given" in o or "previous" in o) and not is_artifact:
                self.err(where, f"output {o.get('name')}: authors, given and previous only on artifact outputs")
            if "previous" in o:
                self.check_expr(o["previous"], where, ctx, "previous")
            if "authors" in o:
                self.check_expr(o["authors"], where, ctx, "authors")
            for k, v in (o.get("given") or {}).items():
                if k == "previous":
                    self.err(where, f"output {o.get('name')}: `previous` is a key of the output, not of `given`")
                elif is_artifact and k not in self.artifact_types[at]:
                    self.err(where, f"output {o.get('name')}: given.{k} is not an attribute of {at}")
                self.check_expr(v, where, ctx, f"given.{k}")
            if "ensure" in o:
                self.check_expr(o["ensure"], where, ctx, "ensure")
        self.check_effects(a, fes, where)
        # handlers
        if not top:
            return
        own_foreach = "forEach" in a
        for h in HANDLERS:
            if h not in a:
                continue
            hd = a[h]
            if hd in (None, {}):
                self.err(where, f"`{h}: {{}}` is empty" + (": a timeout already stops the instance and goes on; "
                                                             "remove it" if h == "onTimeout" else ""))
                continue
            for k in set(hd) - HANDLER_KEYS:
                self.err(where, f"{h}: unknown key `{k}`" + (" (use jumpTo)" if k == "then" else ""))
            if hd.get("exhausted", "FAIL") not in EXHAUSTED:
                self.err(where, f"{h}.exhausted is FAIL, SKIP or PROCEED")
            if hd.get("exhausted") == "PROCEED" and h != "onUnmet":
                self.err(where, f"{h}.exhausted: PROCEED only on onUnmet")
            if "maxAttempts" in hd and (not isinstance(hd["maxAttempts"], int) or hd["maxAttempts"] < 1):
                self.err(where, f"{h}.maxAttempts is an integer of at least 1")
            if "do" in hd:
                d = hd["do"]
                if not isinstance(d, dict) or "activity" not in d:
                    self.err(where, f"{h}.do is an activity")
                else:
                    if "forEach" in d:
                        self.err(where, f"{h}.do is written without forEach: it runs for the same member or group")
                    hctx = fes
                    if h == "onUnmet" and "goals" in d and "$unmet" in str(d.get("goals")):
                        for r in req:
                            if not (isinstance(r, dict) and r.get("goal")):
                                self.err(where, "goals($unmet) in onUnmet.do: every prerequisite needs a goal")
                                break
                    self.name(d.get("activity"), f"{where}.{h}.do", "activity")
                    self.check_activity(d, path, hctx, f"{where}.{h}.do", ids, top=False)
            t = hd.get("jumpTo")
            if t is None:
                continue
            if t not in ids:
                self.err(where, f"{h}.jumpTo {t} is not a node of this process")
                continue
            if own_foreach and t != a["activity"]:
                self.err(where, f"{h}.jumpTo in an activity with forEach is the activity itself or left out")
                continue
            tpath = ids[t][2]
            if ids[t][0] is a:
                continue
            for step in tpath:
                if step[0] == "P" and step not in path:
                    self.err(where, f"{h}.jumpTo {t} enters a parallel branch")
                    break
            for step in tpath:
                if step[0] == "R" and step not in path:
                    self.err(where, f"{h}.jumpTo {t} enters a repeat block from outside")
                    break
            for step in tpath:
                if step[0] == "F" and step not in path:
                    self.err(where, f"{h}.jumpTo {t} enters a forEach block")
                    break
            inner = [st for st in path if st[0] == "F"]
            if inner and inner[-1] not in tpath:
                self.err(where, f"{h}.jumpTo {t} leaves the forEach block of its run")

    def check_reads(self, paths, where, ctx):
        """The state passed to a fragment generator (metamodel §12.7)."""
        if not isinstance(paths, list) or not paths:
            self.err(where, "adaptive.reads is a list of at least one state path; leave it out to pass everything")
            return
        process = self.processes[self.proc["name"]]
        known = {**{scope: set(attrs) for scope, attrs in self.attr_types.items()},
                 "process": {f.get("name") for k in ("inputs", "outputs") for f in process.get(k) or []}}
        for path in paths:
            m = re.fullmatch(r"(member|group|course|process)\.(\w+)(?:\[@(\w+)\])?", str(path))
            if not m:
                self.err(where, f"adaptive.reads: `{path}` is not a state path")
                continue
            root, attr, competence = m.groups()
            if (root == "member" and "people" not in ctx) or (root == "group" and "groups" not in ctx):
                self.err(where, f"adaptive.reads: `{path}` is not available here")
            elif root == "member" and attr == "mastery":
                if competence and competence not in self.competences:
                    self.err(where, f"adaptive.reads: competence {competence} is not declared")
            elif competence or attr not in known[root]:
                self.err(where, f"adaptive.reads: `{path}` does not exist")

    def check_effects(self, a, fes, where):
        ctx = {k for k, _ in fes}
        par = bool(fes) and fes[-1][1] == "PARALLEL"
        effects = a.get("effects") or []
        if "update" in a and not effects:
            self.err(where, "an update step has at least one effect")
        for e in effects:
            if isinstance(e, dict):
                self.err(where, f"effect {e!r} is draft 4: write `path = value` or `path += value`")
                continue
            m = EFFECT_RE.match(str(e))
            if not m:
                self.err(where, f"effect `{e}` is not `<path> = <expression>` or `<path> += <expression>`")
                continue
            target, op, value = m.groups()
            self.check_expr(value, where, ctx, "effect")
            root, rest = target.split(".", 1)
            attr = rest.split("[")[0]
            if root == "member" and "people" not in ctx:
                self.err(where, f"effect on {target} outside a forEach over people")
            if root == "group" and "groups" not in ctx:
                self.err(where, f"effect on {target} outside a forEach over groups")
            if root in ("member", "group", "course"):
                if attr != "mastery" and attr not in self.attr_types.get(root, {}):
                    self.err(where, f"effect on {target}: {root}.{attr} is not declared in state.{root}")
                if f"{root}.{attr}" in self.provided:
                    self.err(where, f"effect on {target}: provided attributes are read-only")
                t = self.attr_types.get(root, {}).get(attr)
                if op == "+=" and t and not set_elem(base_type(t)[0]):
                    self.err(where, f"effect `{e}`: += needs a set target, {target} is {t}")
            if root == "process":
                if attr not in self.proc["outputs"]:
                    self.err(where, f"effect on {target}: not an output of the enclosing process")
                if par and op == "=":
                    self.err(where, f"concurrent runs set {target}: use +=")
            if root == "course" and par and op == "=":
                self.warn(where, f"concurrent runs set {target}: they overwrite each other")


def main(paths):
    bad = False
    for p in paths:
        c = Checker(p)
        try:
            c.run()
        except Exception as ex:  # parse errors and the like
            c.err("file", repr(ex))
        status = "OK" if not c.errors else "FAIL"
        print(f"{status}  {p}  ({len(c.errors)} errors, {len(c.warnings)} warnings)")
        for e in c.errors:
            print("   error:", e)
        for w in c.warnings:
            print("   warn: ", w)
        bad |= bool(c.errors)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) if len(sys.argv) > 1 else (print(__doc__) or 2))
