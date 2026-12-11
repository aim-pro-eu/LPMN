#!/usr/bin/env python3
"""Structural check of LPMN draft-5 models (spec §5, the rules that need no type checker).

Usage: python3 check_v5.py FILE.yaml [FILE.yaml ...]
Exit status 1 if any file has an error. Warnings do not fail.
"""
import sys
import yaml

NODE_KINDS = ("activity", "update", "timer", "parallel", "decision", "choice", "repeat")
V4_KEYS = {"stateSchema": "state", "exclusive": "choice", "prerequisites": "requires",
           "onPrerequisiteFailed": "onUnmet", "exhausted": "whenExhausted", "provided": "external",
           "concurrency": "inTurn", "documentation": "description", "completion": "doneWhen",
           "contributes": "goals", "covers": "goals", "calls": "detailedIn", "input": "with",
           "set": "fill", "exitCondition": "until", "tools": "services", "then (in a handler)": "resumeAt"}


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
PREDEFINED_TYPES = {"LECTURE", "STUDY", "EXERCISE", "ASSESSMENT", "DISCUSSION", "FEEDBACK", "APPROVAL",
                    "GROUP_FORMATION"}
HANDLERS = ("onUnmet", "onTimeout", "onError")
HANDLER_WORDS = {"continue": {}, "retry": {"retry": True}}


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
                          fes + ((ek, bool(node.get("inTurn"))),))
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
            elif kind == "choice":
                br = node["choice"]
                keys = {"choice", "by", "id", "after", "default"}
                if set(node) - keys:
                    self.err(w, f"a choice block has unknown keys {sorted(set(node) - keys)}")
                if ("after" in node) != ("default" in node):
                    self.err(w, "a choice block has `after` if and only if it has `default`")
                by = node.get("by")
                if not by:
                    self.err(w, "a choice block needs `by`: who chooses")
                elif any(r in str(by) for r in ("learner", "group")) and not fes:
                    self.err(w, f"`by: {by}` reads learner or group outside a forEach block")
                if not isinstance(br, list) or len(br) < 2:
                    self.err(w, "choice needs at least two options")
                    continue
                labels = []
                for j, b in enumerate(br):
                    bw = f"{w}.choice[{j}]"
                    if not isinstance(b, dict) or set(b) != {"option", "then"}:
                        self.err(bw, "an option has exactly `option` and `then`")
                        continue
                    if not isinstance(b["option"], str) or not b["option"].strip():
                        self.err(bw, "`option` is a non-empty label")
                    labels.append(b["option"])
                    self.walk(b["then"] or [], bw, path + (("X", id(node), j),), out, fes)
                if len(set(map(str, labels))) != len(labels):
                    self.err(w, "the options of a choice block are distinct")
                if "default" in node and node["default"] not in labels:
                    self.err(w, f"`default` {node['default']!r} is not one of the options")
            elif kind in ("activity", "update"):
                self.check_order(node, w, bool(node.get("forEach")))
            elif kind == "timer":
                if ("after" in node) == ("at" in node):
                    self.err(w, "a timer has exactly one of `after` and `at`")

    def check_order(self, node, w, has_foreach):
        if "orderBy" in node and (not has_foreach or node.get("inTurn") is not True):
            self.err(w, "`orderBy` only with forEach and inTurn: true")
        if "as" in node and not has_foreach:
            self.err(w, "`as` only with forEach")
        if "inTurn" in node and not isinstance(node["inTurn"], bool):
            self.err(w, "`inTurn` is true or false")

    def performer_roles(self, perf, where):
        """performers: a map role -> binding, or a list of roles and maps (draft 5 shorthand)."""
        if perf is None:
            return {}
        if isinstance(perf, dict):
            return perf
        if isinstance(perf, list):
            out = {}
            for p in perf:
                items = p.items() if isinstance(p, dict) else [(p, f"people({p})")]
                for r, b in items:
                    if r in out:
                        self.err(where, f"performer role {r} given twice")
                    out[r] = b
            return out
        self.err(where, "performers is a map or a list")
        return {}

    def check_old_keys(self, x, where):
        """Report draft-4 keys anywhere in the model."""
        if isinstance(x, dict):
            for k, v in x.items():
                if k in V4_KEYS and not (k == "set" and not isinstance(v, dict)):
                    self.err(where, f"`{k}` is draft 4: use `{V4_KEYS[k]}`")
                self.check_old_keys(v, f"{where}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                self.check_old_keys(v, f"{where}[{i}]")

    # ---------------------------------------------------------------- model
    def run(self):
        with open(self.path) as f:
            model = yaml.safe_load(f)
        self.check_old_keys(model, "model")
        roles = PREDEFINED_ROLES | {r["id"] for r in model.get("roles", []) or []}
        declared = [t.get("id") for t in model.get("activityTypes", []) or []]
        for t in declared:
            if t in PREDEFINED_TYPES or declared.count(t) > 1 or not str(t).isupper():
                self.err("model", f"activity type {t}: unique, in capitals, not a predefined type")
        self.types = PREDEFINED_TYPES | set(declared)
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
            nid = node.get("id") if kind in ("parallel", "decision", "choice", "foreach", "repeat") else node.get(kind)
            if kind in ("activity", "update", "timer") and not nid:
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
            if kind in ("activity", "update"):
                self.check_activity(node, path, f"{where}/{node[kind]}", roles, names,
                                    outputs, ids, calls_graph[pname], top=True, fes=fes)

    def check_activity(self, a, path, where, roles, names, outputs, ids, calls, top, for_each_ctx=None, fes=()):
        content = [k for k in ("detailedIn", "adaptive", "invokes") if k in a]
        if len(content) > 1:
            self.err(where, f"at most one of detailedIn/adaptive/invokes, found {content}")
        if "detailedIn" in a:
            calls.add(a["detailedIn"])
            if a["detailedIn"] not in names:
                self.err(where, f"detailedIn names unknown process {a['detailedIn']}")
        if "with" in a and not ({"detailedIn", "invokes"} & set(a)):
            self.err(where, "`with` only with detailedIn or invokes")
        perf = self.performer_roles(a.get("performers"), where)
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
        par = (fe and not a.get("inTurn")) or (bool(fes) and not fes[-1][1])
        if not fe and top:
            for k in ("inTurn", "doneWhen"):
                if k in a:
                    self.err(where, f"`{k}` only with forEach")
        if "update" in a:
            extra = set(a) & {"type", "performers", "agents", "outputs", "detailedIn", "adaptive", "invokes",
                              "with", "uses", "resources", "modality", "duration", "requires", "onUnmet",
                              "onTimeout"}
            if extra:
                self.err(where, f"an update step has only forEach, effects and onError, found {sorted(extra)}")
        if "type" in a and a["type"] not in self.types:
            self.err(where, f"type {a['type']} is neither predefined nor declared in activityTypes")
        if "as" in a and top:
            root = "people" if element_kind(fe) == "people" else "groups"
            old = "learner." if root == "people" else "group."
            if old in yaml.safe_dump({k: v for k, v in a.items() if k not in ("description",)}):
                self.err(where, f"`as: {a['as']}` renames {old[:-1]}: write {a['as']}. instead of {old}")
        if "update" not in a and not content:
            if "type" not in a:
                self.err(where, "a plain activity has a `type` (an update step is written `update:`)")
            if not perf and not a.get("agents") and not bound:
                self.err(where, "a plain activity outside a forEach needs performers or agents")
        # outputs: storeIn / appendTo / fill
        out_targets = []
        for o in a.get("outputs", []) or []:
            if not isinstance(o, dict):
                continue
            for k in ("storeIn", "appendTo"):
                if k in o:
                    out_targets.append({"target": o[k], ("value" if k == "storeIn" else "append"): f"$output.{o.get('name')}"})
            if ({"detailedIn", "invokes"} & set(a)) and ({"storeIn", "appendTo"} & set(o)):
                self.err(where, "storeIn/appendTo only on the activity's own outputs")
        # effects
        effs = out_targets + list(a.get("effects", []) or [])
        tg = [str(e.get("target")) for e in effs]
        for t_ in sorted({t_ for t_ in tg if tg.count(t_) > 1}):
            self.warn(where, f"{t_} is written twice by the same activity")
        for e in effs:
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
            if bool(a.get("requires")) != ("onUnmet" in a):
                self.err(where, "requires if and only if onUnmet")
            if "onTimeout" in a and not (a.get("duration") or {}).get("max"):
                self.err(where, "onTimeout needs duration.max")
            for h in HANDLERS:
                if h not in a:
                    continue
                hd = a[h]
                if isinstance(hd, str):
                    if hd not in HANDLER_WORDS:
                        self.err(where, f"{h}: {hd} is not a handler shorthand (continue, retry)")
                        continue
                    hd = HANDLER_WORDS[hd]
                hd = hd or {}
                if "then" in hd:
                    self.err(where, f"{h}.then is draft 4: use resumeAt, or retry: true")
                if hd.get("whenExhausted", "fail") not in ("fail", "skip", "proceed"):
                    self.err(where, f"{h}.whenExhausted is fail, skip or proceed")
                if hd.get("whenExhausted") == "proceed" and h != "onUnmet":
                    self.err(where, f"{h}.whenExhausted: proceed only on onUnmet")
                hkeys = {"do", "resumeAt", "retry", "maxAttempts", "whenExhausted"}
                if set(hd) - hkeys:
                    self.err(where, f"{h} has unknown keys {sorted(set(hd) - hkeys)}")
                if "resumeAt" in hd and "retry" in hd:
                    self.err(where, f"{h} has resumeAt or retry, not both")
                if "do" in hd:
                    self.check_activity(hd["do"], path, f"{where}.{h}.do", roles, names, outputs,
                                        ids, calls, top=False, for_each_ctx=fe, fes=fes)
                t = a.get("activity") if hd.get("retry") is True else hd.get("resumeAt")
                if t is None:
                    continue
                if t not in ids:
                    self.err(where, f"{h}.resumeAt {t} is not a node of this process")
                    continue
                if fe and t != a["activity"]:
                    self.err(where, f"{h}.resumeAt in a forEach activity: use retry, or leave it out")
                tpath = ids[t][1]
                for step in tpath:
                    if step[0] == "P" and step not in path:
                        self.err(where, f"{h}.resumeAt {t} enters a parallel branch")
                        break
                for step in tpath:
                    if step[0] == "R" and step not in path:
                        self.err(where, f"{h}.resumeAt {t} enters a repeat block from outside")
                        break
                for step in tpath:
                    if step[0] == "F" and step not in path:
                        self.err(where, f"{h}.resumeAt {t} enters a forEach block")
                        break
                inner = [st for st in path if st[0] == "F"]
                if inner and inner[-1] not in tpath:
                    self.err(where, f"{h}.resumeAt {t} leaves the forEach block of its run")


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
