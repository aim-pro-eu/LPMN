"""Types of LPMN (metamodel §11) and the static type of an expression (expressions §3 to §5).

Inference is one pass over the expression tree, from the leaves up. The expected type of a slot is
passed down, because a constant such as ONLINE_ASYNC has a type only where one is expected.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional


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


# the literals of each enumeration of the metamodel; `Role` is open (expressions §2)
ENUMERATIONS = {
    "EActivityType": ("LECTURE", "STUDY", "EXERCISE", "ASSESSMENT", "DISCUSSION", "FEEDBACK", "APPROVAL",
                      "GROUP_FORMATION"),
    "EModality": ("IN_PERSON", "ONLINE_SYNC", "ONLINE_ASYNC"),
    "EConcurrency": ("PARALLEL", "SEQUENTIAL"),
    "EExhausted": ("FAIL", "SKIP", "PROCEED"),
    "EBloomLevel": ("REMEMBER", "UNDERSTAND", "APPLY", "ANALYZE", "EVALUATE", "CREATE"),
    "EEffectOperator": ("SET", "ADD"),
    "EResourceType": ("DOCUMENT", "SLIDES", "VIDEO", "DATASET", "INTERACTIVE", "LINK", "TOOL"),
    "EPhysicalResourceType": ("ROOM", "LAB", "DEVICE", "OTHER"),
}
PRIMITIVES = ("Bool", "Int", "Real", "String", "Duration", "Timestamp")
ELEMENTS = ("Competence", "Goal", "Strategy", "Activity", "FlowNode", "Resource", "Service", "AgentProfile",
            "Prerequisite")
BUILT_IN_TYPES = {*PRIMITIVES, *ENUMERATIONS, *ELEMENTS, "Role", "Human", "Group", "Artifact"}

BOOL, INT, REAL, STRING, DURATION, TIMESTAMP = map(Type, PRIMITIVES)
PEOPLE = Type("Human", True)
NULL = Type("null", optional=True)
NOTHING = Type("nothing", True)               # the element type of `[]`
MASTERY = Type("Mastery")                     # `h.mastery`, every competence
NUMBERS = ("Int", "Real")
ORDERED = (*NUMBERS, "Duration", "Timestamp")

PARAMETERS = {"people": ("Role",), "reached": ("Goal",), "completed": ("Activity",), "goals": ("Prerequisite",),
              "size": (None,), "round": ("Real",), "min": ("Real", "Real"), "max": ("Real", "Real"),
              "now": (), "elapsed": ("Activity",)}


@dataclass(frozen=True)
class Scope:
    """What an expression may refer to where it stands (expressions §4)."""
    roots: frozenset = frozenset()
    process: Any = None                       # the enclosing Process, if `process` is a root
    variables: Dict[str, Type] = field(default_factory=dict)
    output: Optional[Dict[str, Any]] = None   # the fields of `$output`, where it is available

    def bind(self, name: str, type_: Optional[Type]) -> "Scope":
        return replace(self, variables={**self.variables, name: type_})


class Typing:
    """Infers types in one model. `kinds` gives the kind of each element that `@` may name."""

    def __init__(self, model, kinds: Dict[str, str]):
        self.model, self.kinds = model, kinds
        self.problems: List[str] = []

    def check(self, tree, scope: Scope, want: Optional[Type] = None) -> List[str]:
        """Every problem of an expression in a slot that expects `want`."""
        self.problems = []
        self.expect(tree, scope, want)
        return self.problems

    def infer(self, tree, scope: Scope) -> Optional[Type]:
        """The type of an expression, or None if it has none. Problems are not reported."""
        self.problems = []
        return self._type(tree, scope)

    # -- what fits where

    def expect(self, tree, scope, want: Optional[Type]) -> Optional[Type]:
        found = self._type(tree, scope, want)
        if want is not None and found is not None and not self.fits(found, want):
            self.problems.append(f"expected {want}, found {'null' if found == NULL else found}")
            return None
        return found

    def fits(self, found: Type, want: Type) -> bool:
        """Promotions of metamodel §11. A value that may be null fits: null is handled when the
        expression is evaluated (expressions §6). Only the literal `null` is certain to be wrong."""
        if found == NULL:
            return want.optional or want.is_set or want == BOOL
        if found.is_set and not want.is_set:
            return False
        return found.base == "nothing" or self._promotes(found.base, want.base)

    def _promotes(self, base: str, to: str) -> bool:
        return (base == to or (base == "Int" and to == "Real") or (base == "Activity" and to == "FlowNode")
                or (to == "Artifact" and base in self.model.artifact_types))

    def literals(self, base: str):
        return self.model.roles if base == "Role" else ENUMERATIONS.get(base)

    def _join(self, types: List[Type]) -> Optional[str]:
        """The common element type of the parts of a set literal."""
        bases = list(dict.fromkeys(t.base for t in types if t.base not in ("null", "nothing")))
        if not bases:
            return "nothing"
        for candidate in (*bases, "Artifact"):
            if all(self._promotes(b, candidate) for b in bases):
                return candidate
        self.problems.append(f"a set cannot hold both {bases[0]} and {bases[1]}")
        return None

    # -- inference

    def _type(self, tree, scope: Scope, want: Optional[Type] = None) -> Optional[Type]:
        return getattr(self, "_t_" + tree[0])(tree, scope, want)

    def _wrong(self, message) -> None:
        self.problems.append(message)

    def _t_lit(self, tree, scope, want):
        v = tree[1]
        if v is None:
            return NULL
        return {bool: BOOL, int: INT, float: REAL, str: STRING}.get(type(v), DURATION)

    def _t_const(self, tree, scope, want):
        name = tree[1]
        if want is None:
            return self._wrong(f"`{name}` is a constant, but no enumeration is expected here")
        literals = self.literals(want.base)
        if literals is None:
            return self._wrong(f"expected {want}, found the constant `{name}`"
                               + (f'; a text is written "{name}"' if want.base == "String" else ""))
        if name not in literals:
            return self._wrong(f"`{name}` is not a {want.base}: {', '.join(literals)}")
        return Type(want.base)

    def _t_ref(self, tree, scope, want):
        kind = self.kinds.get(tree[1])
        if kind is None:
            return self._wrong(f"@{tree[1]} is not an element of the model")
        if kind not in ELEMENTS:
            return self._wrong(f"@{tree[1]} is a {kind.lower()}, which an expression cannot refer to with @")
        return Type(kind)

    def _t_root(self, tree, scope, want):
        root = tree[1]
        if root not in scope.roots:
            return self._wrong(f"`{root}` is not available here")
        return Type({"member": "Human", "group": "Group"}.get(root, root))

    def _t_bound(self, tree, scope, want):
        if tree[1] not in scope.variables:
            return self._wrong(f"unknown name `{tree[1]}`")
        return scope.variables[tree[1]]

    def _t_var(self, tree, scope, want):
        if tree[1] == "output" and scope.output is not None:
            return Type("output")
        if "$" + tree[1] not in scope.variables:
            return self._wrong(f"`${tree[1]}` is not available here")
        return scope.variables["$" + tree[1]]

    def _t_set(self, tree, scope, want):
        element = want and Type(want.base)
        types = [self._type(t, scope, element) for t in tree[1]]
        if None in types:
            return None
        base = self._join(types)
        return base and Type(base, True)

    def _t_not(self, tree, scope, want):
        for part in tree[1:]:
            self.expect(part, scope, BOOL)
        return BOOL

    _t_and = _t_or = _t_not

    def _t_cmp(self, tree, scope, want):
        op, left, right = tree[1:]
        if left[0] == "const" or (left[0] == "set" and right[0] != "const" and op != "in"):
            b = self._type(right, scope)
            a = self._type(left, scope, b and Type(b.base, b.is_set and op != "in"))
        else:
            a = self._type(left, scope)
            b = self._type(right, scope, a and Type(a.base, a.is_set or op == "in"))
        if a is None or b is None:
            return BOOL
        if op == "in":
            if a.is_set or not self._comparable(a, b):
                self._wrong(f"`in` cannot look for {a} in {b}")
        elif op in ("==", "!="):
            if NULL not in (a, b) and (a.is_set != b.is_set or not self._comparable(a, b)):
                self._wrong(f"`{op}` cannot compare {a} and {b}")
        elif NULL not in (a, b):
            numbers = a.base in NUMBERS and b.base in NUMBERS
            if a.is_set or b.is_set or not (numbers or (a.base == b.base and a.base in ORDERED)):
                self._wrong(f"`{op}` cannot compare {a} and {b}")
        return BOOL

    def _comparable(self, a: Type, b: Type) -> bool:
        return ("nothing" in (a.base, b.base) or "null" in (a.base, b.base)
                or self._promotes(a.base, b.base) or self._promotes(b.base, a.base))

    def _t_arith(self, tree, scope, want):
        op, a, b = tree[1], self._type(tree[2], scope), self._type(tree[3], scope)
        if a is None or b is None:
            return None
        if NULL in (a, b):
            return NULL
        maybe = a.optional or b.optional
        if not a.is_set and not b.is_set:
            if a.base in NUMBERS and b.base in NUMBERS:
                whole = op != "/" and a.base == b.base == "Int"
                return Type("Int" if whole else "Real", optional=maybe)
            if op in "+-" and b.base == "Duration" and a.base in ("Duration", "Timestamp"):
                return Type(a.base, optional=maybe)
            if op in "*/" and a.base == "Duration" and b.base in NUMBERS:
                return Type("Duration", optional=maybe)
        return self._wrong(f"`{op}` cannot combine {a} and {b}")

    def _bind(self, tree, scope):
        """The type of a binder's set, and the scope of its body, where the variable is one element."""
        over = self._type(tree[3], scope)
        known = over and over.base not in ("nothing", "null")
        return over, scope.bind(tree[2], Type(over.base) if known else None)

    def _t_pred(self, tree, scope, want):
        over, inner = self._bind(tree, scope)
        self.expect(tree[4], inner, BOOL)
        if tree[1] == "filter":
            return over and Type("nothing" if over == NULL else over.base, True)
        return INT if tree[1] == "count" else BOOL

    def _t_value(self, tree, scope, want):
        _, inner = self._bind(tree, scope)
        if tree[1] == "avg":
            self.expect(tree[4], inner, Type("Real", optional=True))
            return Type("Real", optional=True)
        body = self._type(tree[4], inner, want and Type(want.base))
        return body and Type("nothing" if body == NULL else body.base, True)

    def _t_call(self, tree, scope, want):
        name, arguments = tree[1], tree[2]
        if name not in PARAMETERS:
            return self._wrong(f"unknown function `{name}`")
        parameters = PARAMETERS[name]
        if len(parameters) != len(arguments):
            return self._wrong(f"`{name}` takes {len(parameters)} argument(s)")
        if name in ("reached", "completed") and "member" not in scope.roots:
            self._wrong(f"`{name}` needs `member`, which is not available here")
        optional = name in ("round", "min", "max")
        types = [self.expect(a, scope, p and Type(p, name == "goals", optional)) for a, p in zip(arguments, parameters)]
        if name in ("min", "max", "round"):                                   # null only if every argument is
            whole = name == "round" or all(t and t.base in ("Int", "null") for t in types)
            return Type("Int" if whole else "Real", optional=all(t is not None and t.optional for t in types))
        return {"people": PEOPLE, "reached": BOOL, "completed": BOOL, "goals": Type("Goal", True), "size": INT,
                "now": TIMESTAMP, "elapsed": Type("Duration", optional=True)}[name]

    def _t_nav(self, tree, scope, want):
        _, base, attribute, key = tree
        owner = self._type(base, scope)
        if owner is None:
            return None
        if owner == NULL:
            return NULL
        if key is not None and self.kinds.get(key) != "Competence":
            return self._wrong(f"@{key} is not a competence of the model" if key in self.kinds
                               else f"@{key} is not an element of the model")
        if owner.is_set:
            return self._wrong(f"`.{attribute}` is on one {owner.base}, not on a set: use `collect`")
        found = self.attributes(owner.base, scope).get(attribute)
        if found is None:
            shown = {"root": base[1], "var": "$" + str(base[1])}.get(base[0], owner.base)
            return self._wrong(f"`{shown}` has no attribute `{attribute}`")
        if attribute == "mastery" and owner.base == "Human":
            found = REAL if key else MASTERY
        return replace(found, optional=found.optional or owner.optional)

    def attributes(self, base: str, scope: Scope) -> Dict[str, Type]:
        """What can follow a dot (expressions §4)."""
        m = self.model
        declared = lambda fields: {k: f.type for k, f in fields.items()}
        if base == "Human":
            return {**declared(m.state["member"]), "mastery": MASTERY, "groups": Type("Group", True)}
        if base == "Group":
            return {**declared(m.state["group"]), "members": PEOPLE}
        if base == "course":
            return declared(m.state["course"])
        if base == "process" and scope.process is not None:
            return declared({**scope.process.inputs, **scope.process.outputs})
        if base == "output":
            return declared(scope.output)
        if base == "Artifact" or base in m.artifact_types:
            return {**declared(m.artifact_types.get(base, {})), "authors": PEOPLE, "activity": Type("Activity"),
                    "createdAt": TIMESTAMP, "previous": Type(base, optional=True)}
        return {}
