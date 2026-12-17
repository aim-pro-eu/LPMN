"""Soundness of a generated fragment (docs/lpmn-runtime.md §3.8): from every state that it can reach,
it can still end, and it can complete.

Blocks are sound by construction (runtime §4.4). What can still go wrong is waiting for a room or an
agent that is never free again: for example when an activity holds a room while the process it calls
needs the same one. So the states are explored, with the two simplifications that §3.8 permits:

- conditions and choices are free: every branch may be taken, and an activity may complete, time out or fail;
- a `forEach` has none, one or two runs, or fewer if the fragment's people allow no more.

Failing is a proper end: what follows is decided by handlers. What needs no room or agent can never
be stuck, so it is passed in one step.

A state is a term: what is active, nested like the blocks around it.

    ("in", s, i, t)        in sequence `s`, at node `i`, where `t` is active
    ("new", s)             a branch or run that has not begun
    ("branches", n, ts)    in a parallel block, the branches still going
    ("runs", n, left, ts)  in a forEach block, the runs still going, and how many come after them
    ("turn", n, t)         in an iteration of a repeat block
    ("wait", n)            activity `n` waits for its rooms and agents
    ("hold", n, t)         activity `n` runs and has them, and `t` is active in the process inside it
    ("do", n, key, t)      the `do` of a handler of activity `n`

A step of a term leads to other terms, or to an outcome for what is around it: DONE, FAILED or a jump.
Everything is kept in the order in which it is found, so the same fragment always gets the same answer.
"""
from __future__ import annotations

from collections import Counter, deque
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import model as M

MAX_STATES = 50_000
DONE, FAILED, JUMP = "DONE", "FAILED", "jump"
RULE = "runtime 3.8"


def check(model: M.Model, fragment: M.Process, people: Dict[str, Any], free: Dict[str, int]) -> List[M.ValidationIssue]:
    """The reasons why a valid fragment is not sound. `people` are its people by role, and `free` the units of
    each limited resource and agent that the activities around it do not hold."""
    return _Explorer(model, fragment, people, free).issues()


def _active(outcome) -> bool: return isinstance(outcome, tuple) and outcome[0] != JUMP


def _distinct(outcomes: Iterable) -> list: return list(dict.fromkeys(outcomes))


class _Explorer:
    def __init__(self, model, fragment, people, free):
        self.model, self.fragment, self.free = model, fragment, free
        self.things: List[Any] = []                                          # nodes and sequences, by number
        self.numbers: Dict[int, int] = {}                                    # id → number
        self.scopes: set = set()                                             # the sequences where a jump can land (§3.6.4)
        self.known: Dict[tuple, list] = {}                                   # what `enter` found
        self.most = {id(n): self.most_runs(n, people) for n in _blocks(fragment.sequence) if isinstance(n, M.ForEach)}

    def number(self, thing) -> int:
        if id(thing) not in self.numbers:
            self.numbers[id(thing)] = len(self.things)
            self.things.append(thing)
        return self.numbers[id(thing)]

    def scope(self, nodes: list) -> int:
        s = self.number(nodes)
        self.scopes.add(s)
        return s

    @staticmethod
    def most_runs(n: M.ForEach, people) -> int:
        """Known only for `people(ROLE)`, or a part of it."""
        over = n.over
        while over[0] == "pred" and over[1] == "filter":
            over = over[3]
        return min(2, len(people.get(over[2][0][1], ()))) if over[:2] == ("call", "people") else 2

    # -- exploring

    def issues(self) -> List[M.ValidationIssue]:
        start = self.enter(self.scope(self.fragment.sequence))
        states = [o for o in start if _active(o)]
        found = {o: n for n, o in enumerate(states)}
        before: List[List[int]] = [[] for _ in states]                       # from where each is reached
        completes, ends, final = DONE in start, deque(), []
        n = -1
        while (n := n + 1) < len(states):                                    # the list grows meanwhile
            outcomes = self.step(states[n], self.left(states[n]))
            if not outcomes:
                final.append(n)
            for o in outcomes:
                if not _active(o):
                    completes = completes or o == DONE
                    ends.append(n)
                    continue
                if o not in found:
                    if len(states) >= MAX_STATES:
                        return [self.issue(f"soundness could not be decided: the fragment has more than {MAX_STATES} states")]
                    found[o] = len(states)
                    states.append(o)
                    before.append([])
                before[found[o]].append(n)
        can_end = set()
        while ends:
            n = ends.popleft()
            if n not in can_end:
                can_end.add(n)
                ends.extend(before[n])
        stuck = next((n for n in (*final, *range(len(states))) if n not in can_end), None)
        if stuck is not None:
            return [self.stuck(states[stuck])]
        return [] if completes else [self.issue("the fragment can only fail, and never complete")]

    def issue(self, message, element=None) -> M.ValidationIssue:
        return M.ValidationIssue(RULE, message, element or self.fragment.name)

    def stuck(self, state) -> M.ValidationIssue:
        left, waiting = self.left(state), [self.things[n] for n in _distinct(self.waiting(state))]
        why = "; ".join(f"{a.name} waits for {', '.join(p for p in self.needs(a) if left[p] < 1)}" for a in waiting)
        return self.issue(f"the fragment can get stuck, with nothing left that could free what is needed: {why}", waiting[0].name)

    def waiting(self, term) -> List[int]:
        return [term[1]] if term[0] == "wait" else [n for t in _inside(term) for n in self.waiting(t)]

    def needs(self, a: M.Activity) -> List[str]: return [p for p in dict.fromkeys(a.agents + a.resources) if p in self.free]

    def left(self, term) -> Counter:
        """What is free in this state."""
        left = Counter(self.free)

        def take(t):
            if t[0] == "hold":
                left.subtract(self.needs(self.things[t[1]]))
            for inner in _inside(t):
                take(inner)
        take(term)
        return left

    # -- what begins: the outcomes of reaching something, until the first that has to wait

    def enter(self, s: int, path: Tuple = (0,)) -> list:
        """A sequence from a place in it: an index, or the way into a branch, which a jump takes without a decision."""
        if (s, path) not in self.known:
            self.known[s, path] = self.settle(s, None, [], path)
        return self.known[s, path]

    def settle(self, s: int, at: Optional[int], outcomes: list, begin: Optional[Tuple] = None) -> list:
        """Where sequence `s` gets to when its node `at` has these outcomes."""
        nodes, out, seen = self.things[s], [], set()
        todo = deque((at, o) for o in outcomes)

        def go(path):
            if path in seen:
                return
            seen.add(path)
            if path[0] >= len(nodes):
                return out.append(DONE)
            node = nodes[path[0]]
            found = self.enter(self.number(node.branches[path[1]]), path[2:]) if len(path) > 1 else self.start(node)
            todo.extend((path[0], o) for o in found)
        if begin:
            go(begin)
        while todo:
            i, o = todo.popleft()
            target = M.find_path(nodes, o[1]) if o[0] == JUMP and s in self.scopes else None
            if o == DONE:
                go((i + 1,))
            elif target:
                go(tuple(target))
            else:
                out.append(("in", s, i, o) if _active(o) else o)
        return _distinct(out)

    def start(self, node) -> list: return _distinct(getattr(self, "start_" + type(node).__name__)(node))

    def start_Update(self, n): return [DONE, FAILED]                         # an expression may fail (§3.9)

    def start_Wait(self, n): return [DONE] if n.at is None else [DONE, FAILED]

    def start_If(self, n): return [o for b in n.branches.values() for o in self.enter(self.number(b))]

    def start_Choice(self, n): return [*self.start_If(n), FAILED]            # nobody may choose

    def start_Parallel(self, n):
        begun = {self.scope(b): self.enter(self.scope(b)) for b in n.branches.values()}
        going = tuple(("new", s) for s, outcomes in begun.items() if any(map(_active, outcomes)))
        passed = [o for s, outcomes in begun.items() if ("new", s) not in going for o in outcomes if o != DONE]
        return [*passed, ("branches", self.number(n), going) if going else DONE]

    def start_ForEach(self, n):
        most, s = self.most.get(id(n), 2), self.scope(n.sequence)
        if most == 0 and n.at_least and n.at_least[0] == "lit" and n.at_least[1]:
            return [FAILED]                                                  # no runs, but `atLeast` asks for some
        begun = self.enter(s)
        if not most or not any(map(_active, begun)):
            return [DONE, FAILED]
        runs = lambda k: (k - 1, (("new", s),)) if n.sequential else (0, (("new", s),) * k)
        return [DONE, FAILED, *(("runs", self.number(n), *runs(k)) for k in range(1, most + 1))]

    def start_Repeat(self, n):
        return [("turn", self.number(n), o) if _active(o) else o for o in self.enter(self.scope(n.sequence))]

    # -- activities (§3.4.1, §3.6)

    def start_Activity(self, a):
        return [*(self.handle(a, "onUnmet") if a.requires else []), *self.bind(a)]

    def bind(self, a) -> list:
        """Nothing can be held before every room and agent is free, and the performers may be wrong before that."""
        return [("wait", self.number(a)), *self.fail(a)] if self.needs(a) else self.run(a)

    def run(self, a) -> list:
        """It has what it needs."""
        inside: List[Any] = [DONE, FAILED]
        process = a.calls or (a.adaptive and a.adaptive.fallback)            # a fragment in it is checked when it comes
        if process:
            found = self.enter(self.scope(self.model.processes[process].sequence))
            inside = [*found, *(inside if a.adaptive else [])]
        return [*self.ended(a, inside), *self.time_out(a), *self.fail(a)]

    def ended(self, a, inside: list) -> list:
        """Where the activity gets to when the process inside it has these outcomes. It may also complete and break an `ensure`."""
        return [x for o in inside for x in ([("hold", self.number(a), o)] if _active(o) else [DONE, *self.fail(a)] if o == DONE else self.fail(a))]

    def fail(self, a) -> list: return self.handle(a, "onError") if "onError" in a.handlers else [FAILED]

    def time_out(self, a) -> list:
        return [] if a.timeout is None else self.handle(a, "onTimeout") if "onTimeout" in a.handlers else [DONE]

    def handle(self, a, key) -> list:
        h = a.handlers[key]
        exhausted = {"PROCEED": lambda: self.bind(a), "SKIP": lambda: [DONE], "FAIL": lambda: [FAILED]}[h.exhausted]()
        return [*exhausted, *self.handled(a, key, self.start(h.do) if h.do else [DONE])]

    def handled(self, a, key, outcomes: list) -> list:
        h = a.handlers[key]
        after = (JUMP, h.jump_to) if h.jump_to else DONE
        return [("do", self.number(a), key, o) if _active(o) else after if o == DONE else o for o in outcomes]

    # -- what happens next: one step of one active part

    def step(self, t, left) -> list: return _distinct(getattr(self, "step_" + t[0])(*t[1:], left))

    def step_in(self, s, i, t, left): return self.settle(s, i, self.step(t, left))

    def step_new(self, s, left): return self.enter(s)

    def each(self, ts, left) -> Iterable[tuple]:
        """Every step of one of several, with the others."""
        for t in dict.fromkeys(ts):
            others = list(ts)
            others.remove(t)
            for o in self.step(t, left):
                yield o, others

    def step_branches(self, n, ts, left):
        for o, others in self.each(ts, left):
            if _active(o):
                yield "branches", n, _sorted([*others, o])
            elif o == DONE and others:
                yield "branches", n, _sorted(others)
            else:
                yield o

    def step_runs(self, n, coming, ts, left):
        block = self.things[n]
        if block.timeout is not None:
            yield DONE
        for o, others in self.each(ts, left):
            if _active(o):
                yield "runs", n, coming, _sorted([*others, o])
            elif o != DONE:
                yield o
            else:
                if coming:
                    yield "runs", n, coming - 1, (("new", self.number(block.sequence)),)
                elif others:
                    yield "runs", n, 0, _sorted(others)
                if not (coming or others) or block.at_least is not None or block.fraction is not None:
                    yield DONE

    def step_turn(self, n, t, left):
        for o in self.step(t, left):
            if _active(o):
                yield "turn", n, o
            else:
                yield o
                if o == DONE and self.things[n].max_iterations > 1:
                    yield from self.start(self.things[n])

    def step_wait(self, n, left):
        a = self.things[n]
        return self.run(a) if all(left[p] > 0 for p in self.needs(a)) else []

    def step_hold(self, n, t, left):
        a = self.things[n]
        return [*self.ended(a, self.step(t, left)), *self.time_out(a)]

    def step_do(self, n, key, t, left): return self.handled(self.things[n], key, self.step(t, left))


def _blocks(nodes: List[M.Node]) -> Iterable[M.Node]:
    for n in nodes:
        yield n
        for inner in M.children(n):
            yield from _blocks(inner)


def _inside(t) -> Tuple: return t[-1] if t[0] in ("branches", "runs") else (t[-1],) if t[0] in ("in", "turn", "hold", "do") else ()


def _sorted(ts: list) -> Tuple:
    """Which of two equal runs is further on makes no difference."""
    return tuple(sorted(ts, key=repr))
