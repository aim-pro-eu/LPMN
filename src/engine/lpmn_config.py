"""The engine configuration and the deployment rules of a model (docs/lpmn-api.md §7, §8).

The configuration belongs to the operator and says what each adapter may do. The rules are saved with
a model version and say where its work goes. They cannot grant a permission: `adapters` is no key of them.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Dict, List, Optional, Tuple

from lpmn_engine import CourseApi, ModelError
from lpmn_engine import model as M
from lpmn_engine.expr import EvalError, parse_duration

HOLD_EARLY = "10min"
LONGEST = timedelta(days=3650)
KINDS = ("PERFORM", "AGENT", "SERVICE", "GENERATE", "CHOOSE")


class ConfigError(ValueError):
    """`problems` has everything that is wrong."""

    def __init__(self, what: str, problems: List[str]):
        super().__init__(f"{what}: " + "; ".join(problems))
        self.problems = problems


class _Reading:
    def __init__(self, what: str, text: str):
        self.what, self.problems = what, []
        try:
            self.raw = M.load_yaml(text)
        except ModelError as e:
            raise ConfigError(what, [str(i) for i in e.issues]) from e

    def mapping(self, value, where, keys=None) -> dict:
        if value is None:
            return {}
        if not isinstance(value, dict):
            self.problems.append(f"{where} is not a mapping")
            return {}
        self.problems += [f"{where}: unknown key {k}" for k in value if keys and k not in keys]
        return value

    def duration(self, value, default, where) -> timedelta:
        try:
            found = parse_duration(default if value is None else value)
            if found <= LONGEST:
                return found
        except (EvalError, ValueError, TypeError, AttributeError, OverflowError):
            pass
        self.problems.append(f"{where}: {value!r} is not a duration of at most {LONGEST.days} days")
        return timedelta(0)

    def done(self):
        if self.problems:
            raise ConfigError(self.what, self.problems)


class EngineConfig:
    """Which adapters exist, and what each may do."""

    def __init__(self, text: str):
        r = _Reading("engine configuration", text)
        raw = r.mapping(r.raw, "the file", ("adapters",))
        self.adapters: Dict[str, dict] = {}
        for name, a in r.mapping(raw.get("adapters"), "adapters").items():
            a = r.mapping(a, name, ("authors", "manages", "observes", "grace"))
            observes = a.get("observes") or []
            if not isinstance(name, str) or not name or "/" in name:
                r.problems.append(f"{name!r} is not a name for an adapter")
            if not isinstance(observes, list) or not all(o in ("facts", "trace") for o in observes):
                r.problems.append(f"{name}.observes is a list of `facts` and `trace`")
                observes = []
            for key in ("authors", "manages"):
                if not isinstance(a.get(key, False), bool):
                    r.problems.append(f"{name}.{key} is true or false")
            self.adapters[name] = {"authors": a.get("authors", False), "manages": a.get("manages", False),
                                   "observes": set(observes), "grace": r.duration(a.get("grace"), "0s", f"{name}.grace")}
        if not self.adapters and not r.problems:
            r.problems.append("there are no adapters, so nobody could use the engine")
        r.done()


class DeploymentRules:
    """Where the work of a model goes, checked against the model and the adapters that exist."""

    def __init__(self, model: M.Model, text: str, config: EngineConfig, running: bool = False):
        """`running`: the rules were checked when they were saved. The adapters may have changed since: see `missing`."""
        r = _Reading("deployment rules", text)
        raw = r.mapping(r.raw, "the text", ("course", "routes", "completion", "agents"))
        self.process = raw.get("course")
        if not _among(self.process, model.processes):
            r.problems.append(f"course: {self.process!r} is not a process of the model")
        self.completion = raw.get("completion")
        try:
            CourseApi(model, "", completion=self.completion)                     # the engine checks its own policy
        except ValueError as e:
            r.problems.append(str(e))
        self.agents: Dict[str, int] = r.mapping(raw.get("agents"), "agents")
        for name, limit in self.agents.items():
            if name not in model.agents:
                r.problems.append(f"agents: {name} is not an agent profile of the model")
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                r.problems.append(f"agents: the limit of {name} is an integer of at least 1, not {limit!r}")

        nodes = [n for p in model.processes.values() for n in _nodes(p.sequence)]
        names = {n.name for n in nodes}
        self.routes: List[dict] = []
        routes = raw.get("routes") or []
        if not isinstance(routes, list):
            r.problems.append("routes is a list")
            routes = []
        for n, route in enumerate(routes, 1):
            route = r.mapping(route, f"route {n}", ("kind", "activity", "service", "to", "holdEarly"))
            if not _among(route.get("to"), config.adapters):
                r.problems.append(f"route {n}: unknown adapter {route.get('to')!r}")
            for key, known in (("kind", KINDS), ("activity", names), ("service", model.services)):
                if key in route and not _among(route[key], known):
                    r.problems.append(f"route {n}: unknown {key} {route[key]!r}")
            self.routes.append({**route, "hold": r.duration(route.get("holdEarly"), HOLD_EARLY, f"route {n}.holdEarly")})

        # the work the model can open; what a generated fragment adds has names nobody knows yet
        work = {(k, n.name, s) for n in nodes for k, s in [_kind(n)] if k}
        if any(k == "GENERATE" for k, _, _ in work):
            work |= {("PERFORM", None, None), ("CHOOSE", None, None), ("GENERATE", None, None), *(("SERVICE", None, s) for s in model.services)}
            work |= {("AGENT", None, None)} if model.agents else set()
        for kind, activity, service in sorted(work, key=str):
            if not self.route(kind, activity, service):
                r.problems.append(f"no route for {kind} {activity or 'work of generated fragments'}"
                                  + (f" ({service})" if service else ""))
        self.missing = sorted({str(route.get("to")) for route in self.routes} - set(config.adapters))
        if not running:
            r.done()

    def route(self, kind: str, activity: Optional[str], service: Optional[str]) -> Optional[dict]:
        """The first route that fits."""
        have = {"kind": kind, "activity": activity, "service": service}
        return next((r for r in self.routes if all(r[k] == have[k] for k in have if k in r)), None)

    def longest_hold(self, adapter: str) -> timedelta:
        return max((r["hold"] for r in self.routes if r["to"] == adapter), default=parse_duration(HOLD_EARLY))


def _among(value, names) -> bool:
    """The value comes from a file, so it may be no name at all."""
    return isinstance(value, str) and value in names


def _nodes(sequence):
    """Every activity and choice, at any depth."""
    yield from M.activities(sequence)
    yield from _choices(sequence)


def _choices(sequence):
    for n in sequence:
        if isinstance(n, M.Choice):
            yield n
        for inner in M.children(n):
            yield from _choices(inner)


def _kind(n) -> Tuple[Optional[str], Optional[str]]:
    if isinstance(n, M.Choice):
        return "CHOOSE", None
    if n.calls:
        return None, None
    if n.adaptive:
        return "GENERATE", None
    if n.invokes:
        return "SERVICE", n.invokes
    return ("PERFORM" if n.performers else "AGENT"), None
