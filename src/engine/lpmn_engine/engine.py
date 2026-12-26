"""LPMN engine: executes a model with the semantics of docs/lpmn-runtime.md §3.

A pure library. It has no clock, no threads and no I/O: the host sends commands (a person handed
something in, time has passed, a service answered) and reads what is pending. The same commands
always give the same execution, and `snapshot.py` saves the state between two of them.

Running work is a tree of frames, one per executing node, run, iteration and process. Cancelling a
frame cancels everything below it, which is what the epochs of runtime §4.10 achieve in the net.
"""
from __future__ import annotations

import functools
import heapq
import itertools
from collections import Counter, deque
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from . import expr as X
from . import model as M
from . import soundness
from .expr import Env, EvalError, LSet
from .state import (UNSET, Artifact, ChoiceInstance, Course, GeneratedFragment, Group, Human, Instance, Intake, LogEntry, Mastery,
                    Prerequisite, Refused, conform, timestamp)


def command(fn):
    """An entry point: it is refused before anything changes, or applied completely."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kw):
        if fn.__name__ != "start" and self.status != "RUNNING":
            raise Refused(f"the course is {self.status}", "NOT_STARTED" if self.status == "CREATED" else "COURSE_ENDED")
        try:
            result = fn(self, *args, **kw)
        except EvalError as e:
            raise Refused(str(e)) from e
        self._drain()
        return result
    return wrapper


# ---------------------------------------------------------------------------------------- frames

class Frame:
    def __init__(self, eng: "Engine", parent: Optional["Frame"], node=None):
        self.eng, self.parent, self.node = eng, parent, node
        self.children: List[Frame] = []
        self.alive = True
        self.process: ProcessFrame = getattr(parent, "process", None)
        self.member: Optional[Human] = getattr(parent, "member", None)
        self.group: Optional[Group] = getattr(parent, "group", None)
        self.counters: Counter = getattr(parent, "counters", None)          # per run, iteration or process
        self.unmet: Optional[LSet] = getattr(parent, "unmet", None)
        self.deadline: Optional[datetime] = None
        self.work: Optional[str] = None                                     # its open work item
        if parent:
            parent.children.append(self)

    def open_work(self, id: str):
        """Something outside must answer before this frame goes on (docs/lpmn-api.md §3)."""
        self.work = id
        self.eng.work[id] = self
        self.eng.log("WORK_OPENED", id)
        self.eng.on_work_opened(id, self)

    def close_work(self, reason: str, **why):
        if self.work:
            self.eng.closed[self.work] = reason
            self.eng.log("WORK_CLOSED", self.work, reason=reason, **why)
            self.eng.work.pop(self.work)
            self.work = None

    def env(self, **variables) -> Env:
        if self.unmet is not None:
            variables.setdefault("unmet", self.unmet)
        return Env(self.eng, self.process, self.member, self.group, variables)

    def start(self, path=None): raise NotImplementedError

    def child_done(self, child): raise NotImplementedError

    def finish(self):
        """This frame has ended; the parent goes on."""
        self.alive = False
        if self.parent:
            self.parent.children.remove(self)
            self.eng.post(self.parent, self.parent.child_done, self)

    def cancel(self):
        if self.alive:
            self.alive = False
            for c in list(self.children):
                c.cancel()
            self.children.clear()
            self.cancelled()

    def cancelled(self): pass

    def cancel_children(self):
        for c in list(self.children):
            c.cancel()
        self.children.clear()


class SeqFrame(Frame):
    """A sequence. With `scope`, it is the body of a scope, where a jump can land (§3.6.4)."""

    def __init__(self, eng, parent, nodes, scope=False):
        super().__init__(eng, parent)
        self.nodes, self.scope, self.index = nodes, scope, 0

    def start(self, path=None):
        self.index = path[0] if path else 0
        self.eng.post(self, self.run_node, path[1:] if path else None)

    def run_node(self, path=None):
        if self.index >= len(self.nodes):
            self.finish()
        else:
            node = self.nodes[self.index]
            FRAMES[type(node)](self.eng, self, node).start(path or None)

    def child_done(self, child):
        self.index += 1
        self.run_node()

    def jump(self, path):
        self.cancel_children()
        self.start(path)


class BranchFrame(Frame):
    """Shared by `if` and `choice`: one branch runs, and a jump may enter one without deciding."""

    def enter(self, label, path=None):
        SeqFrame(self.eng, self, self.node.branches[label]).start(path)

    def child_done(self, child): self.finish()


class IfFrame(BranchFrame):
    def start(self, path=None):
        if path:
            return self.enter(path[0], path[1:])
        holds = self.eng.condition(self.node.condition, self.env(), self.node.name)
        self.eng.log("IF_DECIDED", self.node.name, branch="THEN" if holds else "ELSE", **self.eng.who(self))
        self.enter("THEN" if holds else "ELSE")


class ChoiceFrame(BranchFrame):
    choice: Optional[ChoiceInstance] = None

    def start(self, path=None):
        if path:
            return self.enter(path[0], path[1:])
        try:
            choosers = X.evaluate(self.node.by, self.env())
            if choosers is None:
                raise EvalError("`by` is null")
        except EvalError as e:
            return self.process.fail("EXPR_ERROR", f"{self.node.name}: {e}")
        choosers = X.as_set(choosers)
        if not len(choosers):
            return self.process.fail("NO_CHOOSERS", f"nobody may choose at {self.node.name}")
        c = self.choice = ChoiceInstance(self.eng.new_id(self.node.name), list(self.node.branches), choosers,
                                         self.member, self.group, self.eng.now)
        self.eng.choices[c.id] = self
        self.eng.log("CHOICE_OFFERED", c.id, options=c.options, to=list(choosers))
        self.open_work(c.id)
        if self.node.timeout:
            self.deadline = self.eng.timer(self.node.timeout, self, "take_default")

    def take_default(self): self.take(self.node.default, None)

    def take(self, label, by):
        if self.choice.state == "OPEN":
            self.choice.state, self.choice.branch, self.choice.chosen_by = "MADE", label, by
            self.eng.log("CHOICE_MADE", self.choice.id, by, branch=label)
            self.close_work("COMPLETED" if by else "TIMED_OUT")
            self.enter(label)

    def cancelled(self):
        if self.choice and self.choice.state == "OPEN":
            self.choice.state = "WITHDRAWN"
            self.eng.log("CHOICE_WITHDRAWN", self.choice.id)
            self.close_work("CANCELLED")


class ParallelFrame(Frame):
    def start(self, path=None):
        for nodes in self.node.branches.values():
            SeqFrame(self.eng, self, nodes, scope=True).start()

    def child_done(self, child):
        if not self.children:
            self.finish()


class RepeatFrame(Frame):
    iteration = 0

    def start(self, path=None):
        self.iteration += 1
        self.counters = Counter()
        self.eng.log("ITERATION_STARTED", self.node.name, iteration=self.iteration, **self.eng.who(self))
        SeqFrame(self.eng, self, self.node.sequence, scope=True).start()

    def child_done(self, child):
        holds = self.eng.condition(self.node.until, self.env(), self.node.name)
        self.eng.log("ITERATION_ENDED", self.node.name, iteration=self.iteration, until=holds)
        if holds or self.iteration >= self.node.max_iterations:
            self.finish()
        else:
            self.start()


class WaitFrame(Frame):
    def start(self, path=None):
        if self.node.after is not None:
            return self.eng.timer(self.node.after, self, "finish")
        try:
            at = X.evaluate(self.node.at, self.env())
            if not isinstance(at, datetime):
                raise EvalError(f"`at` is {at!r}, not a Timestamp")
        except EvalError as e:
            return self.process.fail("EXPR_ERROR", f"{self.node.name}: {e}")
        self.eng.timer(max(at - self.eng.now, timedelta(0)), self, "finish")


class UpdateFrame(Frame):
    def start(self, path=None):
        try:
            writes = self.eng.prepare(self.node.effects, self.env())
        except EvalError as e:
            return self.process.fail("EXPR_ERROR", f"{self.node.name}: {e}")
        self.eng.apply(writes, self, self.node.name, None)
        self.finish()


class RunFrame(Frame):
    """A child run of a forEach block (§3.3)."""

    def __init__(self, eng, parent, node, element):
        super().__init__(eng, parent, node)
        setattr(self, node.binds, element)
        self.element, self.state, self.counters = element, "WAITING", Counter()
        self.name = f"{node.name}[{element!r}]"

    def start(self, path=None):
        self.state = "RUNNING"
        self.eng.log("RUN_STARTED", self.name)
        SeqFrame(self.eng, self, self.node.sequence, scope=True).start()

    def child_done(self, child):
        self.end("COMPLETED")
        self.finish()

    def end(self, state):
        self.state = state
        self.eng.log("RUN_ENDED", self.name, state=state)

    def cancelled(self):
        if self.state in ("WAITING", "RUNNING"):
            self.end("SKIPPED" if self.state == "WAITING" else "CANCELLED")

    def stop(self):
        """The block's completion timeout: running activities keep what was handed in (§3.5)."""
        def visit(f):
            if isinstance(f, ActivityFrame) and not f.handling:
                f.stop()
            else:
                for c in list(f.children):
                    visit(c)
        visit(self)
        self.end("COMPLETED")


class ForEachFrame(Frame):
    def start(self, path=None):
        n = self.node
        try:
            over = X.evaluate(n.over, self.env())
            if over is None:
                raise EvalError("`forEach` is null")
            elements = list(X.as_set(over))
            kind = Human if n.binds == "member" else Group
            if not all(isinstance(e, kind) for e in elements):
                raise EvalError(f"`forEach` does not give a set of {kind.__name__}")
            runs = [RunFrame(self.eng, self, n, e) for e in elements]
            keys = {r: X.evaluate(n.order_by, r.env()) if n.order_by else None for r in runs}
            # null sorts last, then ties are broken by id (README, finding 6)
            self.queue = deque(sorted(runs, key=lambda r: (keys[r] is None, 0 if keys[r] is None else keys[r],
                                                           natural(r.element.id))))
            self.at_least = self.limit(n.at_least, M.Type("Int"))
            self.fraction = self.limit(n.fraction, M.Type("Real"))
        except (EvalError, TypeError) as e:
            return self.process.fail("EXPR_ERROR", f"{n.name}: {e}")
        self.total, self.completed = len(runs), 0
        if not runs:
            if self.at_least:
                return self.process.fail("COMPLETION_IMPOSSIBLE", f"{n.name}: no runs, but atLeast is {self.at_least}")
            return self.finish()
        if n.timeout:
            self.deadline = self.eng.timer(n.timeout, self, "time_out")
        self.give_turns()

    def limit(self, tree, type_):
        """`atLeast` or `fraction`, evaluated once, when the block is reached."""
        return None if tree is None else conform(self.eng.model, type_, X.evaluate(tree, self.env()))

    def give_turns(self):
        while self.queue:
            self.queue.popleft().start()
            if self.node.sequential:
                break

    def child_done(self, child):
        self.completed += 1
        n = self.node
        if (self.completed == self.total or (self.at_least is not None and self.completed >= self.at_least)
                or (self.fraction is not None and self.completed / self.total >= self.fraction - 1e-9)):
            self.cancel_children()
            self.finish()
        elif n.sequential:
            self.give_turns()

    def time_out(self):
        for run in list(self.children):
            if run.state == "RUNNING":
                run.stop()
        self.cancel_children()
        self.finish()


class ProcessFrame(Frame):
    def __init__(self, eng, parent, definition: M.Process, people: Dict[str, LSet], inputs: Dict[str, Any]):
        super().__init__(eng, parent, definition)
        self.process, self.member, self.group, self.unmet = self, None, None, None
        self.counters, self.people, self.state = Counter(), people, "RUNNING"
        self.id = eng.new_id(definition.name)
        self.started: Dict[str, datetime] = {}                               # for elapsed(@a)
        self.error: Optional[tuple] = None
        self.inputs = {k: inputs[k] if k in inputs else eng.default(f) for k, f in definition.inputs.items()}
        self.outputs = {k: eng.default(f) for k, f in definition.outputs.items()}

    def start(self, path=None):
        self.eng.log("PROCESS_STARTED", self.id, people={r: list(p) for r, p in self.people.items()})
        SeqFrame(self.eng, self, self.node.sequence, scope=True).start()

    def child_done(self, child): self.end("COMPLETED")

    def fail(self, code, detail):
        self.error = (code, detail)
        self.cancel_children()
        self.end("FAILED")

    def end(self, state):
        self.state = state
        self.eng.log("PROCESS_ENDED", self.id, state=state, **({"error": self.error} if self.error else {}))
        self.finish()

    def cancelled(self):
        self.state = "CANCELLED"
        self.eng.log("PROCESS_ENDED", self.id, state="CANCELLED")


class EnsureFailed(Exception):
    pass


class ActivityFrame(Frame):
    node: M.Activity
    handling: Optional[str] = None            # the handler whose `do` is running
    iteration = 0                             # adaptive: fragments asked for
    attempts = 0                              # adaptive: processes returned for the open fragment, refused ones included
    shown: Optional[dict] = None              # adaptive: the state that the generator of the open fragment was given, as JSON
    in_fallback = False
    fragment: Optional[dict] = None           # adaptive: the fragment that is running, as it was given
    arguments_sent: Optional[dict] = None     # what a service was called with
    asked_at: Optional[datetime] = None       # when the open fragment was asked for

    @property
    def agent_id(self) -> Optional[str]:
        """Of the agent that does this activity; in an activity of people, agents only assist."""
        return None if self.node.performers else self.instance.agent_id

    def env(self, **variables):
        return super().env(attempt=self.instance.attempt, **variables)

    # -- start (§3.4.1, steps 1-3)

    def start(self, path=None):
        a = self.node
        self.counters[a.name] += 1
        self.held: List[str] = []
        i = self.instance = Instance(self.eng.new_id(a.name), a.name, self.process.id, self.counters[a.name],
                                     self.member, self.group)
        self.eng.instances[i.id] = self
        unmet = LSet(Prerequisite(k, goal) for k, (test, goal) in enumerate(a.requires)
                     if not self.eng.condition(test, self.env(), i.id))
        if len(unmet):
            self.unmet = unmet
            self.eng.log("PREREQUISITE_UNMET", i.id, unmet=[p.goal or p.index for p in unmet], **self.eng.who(self))
            self.handle("onUnmet")
        else:
            self.bind()

    def bind(self):
        a, i = self.node, self.instance
        try:
            for role, tree in a.performers.items():
                people = X.evaluate(tree, self.env())
                if people is None:
                    raise EvalError(f"the performers of {role} are null")
                i.assignments[role] = conform(self.eng.model, M.Type("Human", True), people)
        except EvalError as e:
            return self.error("EXPR_ERROR", str(e))
        twice = [p for p, n in Counter(p for s in i.assignments.values() for p in s).items() if n > 1]
        if twice:
            return self.error("ROLE_CONFLICT", f"{twice} would play two roles")
        if a.performers and not len(i.people) and not a.calls:
            return self.error("NO_PERFORMERS", "nobody is bound to this activity")
        self.acquire()

    def acquire(self):
        """Take an agent per profile and a unit per physical resource, all together, or wait."""
        a, i = self.node, self.instance
        needs = [p for p in a.agents + a.resources if self.eng.pools.get(p) is not None]
        if any(self.eng.pools[p] < 1 for p in needs):
            i.waiting_for = "RESOURCES"
            if self not in self.eng.waiting:
                self.eng.waiting.append(self)
            return
        if self in self.eng.waiting:
            self.eng.waiting.remove(self)
        for p in needs:
            self.eng.pools[p] -= 1
        self.held = needs
        i.agents = list(a.agents)
        self.run()

    def release(self):
        for p in self.held:
            self.eng.pools[p] += 1
        self.held = []
        if self in self.eng.waiting:
            self.eng.waiting.remove(self)
        for f in list(self.eng.waiting):
            self.eng.post(f, f.acquire_again)

    def acquire_again(self):
        if self in self.eng.waiting:
            self.acquire()

    def run(self):
        a, i = self.node, self.instance
        try:
            i.uses = LSet() if a.uses is None else X.as_set(X.evaluate(a.uses, self.env()))
            arguments = self.arguments()
        except EvalError as e:
            return self.error("EXPR_ERROR", str(e))
        i.state, i.started_at = "RUNNING", self.eng.now
        self.process.started[a.name] = self.eng.now
        self.eng.log("ACTIVITY_STARTED", i.id, performers={r: list(p) for r, p in i.assignments.items()},
                     attempt=i.attempt, **self.eng.who(self))
        if a.timeout:
            self.deadline = self.eng.timer(a.timeout, self, "time_out")
        if a.calls:
            self.call(self.eng.model.processes[a.calls], arguments)
        elif a.adaptive:
            self.next_fragment()
        elif a.invokes:
            i.waiting_for = "SERVICE"
            self.arguments_sent = arguments
            self.eng.log("SERVICE_CALLED", i.id, service=a.invokes, input=arguments)
            self.open_work(i.id)
        else:
            i.waiting_for = "PEOPLE" if a.performers else "AGENTS"
            self.open_work(i.id)

    def arguments(self) -> Dict[str, Any]:
        a = self.node
        if not (a.calls or a.invokes):
            return {}
        fields = self.eng.model.processes[a.calls].inputs if a.calls else self.eng.model.services[a.invokes][0]
        return {k: conform(self.eng.model, fields[k].type, X.evaluate(v, self.env())) for k, v in a.arguments.items()}

    def call(self, definition: M.Process, arguments):
        people = {r: p for r, p in self.instance.assignments.items()}
        problem = cardinality_problem(definition, people)
        if problem:
            return self.error("ROLES_UNMET", problem)
        self.instance.waiting_for = "PROCESS"
        try:
            child = ProcessFrame(self.eng, self, definition, people, arguments)
        except EvalError as e:
            return self.error("EXPR_ERROR", str(e))
        child.start()

    # -- adaptive activities (§3.8)

    def next_fragment(self):
        self.fragment = None
        self.iteration, self.attempts = self.iteration + 1, 0
        self.instance.waiting_for, self.asked_at = "FRAGMENT", self.eng.now
        self.open_work(f"{self.instance.id}/{self.iteration}")               # one work item per fragment

    def check_fragment(self, raw: Any) -> tuple:
        """The process, if it can be read, and every reason why it may not run (§3.8 step 3)."""
        eng, a, people = self.eng, self.node, self.instance.assignments
        process, issues = M.check_fragment(eng.model, raw)
        if process:
            wrong = constraint_problems(eng.model, a, process) + [cardinality_problem(process, people)]
            issues += [M.ValidationIssue("12.7", w, a.name) for w in wrong if w]
            if not errors(issues):                                           # only a valid process can be explored
                issues += soundness.check(eng.model, process, people, self.free())
        return process, issues

    def free(self) -> Dict[str, int]:
        """The units of rooms and agents that this activity and those around it do not hold. Others give theirs back."""
        free, f = Counter(self.eng.capacities), self
        while f is not None:
            if isinstance(f, ActivityFrame):
                free.subtract(f.held)
            f = f.parent
        return free

    def bind_fragment(self, fragment: M.Process, given: dict, agent_id: Optional[str]):
        self.fragment, self.shown = given, None
        self.close_work("COMPLETED", agent_id=agent_id)
        self.eng.log("FRAGMENT_BOUND", self.instance.id, agent_id=agent_id, fragment=fragment.name, iteration=self.iteration)
        self.call(fragment, {})

    def adaptation_failed(self, detail, agent_id: Optional[str] = None):
        self.fragment = self.shown = None
        self.close_work("FAILED", agent_id=agent_id, code="ADAPTATION_FAILED", detail=detail)
        fallback = self.node.adaptive.fallback
        if fallback:
            self.in_fallback = True
            self.call(self.eng.model.processes[fallback], {})
        else:
            self.error("ADAPTATION_FAILED", detail)

    def goals(self) -> LSet:
        return X.as_set(X.evaluate(self.node.goals, self.env())) if self.node.goals else LSet()

    def fragment_ended(self, outputs):
        spec = self.node.adaptive
        if spec.until is not None:
            holds = self.eng.condition(spec.until, self.env(), self.instance.id)
        else:
            holds = all(self.eng.fn_reached(self.env(), g) for g in self.goals())
        if holds:
            self.complete(outputs)
        elif self.iteration < spec.max_iterations:
            self.next_fragment()
        else:
            self.adaptation_failed("`until` does not hold after the last iteration")

    # -- end (§3.4.1 step 5, §3.5)

    def child_done(self, child):
        if self.handling:
            return self.resume(self.node.handlers[self.handling])
        if child.state == "FAILED":
            return self.error("PROCESS_FAILED", f"{child.id}: {child.error[0]}: {child.error[1]}")
        if self.node.adaptive and not self.in_fallback:
            return self.fragment_ended(child.outputs)
        self.complete(child.outputs)

    def complete(self, handed: Dict[str, Any], timed_out=False, stopping=False):
        """Complete atomically: everything that can fail is computed before anything is written."""
        a, i, eng = self.node, self.instance, self.eng
        fields = eng.model.outputs_of(a)
        final = {k: handed[k] if handed.get(k) is not None else (LSet() if f.type.is_set else None)
                 for k, f in fields.items()}
        missing = {k for k in fields if k not in handed} if timed_out else set()
        env = self.env(output=final)
        created: List[Any] = []
        try:
            if not (a.calls or a.adaptive):
                for k, f in fields.items():
                    if k in handed:
                        created += self.fill(f, final[k], env)
            for f in a.outputs:
                if f.ensure is not None and f.name in handed and not eng.condition(f.ensure, env, i.id):
                    raise EnsureFailed(f.name)
            effects = [e for e in a.effects if not (X.outputs_read(e.value) & missing)]
            writes = eng.prepare(effects, env)
        except EnsureFailed as e:
            return self.error("ENSURE_FAILED", f"the rule of output {e} does not hold", stopping)
        except EvalError as e:
            return self.error("EXPR_ERROR", str(e), stopping)
        for c in created:
            eng.register(c, self)
        eng.apply(writes, self, i.id, ", ".join(i.agents) if i.agents and not a.performers else None, self.agent_id)
        i.outputs, i.state, i.timed_out = final, "COMPLETED", timed_out
        i.waiting_for, i.ended_at = None, eng.now
        for p in LSet.merge([i.people, i.subject]):
            eng.completions.add((p, a.name))
        eng.log("ACTIVITY_TIMED_OUT" if timed_out else "ACTIVITY_COMPLETED", i.id, agent_id=self.agent_id,
                **({"missing": sorted(missing)} if missing else {}))
        self.close_work("TIMED_OUT" if timed_out else "COMPLETED", agent_id=self.agent_id)
        self.release()
        if stopping:
            return
        if timed_out and "onTimeout" in a.handlers:
            self.handle("onTimeout")
        else:
            self.finish()

    def fill(self, f: M.Field, value, env) -> List[Any]:
        """Give new artifacts their authors, `given` values and `previous` (§3.4.3)."""
        new = [v for v in X.as_set(value) if isinstance(v, (Artifact, Group)) and v.id is None]
        for v in new:
            if isinstance(v, Artifact):
                i = self.instance
                types = self.eng.model.artifact_types[v.type]
                authors = getattr(f, "authors", None)
                v.authors = i.people
                if authors is not None:
                    who = X.evaluate(authors, env)
                    if who is None:
                        raise EvalError(f"the authors of {f.name} are null")
                    v.authors = conform(self.eng.model, M.Type("Human", True), who)
                for k, tree in getattr(f, "given", {}).items():
                    v.attributes[k] = conform(self.eng.model, types[k].type, X.evaluate(tree, env))
                if getattr(f, "previous", None) is not None:
                    v.previous = conform(self.eng.model, M.Type(v.type, optional=True), X.evaluate(f.previous, env))
                v.agents, v.agent_id, v.activity, v.produced_in = list(i.agents), i.agent_id, self.node.name, i.id
            else:
                for k, d in self.eng.model.state["group"].items():
                    if v.attributes[k] is UNSET:
                        v.attributes[k] = self.eng.default(d)
        return new

    def time_out(self):
        if self.instance.state == "RUNNING":
            self.complete(self.so_far(), timed_out=True)

    def stop(self):
        if self.instance.state == "RUNNING":
            self.complete(self.so_far(), timed_out=True, stopping=True)

    def so_far(self) -> Dict[str, Any]:
        """What was handed in, or the outputs of the called process as they are now."""
        if self.children:
            outputs = dict(self.children[0].outputs)
            self.cancel_children()
            return outputs
        return dict(self.instance.outputs)

    def error(self, code, detail, stopping=False):
        i = self.instance
        i.state, i.waiting_for, i.ended_at, i.outputs = "FAILED", None, self.eng.now, {}
        self.eng.log("ACTIVITY_FAILED", i.id, agent_id=self.agent_id, code=code, detail=detail)
        self.close_work("FAILED", agent_id=self.agent_id, code=code, detail=detail)
        self.cancel_children()
        self.release()
        if stopping:
            return
        if "onError" in self.node.handlers:
            self.handle("onError")
        else:
            self.process.fail(code, f"{i.id}: {detail}")

    def cancelled(self):
        i = getattr(self, "instance", None)
        if i and i.state in ("READY", "RUNNING"):
            i.state, i.waiting_for, i.ended_at = "CANCELLED", None, self.eng.now
            self.eng.log("ACTIVITY_CANCELLED", i.id)
            self.close_work("CANCELLED")
            self.release()
        self.ended()

    def finish(self):
        self.ended()
        super().finish()

    def ended(self):
        """Keep how the instance ended, also when it had no work item of its own (`calls`, `adaptive`, or it
        failed first): `progress` counts instances from `closed` (docs/lpmn-api.md §2, *The state of a course*)."""
        i = getattr(self, "instance", None)
        if i:
            self.eng.closed.setdefault(i.id, outcome(i))

    # -- handlers (§3.6)

    def handle(self, key):
        h, i = self.node.handlers[key], self.instance
        counter = (self.node.name, key)
        if self.counters[counter] >= h.max_attempts:
            self.eng.log("HANDLER_EXHAUSTED", i.id, handler=key, exhausted=h.exhausted)
            if h.exhausted == "PROCEED":
                self.unmet = None
                return self.bind()
            if key == "onUnmet":
                i.state = "SKIPPED" if h.exhausted == "SKIP" else "FAILED"
            if h.exhausted == "SKIP":
                return self.finish()
            return self.process.fail("HANDLER_EXHAUSTED", f"{i.id}: {key} ran {h.max_attempts} time(s)")
        self.counters[counter] += 1
        if key == "onUnmet":
            i.state = "SKIPPED"
        if not h.do:
            return self.resume(h)
        self.handling = key
        if key == "onUnmet":
            self.eng.log("REMEDIATION_STARTED", i.id, do=h.do.name)
        ActivityFrame(self.eng, self, h.do).start()

    def resume(self, h: M.Handler):
        if h.jump_to:
            self.eng.jump(self, h.jump_to)
        else:
            self.finish()


def outcome(i: Instance) -> str:
    """How an instance that is no longer open ended: a reason of `work.closed`, or SKIPPED if it never ran
    (`onUnmet`, runtime §3.6)."""
    if i.state == "COMPLETED":
        return "TIMED_OUT" if i.timed_out else "COMPLETED"
    return i.state if i.state in ("FAILED", "SKIPPED") else "CANCELLED"


FRAMES = {M.Activity: ActivityFrame, M.Update: UpdateFrame, M.Wait: WaitFrame, M.If: IfFrame,
          M.Parallel: ParallelFrame, M.Choice: ChoiceFrame, M.Repeat: RepeatFrame, M.ForEach: ForEachFrame}


def natural(text: str):
    """Sort key that puts L2 before L10."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p)
            for p in ("".join(g) for _, g in itertools.groupby(text, str.isdigit))]


def cardinality_problems(definition: M.Process, people: Dict[str, LSet]) -> Dict[str, str]:
    """By role: what is wrong with the number of its people."""
    return {role: f"{definition.name} needs {lo}..{'*' if hi is None else hi} {role}, not {n}"
            for role, (lo, hi) in definition.roles.items() for n in [len(people.get(role, ()))]
            if n < lo or (hi is not None and n > hi)}


def cardinality_problem(definition: M.Process, people: Dict[str, LSet]) -> Optional[str]:
    """The first one."""
    return next(iter(cardinality_problems(definition, people).values()), None)


def refuse_if(problems: Dict[str, str]):
    """Problems of values, by path (docs/lpmn-api.md §4): all of them in one refusal."""
    if problems:
        raise Refused("; ".join(problems.values()), "INVALID_VALUE", problems=problems)


# ---------------------------------------------------------------------------------------- policy

class CompletionPolicy:
    """Who may complete, and hand in, the work of people (docs/lpmn-api.md §8).

    {"default": ROLE | "ANY", "activities": {name: {"completeBy": [ROLE, ...] | "ANY" | "ALL",
                                                    "contributeBy": [ROLE, ...] | "ANY"}}}
    """

    def __init__(self, model: M.Model, raw: Optional[dict] = None):
        raw = {} if raw is None else raw
        if not isinstance(raw, dict) or not isinstance(raw.get("activities") or {}, dict):
            raise ValueError("completion policy: it is a mapping, and so are its `activities`")
        self.default, self.rules = raw.get("default", "TRAINER"), raw.get("activities") or {}
        known = {a.name: a for p in model.processes.values() for a in M.activities(p.sequence)}
        problems = [f"unknown key {k}" for k in raw if k not in ("default", "activities")]
        if not isinstance(self.default, str) or self.default != "ANY" and self.default not in model.roles:
            problems.append(f"default: unknown role {self.default}")
        for name, rule in self.rules.items():
            if name not in known or not known[name].performers or known[name].calls or known[name].adaptive:
                problems.append(f"{name} is not an activity that people do")
                continue
            if not isinstance(rule, dict):
                problems.append(f"{name} is not a mapping")
                continue
            for key, value in rule.items():
                words = {"completeBy": ("ANY", "ALL"), "contributeBy": ("ANY",)}.get(key)
                if words is None:
                    problems.append(f"{name}: unknown key {key}")
                elif value not in words and not (isinstance(value, list) and value
                                                 and all(isinstance(role, str) and role in known[name].performers for role in value)):
                    problems.append(f"{name}.{key}: {value!r} is not {' or '.join(words)} or roles of the activity")
        if problems:
            raise ValueError("completion policy: " + "; ".join(problems))

    def needs_all(self, i: Instance) -> bool:
        return self.rules.get(i.activity, {}).get("completeBy") == "ALL"

    def completers(self, i: Instance) -> LSet:
        return self._people(i, self.rules.get(i.activity, {}).get("completeBy", [self.default]))

    def contributors(self, i: Instance) -> LSet:
        value = self.rules.get(i.activity, {}).get("contributeBy")
        return self._people(i, value) if value else self.completers(i)

    @staticmethod
    def _people(i: Instance, roles) -> LSet:
        """Nobody bound to the roles: any performer, so that the work can still be completed."""
        chosen = LSet() if isinstance(roles, str) else LSet.merge(i.assignments.get(r) for r in roles)
        return chosen if len(chosen) else i.people


# ---------------------------------------------------------------------------------------- engine

class Engine:
    """One course: a root process instance and everything below it.

    `agents` limits how many instances each agent profile serves at once (default: no limit).
    `completion` says who may complete an activity that people do (`CompletionPolicy`). By default
    its TRAINER, if it has one, else any performer.
    """

    def __init__(self, model: M.Model, agents: Optional[Dict[str, int]] = None,
                 completion: Optional[dict] = None):
        self.model, self.policy = model, CompletionPolicy(model, completion)
        self.status = "CREATED"
        self.now: Optional[datetime] = None
        self.course = Course()
        self.humans: Dict[str, Human] = {}
        self.groups: Dict[str, Group] = {}
        self.artifacts: Dict[str, Artifact] = {}
        self.instances: Dict[str, ActivityFrame] = {}
        self.choices: Dict[str, ChoiceFrame] = {}
        self.work: Dict[str, Frame] = {}                                     # open work items
        self.on_work_opened = lambda id, frame: None                         # a hook for the API layer
        self.closed: Dict[str, str] = {}                                     # closed ones, with the reason
        self.completions: set = set()
        self.history: List[LogEntry] = []
        self.generated: List[GeneratedFragment] = []                         # for whoever stores them
        self.root: Optional[ProcessFrame] = None
        self.waiting: List[ActivityFrame] = []
        self.pools: Dict[str, Optional[float]] = {
            n: r["capacity"] for n, r in model.resources.items() if r.get("capacity") is not None}
        self.pools.update(agents or {})
        self.capacities = dict(self.pools)                                   # `pools` has what is free of them
        self._ids: Counter = Counter()
        self._timers: list = []
        self._order = itertools.count()
        self._queue: deque = deque()
        self._intake = Intake(model, self.humans, self.groups, self.artifacts)

    # -- commands

    @command
    def start(self, process: str, people: Dict[str, List[str]], members: Optional[Dict[str, dict]] = None,
              course: Optional[dict] = None, inputs: Optional[dict] = None, now: str = "2027-01-11T09:00:00Z"):
        """Start the root process. `members` and `course` give the provided attributes. Refused with every
        problem of people, attributes and inputs, by path."""
        if self.status != "CREATED":
            raise Refused("already started", "ALREADY_STARTED")
        if process not in self.model.processes:
            raise Refused(f"no process {process}")
        definition, data, began = self.model.processes[process], members or {}, timestamp(now)
        ids = list(dict.fromkeys(p for ps in people.values() for p in ps))
        found = {p: self._provided("member", data.get(p, {}), p) for p in ids}
        made = {p: Human(p, values) for p, (values, _) in found.items()}
        cast = {r: LSet(made[p] for p in ps) for r, ps in people.items()}
        attributes, wrong = self._provided("course", course or {}, "the course")
        values, wrong_inputs = self._inputs(definition, inputs or {})
        refuse_if({**{f"people.{r}": f"unknown role {r}" for r in people if r not in self.model.roles},
                   **{f"people.{r}": problem for r, problem in cardinality_problems(definition, cast).items()},
                   **{f"members.{p}.{k}": problem for p, (_, problems) in found.items() for k, problem in problems.items()},
                   **{f"course.{k}": problem for k, problem in wrong.items()},
                   **{f"inputs.{k}": problem for k, problem in wrong_inputs.items()}})
        self.root = ProcessFrame(self, None, definition, cast, values)
        self.now, self.status = began, "RUNNING"
        self.humans.update(made)
        self.course.attributes = attributes
        self.root.start()
        self._log_provided("course", self.root.id, attributes)
        for h in made.values():
            self._log_provided("member", h.id, h.attributes, member=h)

    @command
    def add_person(self, person: str, roles: List[str], data: Optional[dict] = None):
        """Add someone to the root process. Blocks already reached get no run for them (§3.3). Refused with
        every problem, by path."""
        problems = {"person": f"{person} already takes part"} if person in self.humans else {}
        for r in roles:
            hi = self.root.node.roles.get(r, (0, None))[1]
            if r not in self.model.roles:
                problems[f"roles.{r}"] = f"unknown role {r}"
            elif hi is not None and len(self.root.people.get(r, ())) >= hi:
                problems[f"roles.{r}"] = f"there is no place for another {r}"
        values, wrong = self._provided("member", data or {}, person)
        refuse_if({**problems, **{f"attributes.{k}": problem for k, problem in wrong.items()}})
        human = self.humans[person] = Human(person, values)
        for r in roles:
            self.root.people[r] = LSet([*self.root.people.get(r, ()), human])
        self.log("PERSON_ENROLLED", person, roles=roles)
        self._log_provided("member", person, human.attributes, member=human)

    @command
    def contribute(self, instance: str, outputs: Dict[str, Any], by: str, agent_id: Optional[str] = None):
        """Hand in outputs of a plain activity, all or none; handing one in again replaces it.
        `agent_id` is the external system's identifier of the agent, if `by` is an agent profile."""
        self._contribute(instance, outputs, by, agent_id)

    @command
    def complete(self, instance: str, outputs: Dict[str, Any], by: str, agent_id: Optional[str] = None):
        """Hand in what remains and say the activity is finished, in one step."""
        self._complete(instance, outputs, by, agent_id)

    @command
    def hand_in(self, instance: str, output: str, value: Any, by: str):
        self._contribute(instance, {output: value}, by)

    @command
    def done(self, instance: str, by: str):
        self._complete(instance, {}, by)

    @command
    def choose(self, choice: str, option: str, by: str):
        f = self._open(choice)
        if not isinstance(f, ChoiceFrame):
            raise Refused(f"{choice} is not a choice", "NOT_ALLOWED")
        if self.humans.get(by) not in f.choice.choosers:
            raise Refused(f"{by} may not choose here", "NOT_ALLOWED")
        if option not in f.choice.options:
            raise Refused(f"{option!r} is not an option of {choice}")
        f.take(option, by)

    @command
    def advance(self, to: str):
        """Move the clock to a timestamp, or by a duration such as 7d. Timers fire in order."""
        try:
            target = self.now + X.parse_duration(to)
        except X.ExprSyntaxError:
            target = timestamp(to)
        if target < self.now:
            raise Refused("time does not go back")
        while self._timers and self._timers[0][0] <= target and self.status == "RUNNING":
            due, _, frame, action = heapq.heappop(self._timers)
            if frame.alive:
                self.now = max(self.now, due)
                getattr(frame, action)()
                self._drain()
        self.now = target

    @command
    def service_succeeded(self, instance: str, outputs: Dict[str, Any]):
        f = self._awaiting(instance, "SERVICE")
        fields, values = self.model.outputs_of(f.node), {}
        try:
            for k in outputs:
                if k not in fields:
                    raise EvalError(f"the service has no output {k}")
            for k, o in fields.items():
                values[k] = self._intake.value(o.type, outputs.get(k), create=True)
                self._complete_artifacts(o, values[k])
        except EvalError as e:
            return f.error("EXPR_ERROR", str(e))                               # §3.9: wrong type from a service
        f.complete(values)

    @command
    def service_failed(self, instance: str, code: str):
        self._awaiting(instance, "SERVICE").error("SERVICE_FAILED", code)

    @command
    def agent_failed(self, instance: str, code: str, agent_id: Optional[str] = None):
        """The agents doing an activity without performers cannot do it (§3.4.2)."""
        f = self._awaiting(instance, "AGENTS")
        f.instance.agent_id = agent_id or f.instance.agent_id
        f.error("AGENT_FAILED", code)

    @command
    def provide_fragment(self, instance: str, process: dict, agent_id: Optional[str] = None):
        """Give an adaptive activity its generated process. An invalid one is refused, with every reason, and recorded."""
        f = self._awaiting(instance, "FRAGMENT")
        fragment, issues = f.check_fragment(process)
        wrong = errors(issues)
        f.attempts += 1
        name = process.get("process") if isinstance(process, dict) else None
        self.generated.append(GeneratedFragment(
            instance, f.instance.uses, f.iteration, f.attempts, process, f.shown, issues, "DISCARDED" if wrong else "BOUND",
            f.node.adaptive.generator, agent_id, self.now))
        self.log("FRAGMENT_GENERATED", instance, f.node.adaptive.generator, agent_id, fragment=name if isinstance(name, str) else None,
                 iteration=f.iteration, attempt=f.attempts, valid=not wrong)
        if wrong:
            raise Refused("invalid fragment: " + "; ".join(map(str, wrong)), "INVALID_FRAGMENT", problems=[i.as_json() for i in wrong])
        f.bind_fragment(fragment, process, agent_id)

    @command
    def generation_failed(self, instance: str, detail: str = "", agent_id: Optional[str] = None):
        self._awaiting(instance, "FRAGMENT").adaptation_failed(detail, agent_id)

    # -- what is pending

    def open_instances(self, waiting_for: Optional[str] = None) -> List[Instance]:
        return [f.instance for f in self.instances.values()
                if f.alive and f.instance.waiting_for and waiting_for in (None, f.instance.waiting_for)]

    def tasks(self, person: str) -> List[Instance]:
        """The activities waiting for this person."""
        human = self.humans[person]
        return [i for i in self.open_instances("PEOPLE") if human in i.people]

    def open_choices(self, person: Optional[str] = None) -> List[ChoiceInstance]:
        return [f.choice for f in self.choices.values() if f.alive and f.choice.state == "OPEN"
                and (person is None or self.humans[person] in f.choice.choosers)]

    def next_timer(self) -> Optional[datetime]:
        while self._timers and not self._timers[0][2].alive:
            heapq.heappop(self._timers)
        return self._timers[0][0] if self._timers else None

    def instance(self, id: str) -> Instance: return self.instances[id].instance

    # -- internals used by the frames

    def post(self, frame, fn, *args): self._queue.append((frame, fn, args))

    def _drain(self):
        while self._queue:
            frame, fn, args = self._queue.popleft()
            if frame.alive:
                fn(*args)
        if self.root and not self.root.alive and self.status == "RUNNING":
            self.status = self.root.state

    def timer(self, after: timedelta, frame, action: str) -> Optional[datetime]:
        """When it is due. `action` is the name of a method, so that a timer can be saved:
        time_out, take_default or finish."""
        try:
            due = self.now + after
        except OverflowError:                                                # beyond the year 9999: never
            return None
        heapq.heappush(self._timers, (due, next(self._order), frame, action))
        return due

    def new_id(self, name):
        self._ids[name] += 1
        return f"{name}#{self._ids[name]}"

    def log(self, action, target, actor=None, agent_id=None, **details):
        self.history.append(LogEntry(self.now, action, target, actor, details, agent_id))

    @staticmethod
    def who(frame) -> dict:
        return {k: getattr(frame, k) for k in ("member", "group") if getattr(frame, k) is not None}

    def condition(self, tree, env, where) -> bool:
        try:
            return X.evaluate_condition(tree, env)
        except EvalError as e:
            self.log("EXPRESSION_ERROR", where, detail=str(e))
            return False

    def default(self, f: M.Field):
        if f.default is None:
            return LSet() if f.type.is_set else None
        value = X.evaluate(f.default, Env(self))
        return conform(self.model, f.type, value)

    def jump(self, frame: ActivityFrame, target: str):
        """Resume at `target`: the innermost scope holding both is cancelled and restarted there."""
        self.log("JUMP", frame.instance.id, to=target)
        outer = frame.parent
        while outer is not None:
            if isinstance(outer, SeqFrame) and outer.scope:
                path = M.find_path(outer.nodes, target)
                if path:
                    return outer.jump(path)
            outer = outer.parent if not isinstance(outer, ProcessFrame) else None
        raise AssertionError(f"{target} cannot be reached; the validator should have refused the model")

    def prepare(self, effects: List[M.Effect], env: Env) -> list:
        """Evaluate every effect on the state before the step (§3.7)."""
        writes = []
        for e in effects:
            root, attr, key = e.target
            value = X.evaluate(e.value, env)
            if root == "member" and attr == "mastery":
                value = conform(self.model, M.Type("Real") if key else M.Type("Mastery"), value)
                if key and not 0 <= value <= 1:
                    raise EvalError(f"`{e.text}`: mastery is between 0 and 1, not {value}")
            else:
                f = env.process.node.outputs[attr] if root == "process" else self.model.state[root][attr]
                value = conform(self.model, f.type, value)
            writes.append((e, value))
        return writes

    def apply(self, writes, frame: Frame, source: str, actor: Optional[str], agent_id: Optional[str] = None):
        for e, value in writes:
            root, attr, key = e.target
            if root == "member" and attr == "mastery":
                store, name = frame.member.mastery, key
                new = {key: value} if key else {c: value.get(c, 0.0) for c in self.model.competences
                                                if value.get(c, 0.0) != store.get(c, 0.0)}
                for competence, level in new.items():
                    self.log("EVIDENCE_RECORDED", source, actor, agent_id, member=frame.member, competence=competence, value=level)
                if not key:
                    old, frame.member.mastery = Mastery(store), dict(value)
                    self.log("STATE_UPDATED", source, actor, agent_id, path="member.mastery", operator=e.op, old=old, new=value,
                             member=frame.member)
                    continue
            else:
                store = {"member": frame.member and frame.member.attributes,
                         "group": frame.group and frame.group.attributes,
                         "course": self.course.attributes, "process": frame.process.outputs}[root]
                name = attr
            old = store.get(name)
            store[name] = LSet.merge([old, value]) if e.op == "ADD" else value
            added = {"added": [v for v in X.as_set(value) if v not in X.as_set(old)]} if e.op == "ADD" else {}
            self.log("STATE_UPDATED", source, actor, agent_id, path=f"{root}.{attr}" + (f"[@{key}]" if key else ""),
                     operator=e.op, old=old, new=store[name], **added,
                     **({root: getattr(frame, root)} if root in ("member", "group") else {}))

    def register(self, thing, frame: ActivityFrame):
        if isinstance(thing, Artifact):
            thing.id, thing.created_at = self.new_id(thing.type), self.now
            self.artifacts[thing.id] = thing
            self.log("ARTIFACT_PRODUCED", thing.id, agent_id=thing.agent_id, by=frame.instance.id)
        else:
            thing.id = self.new_id("group")
            self.groups[thing.id] = thing
            self.log("GROUP_FORMED", thing.id, agent_id=frame.agent_id, label=thing.label, members=list(thing.members))

    # -- navigation and functions of the expression language

    def navigate(self, base, attr, key):
        if isinstance(base, dict):                                             # $output
            store = base
        elif isinstance(base, Human):
            if attr == "mastery":
                return Mastery(base.mastery) if key is None else base.mastery.get(key, 0.0)
            if attr == "groups":
                return LSet(g for g in X.as_set(self.course.attributes.get("groups")) if base in g.members)
            store = base.attributes
        elif isinstance(base, Group):
            store = {**base.attributes, "members": base.members}
        elif isinstance(base, Artifact):
            store = {**base.attributes, "authors": base.authors, "createdAt": base.created_at,
                     "activity": X.ElementRef(base.activity) if base.activity else None, "previous": base.previous}
        elif isinstance(base, Course):
            store = base.attributes
        elif isinstance(base, ProcessFrame):
            store = {**base.inputs, **base.outputs}
        else:
            raise EvalError(f"{base!r} has no attributes")
        if attr not in store:
            raise EvalError(f"{base!r} has no attribute {attr}")
        return None if store[attr] is UNSET else store[attr]

    def fn_people(self, env, role): return env.process.people.get(role, LSet())

    def fn_reached(self, env, goal):
        competence, level = self.model.goals[goal.name]
        if env.member is None:
            raise EvalError("`reached` needs `member`")
        return env.member.mastery.get(competence, 0.0) >= level

    def fn_completed(self, env, activity):
        if env.member is None:
            raise EvalError("`completed` needs `member`")
        return (env.member, activity.name) in self.completions

    def fn_goals(self, env, unmet): return LSet(X.ElementRef(p.goal) for p in X.as_set(unmet) if p.goal)

    def fn_now(self, env): return self.now

    def fn_elapsed(self, env, activity):
        at = env.process.started.get(activity.name)
        return None if at is None else self.now - at

    # -- helpers of the commands

    def _provided(self, root: str, data: dict, owner: str) -> Tuple[Dict[str, Any], Dict[str, str]]:
        """The first values of someone's or the course's attributes, and the problems of those given, by attribute."""
        fields, out = self.model.state[root], {}
        problems = {k: f"{k} is not a provided attribute of {owner}" for k in data if k not in fields or not fields[k].provided}
        for k, f in fields.items():
            if k in problems:
                continue
            if data.get(k) is None and f.provided and f.default is None and not f.type.optional:
                problems[k] = f"{owner} has no value for the provided attribute {k}"
                continue
            try:
                out[k] = self.default(f) if data.get(k) is None else self._intake.value(f.type, data[k])
            except EvalError as e:
                problems[k] = f"{k} of {owner}: {e}"
        return out, problems

    def _inputs(self, definition: M.Process, given: dict) -> Tuple[Dict[str, Any], Dict[str, str]]:
        """The inputs of the root process that were given, and the problems, by input. Others are ignored."""
        out, problems = {}, {}
        for k, f in definition.inputs.items():
            if k in given:
                try:
                    out[k] = self._intake.value(f.type, given[k])
                except EvalError as e:
                    problems[k] = f"the input {k}: {e}"
            elif f.default is None and not f.type.optional:
                problems[k] = f"the input {k} is required"
        return out, problems

    def _log_provided(self, root: str, target: str, attributes: Dict[str, Any], **whose):
        """The values of provided attributes are logged once, when they are filled (§1.10)."""
        for k, f in self.model.state[root].items():
            if f.provided:
                self.log("STATE_UPDATED", target, path=f"{root}.{k}", operator="SET", old=None, new=attributes[k], **whose)

    def _complete_artifacts(self, f: M.Field, value):
        """Whoever hands in a new artifact fills in what the model does not give (§3.4.3)."""
        for v in X.as_set(value):
            if isinstance(v, Artifact) and v.id is None:
                for k, d in self.model.artifact_types[v.type].items():
                    if v.attributes[k] is None:
                        if d.type.is_set:
                            v.attributes[k] = LSet()
                        elif not d.type.optional and k not in getattr(f, "given", {}):
                            raise EvalError(f"{v.type}.{k} is missing")

    def _awaiting(self, instance: str, what: str) -> ActivityFrame:
        f = self.instances.get(instance)
        if not f or not f.alive or f.instance.waiting_for != what:
            if instance in self.closed:
                raise Refused(f"{instance} has ended", "CLOSED", reason=self.closed[instance])
            raise Refused(f"{instance} is not waiting for {what.lower()}", "NOT_OPEN")
        return f

    def _open(self, work: str) -> Frame:
        if work in self.work:
            return self.work[work]
        if work in self.closed:
            raise Refused(f"{work} has ended", "CLOSED", reason=self.closed[work])
        raise Refused(f"{work} is not open", "NOT_OPEN")

    def _plain(self, instance: str, by: str, completing: bool) -> ActivityFrame:
        """The open activity, if `by` may act on it. Assisting agents may hand in but not complete."""
        f = self._open(instance)
        i = f.instance if isinstance(f, ActivityFrame) else None
        if i is None or i.waiting_for not in ("PEOPLE", "AGENTS"):
            raise Refused(f"{instance} is not done by people or agents", "NOT_ALLOWED")
        if i.waiting_for == "AGENTS":
            allowed = by in i.agents
        else:
            people = self.policy.completers(i) if completing else self.policy.contributors(i)
            allowed = self.humans.get(by) in people or (not completing and by in i.agents)
        if not allowed:
            raise Refused(f"{by} may not {'complete' if completing else 'hand in'} {instance}", "NOT_ALLOWED")
        return f

    def _stage(self, f: ActivityFrame, outputs: Dict[str, Any]) -> Dict[str, Any]:
        """Convert and check every value before any is stored."""
        fields, made, problems = self.model.outputs_of(f.node), {}, {}
        for name, value in outputs.items():
            try:
                if name not in fields:
                    raise EvalError(f"{f.node.name} has no output {name}")
                made[name] = self._intake.value(fields[name].type, value, create=True)
                self._complete_artifacts(fields[name], made[name])
            except EvalError as e:
                problems[name] = str(e)
        refuse_if(problems)
        return made

    def _contribute(self, instance, outputs, by, agent_id=None):
        f = self._plain(instance, by, completing=False)
        f.instance.outputs.update(self._stage(f, outputs))
        f.instance.agent_id = agent_id or f.instance.agent_id
        self.log("WORK_UPDATED", instance, by, agent_id, outputs=list(outputs))

    def _complete(self, instance, outputs, by, agent_id=None):
        f = self._plain(instance, by, completing=True)
        if outputs:
            self._plain(instance, by, completing=False)
        i, made = f.instance, self._stage(f, outputs)
        final = {**i.outputs, **made}
        missing = [k for k, o in self.model.outputs_of(f.node).items()
                   if final.get(k) is None and not o.type.optional]
        if missing:
            raise Refused(f"still to hand in: {', '.join(missing)}", "INCOMPLETE", missing=missing)
        i.outputs, i.agent_id = final, agent_id or i.agent_id
        if by not in i.done_by:
            i.done_by.append(by)
        if self.policy.needs_all(i) and not {p.id for p in i.people} <= set(i.done_by):
            self.log("WORK_UPDATED", instance, by, outputs=list(outputs), done_by=list(i.done_by))
        else:
            f.complete(final)


def errors(issues: List[M.ValidationIssue]) -> List[M.ValidationIssue]: return [i for i in issues if i.severity == "ERROR"]


def constraint_problems(model: M.Model, a: M.Activity, p: M.Process) -> List[str]:
    """What a fragment breaks of the constraints (metamodel §10) and of the outputs to return (§12.7)."""
    c, out = a.adaptive.constraints, []
    inside = list(M.activities(p.sequence))
    if c.get("maxActivities") and len(inside) > c["maxActivities"]:
        out.append(f"{len(inside)} activities, more than {c['maxActivities']}")
    total = sum((x.duration or timedelta(0) for x in inside), timedelta(0))
    if c.get("maxDuration") and total > X.parse_duration(c["maxDuration"]):
        out.append(f"longer than {c['maxDuration']}")
    for key, get in (("modalities", lambda x: [x.modality] if x.modality else []), ("agents", lambda x: x.agents),
                     ("types", lambda x: [x.type] if x.type else []), ("resources", lambda x: x.resources)):
        extra = {v for x in inside for v in get(x)} - set(c.get(key) or [])
        if c.get(key) and extra:
            out.append(f"{key} not allowed: {', '.join(sorted(extra))}")
    extra = set(p.strategies) - set(c.get("strategies") or [])
    if c.get("strategies") and extra:
        out.append(f"strategies not allowed: {', '.join(sorted(extra))}")
    for t in c.get("requiredTypes") or []:
        if t not in [x.type for x in inside]:
            out.append(f"no {t} activity")
    if c.get("lastType") and (not inside or inside[-1].type != c["lastType"]):
        out.append(f"the last activity is not {c['lastType']}")
    for k, f in model.outputs_of(a).items():
        g = p.outputs.get(k)
        if not g or (g.type.base, g.type.is_set) != (f.type.base, f.type.is_set):
            out.append(f"the output {k}: {f.type} is missing")
    return out
