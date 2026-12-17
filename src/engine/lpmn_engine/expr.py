"""LPMN expression language (docs/lpmn-expressions.md): parser, name checks and evaluator.

Expressions are pure and always terminate. `parse` gives a tuple tree, `check` finds names that do
not exist in the model, `evaluate` computes a value in an `Env`.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from fractions import Fraction
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple


class ExprSyntaxError(ValueError):
    """The text is not an expression of the language."""


class EvalError(Exception):
    """The expression cannot be evaluated (runtime §3.9)."""


# ---------------------------------------------------------------------------------------- values

class LSet:
    """An immutable set that keeps insertion order, so that execution is deterministic."""
    __slots__ = ("items",)

    def __init__(self, items: Iterable[Any] = ()):
        self.items = tuple(dict.fromkeys(i for i in items if i is not None))

    @classmethod
    def merge(cls, values: Iterable[Any]) -> "LSet":
        """Sets do not nest: an element that is a set contributes its elements; null is dropped."""
        out: List[Any] = []
        for v in values:
            out.extend(v.items if isinstance(v, LSet) else [v])
        return cls(out)

    def __iter__(self): return iter(self.items)
    def __len__(self): return len(self.items)
    def __contains__(self, x): return x in self.items
    def __eq__(self, o): return isinstance(o, LSet) and frozenset(self.items) == frozenset(o.items)
    def __hash__(self): return hash(frozenset(self.items))
    def __repr__(self): return "[" + ", ".join(map(repr, self.items)) + "]"


class ElementRef:
    """`@name`: a reference to a model element."""
    __slots__ = ("name",)

    def __init__(self, name): self.name = name
    def __eq__(self, o): return isinstance(o, ElementRef) and o.name == self.name
    def __hash__(self): return hash(("@", self.name))
    def __repr__(self): return "@" + self.name


UNITS = {"s": 1, "min": 60, "h": 3600, "d": 86400, "w": 604800}
DURATION_RE = re.compile(r"(\d+(?:\.\d+)?)(s|min|h|d|w)")


def parse_duration(text: str) -> timedelta:
    m = DURATION_RE.fullmatch(str(text).strip())
    if not m:
        raise ExprSyntaxError(f"{text!r} is not a duration such as 45min or 7d")
    return timedelta(microseconds=int(Fraction(m.group(1)) * UNITS[m.group(2)] * 1_000_000))


# ---------------------------------------------------------------------------------------- parser

TOKEN_RE = re.compile(r"""
    (?P<ws>\s+)
  | (?P<dur>\d+(?:\.\d+)?(?:min|s|h|d|w)(?![A-Za-z0-9_]))
  | (?P<num>\d+(?:\.\d+)?(?![A-Za-z0-9_]))
  | (?P<str>"(?:[^"\\]|\\["\\nt])*")
  | (?P<ref>@[A-Za-z_][A-Za-z0-9_]*)
  | (?P<var>\$[a-z_][A-Za-z0-9_]*)
  | (?P<const>[A-Z][A-Z0-9_]*(?![A-Za-z0-9_]))
  | (?P<ident>[a-z_][A-Za-z0-9_]*)
  | (?P<op>==|!=|<=|>=|\+=|[-+*/<>=().,\[\]])
""", re.X)

ROOTS = ("member", "group", "course", "process")
PREDICATES = ("all", "any", "count", "filter")
VALUES = ("collect", "avg")
RESERVED = set("and or not in where for true false null".split()) | set(ROOTS + PREDICATES + VALUES)
FUNCTIONS = {"people": 1, "reached": 1, "completed": 1, "goals": 1, "size": 1, "round": 1,
             "min": 2, "max": 2, "now": 0, "elapsed": 1}
ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "t": "\t"}


class _Parser:
    def __init__(self, text: str):
        self.text, self.i = text, 0
        self.toks: List[Tuple[str, str]] = []
        pos = 0
        while pos < len(text):
            m = TOKEN_RE.match(text, pos)
            if not m:
                raise ExprSyntaxError(f"unexpected {text[pos:pos + 8]!r} in `{text}`")
            pos = m.end()
            if m.lastgroup != "ws":
                self.toks.append((m.lastgroup, m.group()))
        self.toks.append(("end", "end of expression"))

    @property
    def tok(self): return self.toks[self.i]

    def at(self, *texts): return self.tok[0] in ("op", "ident") and self.tok[1] in texts

    def take(self):
        t = self.tok
        self.i += 1
        return t

    def expect(self, text):
        if not self.at(text):
            raise ExprSyntaxError(f"expected `{text}` but found {self.tok[1]!r} in `{self.text}`")
        self.i += 1

    def name(self):
        kind, text = self.take()
        if kind != "ident" or text in RESERVED:
            raise ExprSyntaxError(f"expected a name but found {text!r} in `{self.text}`")
        return text

    def whole(self, rule: Callable):
        tree = rule()
        if self.tok[0] != "end":
            raise ExprSyntaxError(f"unexpected {self.tok[1]!r} in `{self.text}`")
        return tree

    def expression(self):
        left = self.conj()
        while self.at("or"):
            self.take()
            left = ("or", left, self.conj())
        return left

    def conj(self):
        left = self.neg()
        while self.at("and"):
            self.take()
            left = ("and", left, self.neg())
        return left

    def neg(self):
        if self.at("not"):
            self.take()
            return ("not", self.neg())
        left = self.additive()
        if self.at("==", "!=", "<", "<=", ">", ">=", "in"):
            op = self.take()[1]
            left = ("cmp", op, left, self.additive())
            if self.at("==", "!=", "<", "<=", ">", ">=", "in"):
                raise ExprSyntaxError(f"comparisons do not chain in `{self.text}`")
        return left

    def additive(self):
        left = self.term()
        while self.at("+", "-"):
            left = ("arith", self.take()[1], left, self.term())
        return left

    def term(self):
        left = self.postfix()
        while self.at("*", "/"):
            left = ("arith", self.take()[1], left, self.postfix())
        return left

    def postfix(self):
        left = self.primary()
        while self.at("."):
            self.take()
            attr = self.name()
            key = None
            if self.at("["):
                if attr != "mastery":
                    raise ExprSyntaxError(f"`[ ]` is allowed only after .mastery in `{self.text}`")
                self.take()
                key = self.ref()
                self.expect("]")
            left = ("nav", left, attr, key)
        return left

    def ref(self):
        kind, text = self.take()
        if kind != "ref":
            raise ExprSyntaxError(f"expected @name but found {text!r} in `{self.text}`")
        return text[1:]

    def primary(self):
        kind, text = self.take()
        if kind == "num":
            return ("lit", float(text) if "." in text else int(text))
        if kind == "dur":
            return ("lit", parse_duration(text))
        if kind == "str":
            return ("lit", re.sub(r"\\(.)", lambda m: ESCAPES[m.group(1)], text[1:-1]))
        if kind == "ref":
            return ("ref", text[1:])
        if kind == "var":
            return ("var", text[1:])
        if kind == "const":
            return ("const", text)
        if kind == "op" and text == "(":
            inner = self.expression()
            self.expect(")")
            return inner
        if kind == "op" and text == "[":
            return ("set", self.items("]"))
        if kind == "ident":
            if text in ("true", "false", "null"):
                return ("lit", {"true": True, "false": False, "null": None}[text])
            if text in ROOTS:
                return ("root", text)
            if text in PREDICATES:
                self.expect("(")
                x = self.name()
                self.expect("in")
                over = self.additive()
                self.expect("where")
                body = self.expression()
                self.expect(")")
                return ("pred", text, x, over, body)
            if text in VALUES:
                self.expect("(")
                body = self.expression()
                self.expect("for")
                x = self.name()
                self.expect("in")
                over = self.additive()
                self.expect(")")
                return ("value", text, x, over, body)
            if text not in RESERVED:
                if self.at("("):
                    self.take()
                    return ("call", text, self.items(")"))
                return ("bound", text)
        raise ExprSyntaxError(f"unexpected {text!r} in `{self.text}`")

    def items(self, close):
        out = []
        while not self.at(close):
            if out:
                self.expect(",")
            out.append(self.expression())
        self.expect(close)
        return tuple(out)

    def path(self):
        tree = self.postfix()
        if tree[0] != "nav" or tree[1][0] != "root":
            raise ExprSyntaxError(f"`{self.text}` does not start with a state path")
        return (tree[1][1], tree[2], tree[3])

    def effect(self):
        target = self.path()
        op = self.take()[1]
        if op not in ("=", "+="):
            raise ExprSyntaxError(f"expected `=` or `+=` but found {op!r} in `{self.text}`")
        return (target, "SET" if op == "=" else "ADD", self.expression())


def parse(source: Any):
    """Parse an expression slot. A YAML list is a set literal (notation §9.5)."""
    if isinstance(source, (list, tuple)):
        return ("set", tuple(parse(s) for s in source))
    if source is None or isinstance(source, (bool, int, float)):
        return ("lit", source)
    p = _Parser(str(source))
    return p.whole(p.expression)


def parse_effect(text: str):
    """Parse an effect line into (target path, SET | ADD, value)."""
    p = _Parser(str(text))
    return p.whole(p.effect)


def parse_path(text: str):
    p = _Parser(str(text))
    return p.whole(p.path)


def walk(tree):
    yield tree
    for part in tree[1:]:
        if isinstance(part, tuple) and part:
            if isinstance(part[0], str):
                yield from walk(part)
            else:
                for p in part:
                    if isinstance(p, tuple):
                        yield from walk(p)


def outputs_read(tree) -> set:
    """The names of the outputs an expression reads as $output.<name>."""
    return {t[2] for t in walk(tree) if t[0] == "nav" and t[1] == ("var", "output")}


def check(tree, names: "Names", bound: frozenset = frozenset()) -> List[str]:
    """Name errors: unknown elements, variables, functions and directly addressed attributes."""
    kind, out = tree[0], []
    if kind == "ref" and tree[1] not in names.elements:
        out.append(f"@{tree[1]} is not an element of the model")
    elif kind == "bound" and tree[1] not in bound:
        out.append(f"unknown name `{tree[1]}`")
    elif kind == "root" and tree[1] not in names.roots:
        out.append(f"`{tree[1]}` is not available here")
    elif kind == "var" and tree[1] not in names.variables:
        out.append(f"`${tree[1]}` is not available here")
    elif kind == "call":
        if tree[1] not in FUNCTIONS:
            out.append(f"unknown function `{tree[1]}`")
        elif FUNCTIONS[tree[1]] != len(tree[2]):
            out.append(f"`{tree[1]}` takes {FUNCTIONS[tree[1]]} argument(s)")
        if tree[1] == "reached" and "member" not in names.roots:
            out.append("`reached` needs `member`, which is not available here")
        for a in tree[2]:
            out += check(a, names, bound)
    elif kind == "set":
        for a in tree[1]:
            out += check(a, names, bound)
    elif kind in ("pred", "value"):
        out += check(tree[3], names, bound) + check(tree[4], names, bound | {tree[2]})
    elif kind == "nav":
        owner = tree[1][1] if tree[1][0] in ("root", "var") else None
        known = names.attributes.get(owner)
        if known is not None and tree[2] not in known:
            out.append(f"`{owner}` has no attribute `{tree[2]}`")
        if tree[3] is not None and tree[3] not in names.elements:
            out.append(f"@{tree[3]} is not an element of the model")
        out += check(tree[1], names, bound)
    elif kind in ("and", "or", "not"):
        for a in tree[1:]:
            out += check(a, names, bound)
    elif kind in ("cmp", "arith"):
        out += check(tree[2], names, bound) + check(tree[3], names, bound)
    return out


class Names:
    """What an expression slot may refer to."""

    def __init__(self, elements, roots, variables, attributes):
        self.elements, self.roots = elements, roots
        self.variables, self.attributes = variables, attributes


# ------------------------------------------------------------------------------------- evaluator

class Env:
    """Where an expression is evaluated. `host` gives the functions and navigation that need state."""

    def __init__(self, host, process=None, member=None, group=None, variables: Optional[Dict] = None):
        self.host, self.process, self.member, self.group = host, process, member, group
        self.variables = variables or {}
        self.bound: Dict[str, Any] = {}

    def bind(self, name, value):
        e = Env(self.host, self.process, self.member, self.group, self.variables)
        e.bound = {**self.bound, name: value}
        return e


def as_set(v) -> LSet:
    """T is promoted to Set<T> where a set is expected; null is the empty set."""
    return v if isinstance(v, LSet) else LSet(() if v is None else (v,))


def is_number(v): return isinstance(v, (int, float)) and not isinstance(v, bool)


def _ordered(a, b):
    return (is_number(a) and is_number(b)) or any(
        isinstance(a, t) and isinstance(b, t) for t in (timedelta, datetime))


def _truth(v):
    """null counts as false, also as an operand of and/or/not (see README, finding 1)."""
    if v is None:
        return False
    if not isinstance(v, bool):
        raise EvalError(f"expected a Bool but found {v!r}")
    return v


def _arith(op, a, b):
    if a is None or b is None:
        return None
    num = is_number(a) and is_number(b)
    dur_a, dur_b = isinstance(a, timedelta), isinstance(b, timedelta)
    if op in "+-" and (num or (dur_a and dur_b) or (isinstance(a, datetime) and dur_b)):
        return a + b if op == "+" else a - b
    if op == "*" and (num or (dur_a and is_number(b))):
        return a * b
    if op == "/" and (num or (dur_a and is_number(b))):
        if b == 0:
            raise EvalError("division by zero")
        return a / b
    raise EvalError(f"`{op}` cannot combine {a!r} and {b!r}")


def _compare(op, a, b):
    if op in ("==", "!="):
        return (a == b) == (op == "==")
    if a is None or b is None:
        return False
    if op == "in":
        return a in as_set(b)
    if not _ordered(a, b):
        raise EvalError(f"`{op}` cannot compare {a!r} and {b!r}")
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


def evaluate(tree, env: Env) -> Any:
    kind = tree[0]
    if kind == "lit":
        return tree[1]
    if kind == "const":
        return tree[1]
    if kind == "ref":
        return ElementRef(tree[1])
    if kind == "root":
        if tree[1] == "course":
            return env.host.course
        value = getattr(env, tree[1])
        if value is None:
            raise EvalError(f"`{tree[1]}` is not available here")
        return value
    if kind == "bound":
        return env.bound[tree[1]]
    if kind == "var":
        if tree[1] not in env.variables:
            raise EvalError(f"`${tree[1]}` is not available here")
        return env.variables[tree[1]]
    if kind == "nav":
        base = evaluate(tree[1], env)
        return None if base is None else env.host.navigate(base, tree[2], tree[3])
    if kind == "not":
        return not _truth(evaluate(tree[1], env))
    if kind == "and":
        return _truth(evaluate(tree[1], env)) and _truth(evaluate(tree[2], env))
    if kind == "or":
        return _truth(evaluate(tree[1], env)) or _truth(evaluate(tree[2], env))
    if kind == "cmp":
        return _compare(tree[1], evaluate(tree[2], env), evaluate(tree[3], env))
    if kind == "arith":
        return _arith(tree[1], evaluate(tree[2], env), evaluate(tree[3], env))
    if kind == "set":
        return LSet.merge(evaluate(t, env) for t in tree[1])
    if kind == "pred":
        hits = [x for x in as_set(evaluate(tree[3], env))
                if _truth(evaluate(tree[4], env.bind(tree[2], x)))] if tree[1] in ("count", "filter") else None
        if tree[1] == "count":
            return len(hits)
        if tree[1] == "filter":
            return LSet(hits)
        tests = (_truth(evaluate(tree[4], env.bind(tree[2], x))) for x in as_set(evaluate(tree[3], env)))
        return all(tests) if tree[1] == "all" else any(tests)
    if kind == "value":
        values = [evaluate(tree[4], env.bind(tree[2], x)) for x in as_set(evaluate(tree[3], env))]
        if tree[1] == "collect":
            return LSet.merge(values)
        values = [v for v in values if v is not None]
        if not all(is_number(v) for v in values):
            raise EvalError("avg needs numbers")
        return sum(values) / len(values) if values else None
    if kind == "call":
        return _call(tree[1], [evaluate(a, env) for a in tree[2]], env)
    raise AssertionError(kind)


def _call(name, args, env):
    if name == "size":
        return None if args[0] is None else len(as_set(args[0]))
    if name == "round":
        if args[0] is None:
            return None
        if not is_number(args[0]):
            raise EvalError("round needs a number")
        return round(args[0])
    if name in ("min", "max"):
        given = [a for a in args if a is not None]
        if not all(is_number(a) for a in given):
            raise EvalError(f"{name} needs numbers")
        return (min if name == "min" else max)(given) if given else None
    return getattr(env.host, "fn_" + name)(env, *args)


def evaluate_condition(tree, env) -> bool:
    return _truth(evaluate(tree, env))
