#!/usr/bin/env python3
"""Structural check of LPMN draft-4.5 models (spec §5, the rules that need no type checker).

Usage: python3 check_v4.py FILE.yaml [FILE.yaml ...]
Exit status 1 if any file has an error. Warnings do not fail.
"""
import sys
import yaml

NODE_KINDS = ("activity", "timer", "parallel", "decision", "exclusive", "repeat")


def node_kind(node):
    """The kind of a node; a forEach block is a node with forEach + sequence and no activity."""
    kinds = [k for k in NODE_KINDS if k in node]
    if not kinds and "forEach" in node and "sequence" in node:
        return ["foreach"]
    return kinds


def element_kind(expr):
    """Heuristic: does a forEach expression range over groups or people?"""
    e = str(expr)
    if "people(" in e:
        return "people"
    return "groups" if "group" in e and "members" not in e else "people"
PREDEFINED_ROLES = {"TRAINER", "LEARNER"}
HANDLERS = ("onPrerequisiteFailed", "onTimeout", "onError")


class Checker:
    def __init__(self, path):
        self.path = path
        self.errors, self.warnings = [], []

    def err(self, where, msg):
        self.errors.append(f"{where}: {msg}")

    def warn(self, where, msg):
        self.warnings.append(f"{where}: {msg}")

    # ---------------------------------------------------------------- traversal
    def walk(self, seq, where, path, out, fes=()):
        """Collect (node, path) for every node; path = tuple of (parallelBlockIdx, branchIdx)
        or ('D', ...) markers, used to check jumps into parallel branches."""
        if not isinstance(seq, list):
            self.err(where, "a sequence must be a list of nodes")
            return
        for i, node in enumerate(seq):
            w = f"{where}[{i}]"
            if not isinstance(node, dict):
                self.err(w, "a node must be a mapping")
                continue
            kinds = node_kind(node)
            if len(kinds) != 1:
                self.err(w, f"a node has exactly one of {NODE_KINDS} or is a forEach block, found {kinds}")
                continue
            kind = kinds[0]
            out.append((node, kind, path, fes))
            if kind == "repeat":
                rp = node["repeat"]
                if not isinstance(rp, dict) or set(rp) != {"until", "maxIterations"}:
                    self.err(w, "`repeat` has exactly `until` and `maxIterations`")
                elif not isinstance(rp["maxIterations"], int) or rp["maxIterations"] < 1:
                    self.err(w, "`maxIterations` is an integer of at least 1")
                if set(node) - {"repeat", "sequence", "id"}:
                    self.err(w, f"a repeat block has unknown keys {sorted(set(node) - {'repeat', 'sequence', 'id'})}")
                body = node.get("sequence")
                if not isinstance(body, list) or not body:
                    self.err(w, "a repeat block has a non-empty sequence")
                    continue
                self.walk(body, f"{w}.sequence", path + (("R", id(node)),), out, fes)
                continue
            if kind == "foreach":
                ek = element_kind(node["forEach"])
                self.check_order(node, w, True)
                if any(k == ek for k, _ in fes):
                    self.err(w, f"nested forEach over {ek} inside a forEach block over {ek}")
                body = node.get("sequence")
                if not isinstance(body, list) or not body:
                    self.err(w, "a forEach block has a non-empty sequence")
                    continue
                if len(body) == 1 and "activity" in body[0]:
                    self.warn(w, "a forEach block with a single activity: write forEach on the activity")
                self.walk(body, f"{w}.sequence", path + (("F", id(node)),), out,
                          fes + ((ek, node.get("concurrency", "PARALLEL")),))
                continue
            if kind == "parallel":
                br = node["parallel"]
                if not isinstance(br, list) or len(br) < 2:
                    self.err(w, "parallel needs at least two branches")
                    continue
                for j, b in enumerate(br):
                    if not isinstance(b, list) or not b:
                        self.err(f"{w}.parallel[{j}]", "every parallel branch is a non-empty list")
                        continue
                    self.walk(b, f"{w}.parallel[{j}]", path + (("P", id(node), j),), out, fes)
            elif kind == "decision":
                br = node["decision"]
                if not isinstance(br, list) or not br:
                    self.err(w, "decision needs a list of branches")
                    continue
                ifs = [b for b in br if isinstance(b, dict) and "if" in b]
                elses = [k for k, b in enumerate(br) if isinstance(b, dict) and "else" in b]
                if not ifs:
                    self.err(w, "decision needs at least one branch with `if`")
                if len(elses) > 1 or (elses and elses[0] != len(br) - 1):
                    self.err(w, "at most one `else`, and it is the last branch")
                for j, b in enumerate(br):
                    if not isinstance(b, dict):
                        self.err(f"{w}.decision[{j}]", "a branch is a mapping")
                        continue
                    if "if" in b:
                        if set(b) - {"if", "then"} or "then" not in b:
                            self.err(f"{w}.decision[{j}]", "an `if` branch has exactly `if` and `then`")
                        body = b.get("then", [])
                    elif "else" in b:
                        if set(b) != {"else"}:
                            self.err(f"{w}.decision[{j}]", "an `else` branch has only `else`")
                        body = b["else"]
                    else:
                        self.err(f"{w}.decision[{j}]", "a branch has `if` + `then`, or `else`")
                        continue
                    if body is None:
                        body = []
                    self.walk(body, f"{w}.decision[{j}]", path + (("D", id(node), j),), out, fes)
            elif kind == "exclusive":
                br = node["exclusive"]
                keys = {"exclusive", "by", "id", "after", "default"}
                if set(node) - keys:
                    self.err(w, f"an exclusive block has unknown keys {sorted(set(node) - keys)}")
                if ("after" in node) != ("default" in node):
                    self.err(w, "an exclusive block has `after` if and only if it has `default`")
                by = node.get("by")
                if not by:
                    self.err(w, "an exclusive block needs `by`: who chooses")
                elif any(r in str(by) for r in ("learner", "group")) and not fes:
                    self.err(w, f"`by: {by}` reads learner or group outside a forEach block")
                if not isinstance(br, list) or len(br) < 2:
                    self.err(w, "exclusive needs at least two options")
                    continue
                labels = []
                for j, b in enumerate(br):
                    bw = f"{w}.exclusive[{j}]"
                    if not isinstance(b, dict) or set(b) != {"option", "then"}:
                        self.err(bw, "an option has exactly `option` and `then`")
                        continue
                    if not isinstance(b["option"], str) or not b["option"].strip():
                        self.err(bw, "`option` is a non-empty label")
                    labels.append(b["option"])
                    self.walk(b["then"] or [], bw, path + (("X", id(node), j),), out, fes)
                if len(set(map(str, labels))) != len(labels):
                    self.err(w, "the options of an exclusive block are distinct")
                if "default" in node and node["default"] not in labels:
                    self.err(w, f"`default` {node['default']!r} is not one of the options")
            elif kind == "activity":
                self.check_order(node, w, bool(node.get("forEach")))
            elif kind == "timer":
                if ("after" in node) == ("at" in node):
                    self.err(w, "a timer has exactly one of `after` and `at`")

    def check_order(self, node, w, has_foreach):
        if "orderBy" in node and (not has_foreach or node.get("concurrency") != "SEQUENTIAL"):
            self.err(w, "`orderBy` only with forEach and concurrency: SEQUENTIAL")

    # ---------------------------------------------------------------- model
    def run(self):
        with open(self.path) as f:
            model = yaml.safe_load(f)
        roles = PREDEFINED_ROLES | {r["id"] for r in model.get("roles", []) or []}
        procs = model.get("processes") or ([model] if "process" in model else [])
        if not procs:
            self.err("model", "no process")
        names = {p.get("process") for p in procs}
        calls_graph = {}
        for p in procs:
            self.check_process(p, roles, names, calls_graph)
        # no recursion through calls
        def cyc(n, stack):
            if n in stack:
                return True
            return any(cyc(m, stack | {n}) for m in calls_graph.get(n, ()))
        for n in calls_graph:
            if cyc(n, frozenset()):
                self.err(f"process {n}", "cycle through `calls`")
        return model

    def check_process(self, p, roles, names, calls_graph):
        pname = p.get("process", "?")
        where = f"process {pname}"
        for k in ("nodes", "flows"):
            if k in p:
                self.err(where, f"`{k}` is not draft 4: use `sequence`")
        seq = p.get("sequence")
        if not seq:
            self.err(where, "`sequence` is missing or empty")
            return
        nodes = []
        self.walk(seq, f"{where}.sequence", (), nodes)
        ids = {}
        for node, kind, path, fes in nodes:
            nid = node.get("id") if kind in ("parallel", "decision", "exclusive", "foreach", "repeat") else node.get(kind)
            if kind in ("activity", "timer") and not nid:
                self.err(where, f"a {kind} has no id")
            if nid:
                if nid in ids:
                    self.err(where, f"duplicate node id {nid}")
                ids[nid] = (node, path)
        iface = p.get("interface", {}) or {}
        outputs = {o["name"] for o in iface.get("outputs", []) or []}
        for r in (iface.get("people") or {}):
            if r not in roles:
                self.err(where, f"interface role {r} is not declared")
        calls_graph[pname] = set()
        for node, kind, path, fes in nodes:
            if kind == "activity":
                self.check_activity(node, path, f"{where}/{node['activity']}", roles, names,
                                    outputs, ids, calls_graph[pname], top=True, fes=fes)

    def check_activity(self, a, path, where, roles, names, outputs, ids, calls, top, for_each_ctx=None, fes=()):
        content = [k for k in ("calls", "adaptive", "invokes") if k in a]
        if len(content) > 1:
            self.err(where, f"at most one of calls/adaptive/invokes, found {content}")
        if "calls" in a:
            calls.add(a["calls"])
            if a["calls"] not in names:
                self.err(where, f"calls unknown process {a['calls']}")
        if "input" in a and not ({"calls", "invokes"} & set(a)):
            self.err(where, "`input` only with calls or invokes")
        perf = a.get("performers") or {}
        for r in perf:
            if r not in roles:
                self.err(where, f"performer role {r} is not declared")
        fe = a.get("forEach")
        if not top and fe:
            self.err(where, "a handler's `do` has no forEach")
        if fe and any(k == element_kind(fe) for k, _ in fes):
            self.err(where, "forEach over the same kind as an enclosing forEach block")
        bound = {k for k, _ in fes}
        if fe:
            bound.add(element_kind(fe))
        ctx = (fe or fes) if top else (for_each_ctx or fes)
        # concurrency that makes this activity's effects concurrent with others
        par = (fe and a.get("concurrency", "PARALLEL") == "PARALLEL") or \
              (bool(fes) and fes[-1][1] == "PARALLEL")
        if not fe and top:
            for k in ("concurrency", "completion"):
                if k in a:
                    self.err(where, f"`{k}` only with forEach")
        if not content and "type" not in a and (perf or a.get("agents")):
            self.err(where, "a plain activity with performers or agents has a `type`")
        if not content and "type" not in a and not perf and not a.get("agents") and a.get("outputs"):
            self.err(where, "an update step has no outputs")
        if not content and "type" in a and not perf and not a.get("agents"):
            self.err(where, "a plain activity with a type needs performers or agents")
        # effects
        for e in a.get("effects", []) or []:
            if ("value" in e) == ("append" in e):
                self.err(where, f"effect on {e.get('target')} needs exactly one of value/append")
            t = str(e.get("target", ""))
            if t.startswith("learner.") or t.startswith("group."):
                if not ctx:
                    self.err(where, f"effect on {t} outside a forEach activity or block")
                elif top and ("people" if t.startswith("learner.") else "groups") not in bound:
                    self.warn(where, f"effect on {t}: no enclosing forEach over {'people' if t.startswith('learner.') else 'groups'} (heuristic)")
            if t.startswith("process."):
                name = t.split(".", 1)[1]
                if name not in outputs:
                    self.err(where, f"effect on {t}: not an output of the enclosing process")
                if top and par and "value" in e:
                    self.err(where, f"parallel forEach sets {t}: use append")
            if t.startswith("context.") and top and par and "value" in e:
                self.warn(where, f"parallel forEach sets {t}: concurrent instances overwrite each other")
        if top:
            if bool(a.get("prerequisites")) != ("onPrerequisiteFailed" in a):
                self.err(where, "prerequisites if and only if onPrerequisiteFailed")
            if "onTimeout" in a and not (a.get("duration") or {}).get("max"):
                self.err(where, "onTimeout needs duration.max")
            for h in HANDLERS:
                if h not in a:
                    continue
                hd = a[h] or {}
                if hd.get("exhausted", "FAIL") not in ("FAIL", "SKIP", "PROCEED"):
                    self.err(where, f"{h}.exhausted is FAIL, SKIP or PROCEED")
                if hd.get("exhausted") == "PROCEED" and h != "onPrerequisiteFailed":
                    self.err(where, f"{h}.exhausted: PROCEED only on onPrerequisiteFailed")
                if set(hd) - {"do", "then", "maxAttempts", "exhausted"}:
                    self.err(where, f"{h} has unknown keys {sorted(set(hd) - {'do', 'then', 'maxAttempts', 'exhausted'})}")
                if "do" in hd:
                    self.check_activity(hd["do"], path, f"{where}.{h}.do", roles, names, outputs,
                                        ids, calls, top=False, for_each_ctx=fe, fes=fes)
                t = hd.get("then")
                if t is None:
                    continue
                if t not in ids:
                    self.err(where, f"{h}.then {t} is not a node of this process")
                    continue
                if fe and t != a["activity"]:
                    self.err(where, f"{h}.then in a forEach activity is the activity itself or left out")
                tpath = ids[t][1]
                for step in tpath:
                    if step[0] == "P" and step not in path:
                        self.err(where, f"{h}.then {t} enters a parallel branch")
                        break
                for step in tpath:
                    if step[0] == "R" and step not in path:
                        self.err(where, f"{h}.then {t} enters a repeat block from outside")
                        break
                for step in tpath:
                    if step[0] == "F" and step not in path:
                        self.err(where, f"{h}.then {t} enters a forEach block")
                        break
                inner = [st for st in path if st[0] == "F"]
                if inner and inner[-1] not in tpath:
                    self.err(where, f"{h}.then {t} leaves the forEach block of its run")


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
    sys.exit(main(sys.argv[1:]))
