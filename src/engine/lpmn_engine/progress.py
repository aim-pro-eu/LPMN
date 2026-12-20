"""What a dashboard shows of a course besides its state: `progress` and `runs` (docs/lpmn-api.md §2,
*The state of a course*). Both are computed from the state of the engine, which they do not change."""
from __future__ import annotations

from typing import TYPE_CHECKING, Iterator, List, Set, Tuple

from . import model as M
from .engine import ActivityFrame, ChoiceFrame, Frame, ForEachFrame, IfFrame, ProcessFrame, RepeatFrame, SeqFrame, outcome

if TYPE_CHECKING:
    from .engine import Engine

COUNTS = {"COMPLETED": "completed", "TIMED_OUT": "timedOut", "FAILED": "failed", "CANCELLED": "cancelled"}


def listed(model: M.Model, root: M.Process) -> List[Tuple[M.Activity, str, int]]:
    """Every activity of the root process and of the processes it calls, depth-first in the order of the
    text, with its process and depth. A process called by several activities is listed once, under the first.
    Fragments are not in the model, so they are not listed; their adaptive activity is."""
    out: List[Tuple[M.Activity, str, int]] = []
    seen: Set[str] = set()

    def walk(process: M.Process, depth: int):
        seen.add(process.name)
        for a in M.activities(process.sequence):
            out.append((a, process.name, depth))
            if a.calls and a.calls not in seen:                             # no recursion: metamodel §12.2
                walk(model.processes[a.calls], depth + 1)

    walk(root, 0)
    return out


def instances(eng: Engine, activity: str) -> Iterator[str]:
    """How each instance of the activity stands: OPEN, a reason of `work.closed`, or SKIPPED. Ids are
    `activity#n`, and the counter of ids is saved; ended instances are in `closed` (Frame.ended)."""
    for n in range(1, eng._ids[activity] + 1):
        id = f"{activity}#{n}"
        frame = eng.instances.get(id)
        if frame is not None and frame.alive:
            # waiting for people, an agent, a service, a process or resources: open
            yield "OPEN" if frame.instance.state in ("READY", "RUNNING") else outcome(frame.instance)
        elif id in eng.closed:
            yield eng.closed[id]
        # else: ended in a course saved before `closed` kept every instance; it is not counted


def reachable(eng: Engine) -> Set[str]:
    """The activities that can still start, by *Can still start* of api §2. A node before a sequence's
    position cannot: a jump back (runtime §4.10) makes it reachable once it has happened."""
    names: Set[str] = set()
    if eng.status != "RUNNING" or eng.root is None:
        return names                                                        # in an ended course nothing can start

    def everything(nodes: List[M.Node]):
        for a in M.activities(nodes):
            names.add(a.name)
            for called in (a.calls, a.adaptive and a.adaptive.fallback):    # the process it runs (runtime §4.7)
                if called:
                    everything(eng.model.processes[called].sequence)

    def live(f: Frame):
        if isinstance(f, SeqFrame):                                         # positions ≥ i (runtime §3.2)
            everything(f.nodes[f.index + (1 if f.children else 0):])
        elif isinstance(f, (IfFrame, ChoiceFrame)) and not f.children:      # not decided or not chosen yet (runtime §1.4, §3.2)
            for nodes in f.node.branches.values():
                everything(nodes)
        elif isinstance(f, (RepeatFrame, ForEachFrame)):                    # until the block ends (runtime §3.3)
            everything(f.node.sequence)
        for c in f.children:                                                # a branch taken, a parallel branch not ended,
            live(c)                                                         # a run, a called process, a handler's `do`

    live(eng.root)
    return names


def progress(eng: Engine) -> List[dict]:
    """One entry per listed activity: its instances counted, and its status (api §2)."""
    if eng.root is None:
        return []
    can_start, out = reachable(eng), []
    for a, process, depth in listed(eng.model, eng.root.node):
        runs = dict.fromkeys(("started", "open", *COUNTS.values()), 0)
        for state in instances(eng, a.name):
            if state != "SKIPPED":
                runs["started"] += 1
                runs["open" if state == "OPEN" else COUNTS[state]] += 1
        if not runs["started"]:
            status = "NOT_REACHED" if a.name in can_start else "SKIPPED"
        else:
            status = "OPEN" if runs["open"] or a.name in can_start else "COMPLETED"
        out.append({"activity": a.name, "title": a.title or None, "process": process, "depth": depth,
                    "status": status, "runs": runs})
    return out


def runs(eng: Engine) -> List[dict]:
    """The process instances that are running, other than the root, with the activity that runs them. A
    called process has no member of its own: the caller's member and group are given."""
    out: List[dict] = []

    def visit(f: Frame):
        if isinstance(f, ProcessFrame) and f is not eng.root and isinstance(f.parent, ActivityFrame):
            caller = f.parent
            out.append({"process": f.node.name, "calledBy": caller.instance.id, "member": caller.member,
                        "group": caller.group, "inputs": dict(f.inputs), "outputs": dict(f.outputs)})
        for c in f.children:
            visit(c)

    if eng.root is not None:
        visit(eng.root)
    return out
