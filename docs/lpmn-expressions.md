# LPMN Expression Language (draft 5)

The expression language of LPMN: the conditions, bindings, values and effects written inside a model. A small language, **pure** (no side effects) and **always terminating**. Expressions become CPN guards; they must be safe for an LLM to generate and statically type-checkable.

**Status:** fifth working draft, Dec 2026. Part of the v5 specification:

| Document | Normative for |
| --- | --- |
| [LPMN Metamodel](lpmn-metamodel.md) | the concepts and the structure of a valid model |
| [LPMN YAML Notation](lpmn-notation.md) | how models are written |
| **LPMN Expression Language** (this document) | the syntax, typing and meaning of expressions and effect lines |
| [LPMN Runtime and Execution Semantics](lpmn-runtime.md) | how models execute |

In the metamodel an expression is an `Expression` (or a `StatePath`) holding its text; each attribute of that type states the type its value must have ([metamodel §3](lpmn-metamodel.md#3-core)). In the YAML notation expressions are plain scalars ([notation §1](lpmn-notation.md#1-conventions)).

---

## Contents

1. [At a glance](#1-at-a-glance)
2. [Grammar (W3C EBNF)](#2-grammar-w3c-ebnf)
3. [Types and operators](#3-types-and-operators)
4. [Roots, navigation and variables](#4-roots-navigation-and-variables)
5. [Functions and binders](#5-functions-and-binders)
6. [Null and errors](#6-null-and-errors)
7. [State paths](#7-state-paths)
8. [Examples by slot](#8-examples-by-slot)

---

## 1. At a glance

| Feature | Examples |
| --- | --- |
| Literals | `0.8`, `3`, `"text"`, `45min`, `1.5h`, `true`, `false`, `null`, `ONLINE_ASYNC`, `OBSERVER`, `[@G1, @G2]` |
| Roots | `member`, `group`, `course`, `process` |
| State | `member.attempts`, `member.mastery[@sql_select]`, `group.choice`, `course.labAvailable`, `process.decision` |
| Variables | `$output.score`, `$attempt`, `$unmet` |
| Model elements | `@sql_select`, `@G1` |
| Navigation | `group.challenger.members`, `member.toolCard.approved`, `c.authors` |
| Arithmetic | `+ - * /` |
| Comparison | `== != < <= > >= in` |
| Logic | `and or not` |
| Functions | `people(R)`, `reached(@g)`, `completed(@a)`, `goals(s)`, `size(s)`, `round(x)`, `min(a, b)`, `max(a, b)`, `now()`, `elapsed(@a)` |
| Predicate binders | `all`, `any`, `count`, `filter`: `count(l in people(LEARNER) where l.lastScore >= 0.8)` |
| Value binders | `collect`, `avg`: `avg(l.lastScore for l in people(LEARNER))`, `collect(g.protocol for g in course.groups)` |
| Sets | `[member.decisionLog, member.feedbackNotes]` (a set literal merges the sets it contains) |
| Effects | `member.lastScore = $output.score`, `course.board += $output.card` |

---

## 2. Grammar (W3C EBNF)

```ebnf
Expression      ::= OrExpr
OrExpr          ::= AndExpr ( 'or' AndExpr )*
AndExpr         ::= NotExpr ( 'and' NotExpr )*
NotExpr         ::= 'not' NotExpr | Comparison
Comparison      ::= Additive ( CompOp Additive )?        /* non-associative: a < b < c is an error */
CompOp          ::= '==' | '!=' | '<' | '<=' | '>' | '>=' | 'in'
Additive        ::= Multiplicative ( ( '+' | '-' ) Multiplicative )*
Multiplicative  ::= Postfix ( ( '*' | '/' ) Postfix )*
Postfix         ::= Primary ( '.' IDENT ( '[' ElementRef ']' )? )*   /* [ ] only after .mastery */

Primary         ::= Literal | Root | Variable | ElementRef
                  | PredicateBinder | ValueBinder | Call | '(' Expression ')'
Root            ::= 'member' | 'group' | 'course' | 'process'
Variable        ::= '$' IDENT
ElementRef      ::= '@' REF_NAME
Call            ::= IDENT '(' ( Expression ( ',' Expression )* )? ')'
PredicateBinder ::= ( 'all' | 'any' | 'count' | 'filter' ) '(' IDENT 'in' Additive 'where' Expression ')'
ValueBinder     ::= ( 'collect' | 'avg' ) '(' Expression 'for' IDENT 'in' Additive ')'

Literal         ::= NUMBER | STRING | DURATION | 'true' | 'false' | 'null'
                  | CONST_NAME                            /* enumeration or role, e.g. ONLINE_ASYNC, OBSERVER */
                  | SetLiteral
SetLiteral      ::= '[' ( Expression ( ',' Expression )* )? ']'

/* Effects (Activity.effects, UpdateStep.effects) */
EffectLine      ::= StatePath ( '=' | '+=' ) Expression
StatePath       ::= Root '.' IDENT ( '[' ElementRef ']' )?

/* Lexical rules (whitespace ignored between tokens) */
NUMBER          ::= [0-9]+ ( '.' [0-9]+ )?
DURATION        ::= NUMBER ( 's' | 'min' | 'h' | 'd' | 'w' )   /* no space: 45min */
STRING          ::= '"' ( [^"\] | '\' ( '"' | '\' | 'n' | 't' ) )* '"'
IDENT           ::= [a-z_] [A-Za-z0-9_]*                  /* excluding reserved words */
CONST_NAME      ::= [A-Z] [A-Z0-9_]*
REF_NAME        ::= [A-Za-z_] [A-Za-z0-9_]*                /* an element's name (metamodel §3) */
```

**Reserved words:** `and or not in where for true false null member group course process all any count filter collect avg`.

- **`@` marks model elements** (competences, goals, strategies, activities and other nodes, services, agent profiles, resources), written by name: `@sql_select`, `@G_justify`. Names are unique in the model, so `@name` needs no qualification. `REF_NAME` is recognised only right after `@`.
- **Constants** (`ONLINE_ASYNC`, `OBSERVER`) are written bare; their enumeration is known from the expected type. Roles are an open enumeration: `TRAINER`, `LEARNER` and the declared roles.
- **`[ ]`** is the only collection literal, and collections are sets. Sets do not nest: an element that is itself a set contributes its elements, so `[course.board, course.cardNotes]` is a union.

**Precedence** (lowest to highest): `or`, `and`, `not`, comparisons, `+ -`, `* /`, `.` and `[ ]`.

---

## 3. Types and operators

The types are those of the [metamodel §11](lpmn-metamodel.md#11-types).

| Operator | Operands |
| --- | --- |
| `+ -` | numbers; `Duration ± Duration`; `Timestamp ± Duration` |
| `* /` | numbers; `Duration * number`, `Duration / number` |
| `< <= > >=` | numbers, `Duration`, `Timestamp` |
| `== !=` | two values of the same type, or a value and `null` |
| `in` | `T` in `Set<T>` |
| `and or not` | `Bool` |

Promotions: `Int → Real`; `T → Set<T>` where a set is expected; every artifact type → `Artifact`. A set literal whose elements have different artifact types has type `Set<Artifact>`.

---

## 4. Roots, navigation and variables

| Root | Type | Available |
| --- | --- | --- |
| `member` | `Human` | in every node inside a `forEach` over people (performers, conditions, `by`, `until`, effects, handlers): the element of the run, whatever role it plays. Not inside a process called from there |
| `group` | `Group` | in every node inside a `forEach` over groups; like `member`, not inside a called process |
| `course` | the course state | everywhere |
| `process` | the inputs (read-only) and outputs of the current process | everywhere inside a process |

| On | Navigation gives |
| --- | --- |
| a `Human` `h` | `h.mastery[@c]` (`Real`, 0.0 if never assessed), `h.mastery` (every competence), the member attributes (`h.lastScore`), `h.groups` (`Set<Group>`: the groups of `course.groups` that `h` is a member of) |
| a `Group` `g` | `g.members` (`Set<Human>`) and the group attributes (`g.choice`, `g.challenger`) |
| an artifact `a` | `a.authors` (`Set<Human>`), `a.activity` (`Activity`), `a.createdAt` (`Timestamp`), `a.previous` (same type, optional), and its type's attributes (`a.approved`) |

| Variable | Type | Available |
| --- | --- | --- |
| `$output.<name>` | the output's type (the activity's, the called or fallback process's, or the service's) | in effects, and in an output's `given`, `previous` and `ensure` |
| `$attempt` | `Int` | in an activity: 1, then one more each time a handler brings the flow back to it in the same run |
| `$unmet` | `Set<Prerequisite>` | in an `onUnmet` handler |

---

## 5. Functions and binders

| Function | Result |
| --- | --- |
| `people(r: Role): Set<Human>` | the people of the current process in role `r` |
| `reached(g: Goal): Bool` | `member` has reached `g` (only where `member` is available; for another person `h`, write `h.mastery[@c] >= ...`) |
| `completed(a: Activity): Bool` | `member` has completed `a` |
| `goals(p: Set<Prerequisite>): Set<Goal>` | the goals linked to the prerequisites |
| `size(s): Int` | number of elements |
| `round(x)`, `min(a, b)`, `max(a, b)` | numbers; `min` and `max` ignore a `null` argument |
| `now(): Timestamp` | the current time |
| `elapsed(a: Activity): Duration \| null` | time since `a` started in this process |

| Binder | Result |
| --- | --- |
| `all(x in S where p)` | `true` if every element satisfies `p` |
| `any(x in S where p)` | `true` if at least one does |
| `count(x in S where p)` | how many do |
| `filter(x in S where p)` | the elements that do |
| `collect(e for x in S)` | the set of the values of `e`; set values are merged and `null` dropped |
| `avg(e for x in S)` | the average of `e`; `null` on an empty set |

---

## 6. Null and errors

- **Purity.** No expression changes state; only effects do. **Termination**: no user-defined functions, no recursion, binders only over finite sets. **Determinism**: except `now()`.
- **Null.** Arithmetic with `null` gives `null`, and so does navigation from `null` (`group.challenger.members` with no challenger). A comparison with `null` is `false`, except `== null` and `!= null`. A condition that evaluates to `null` counts as `false`: `member.lastScore >= 0.8` is simply `false` with no score yet.
- Sets never contain `null`: set literals and `collect` drop it, binders skip it, and `+= null` adds nothing. A `uses` that is `null` is the empty set.
- `and` and `or` evaluate left to right and stop when the result is known.
- An expression that cannot be evaluated (division by zero, a `forEach` or performer binding that is `null`) is a runtime error ([runtime §3.9](lpmn-runtime.md#39-expression-errors)).

---

## 7. State paths

A state path is a location an effect writes, or an adaptive activity passes to its generator (`adaptive.reads`): a root, one attribute, and for `mastery` an optional competence.

- Valid: `member.lastScore`, `member.mastery[@sql_select]`, `member.mastery`, `group.challenger`, `course.groups`, `process.decision`.
- Not state paths: `member.attempts + 1` (not a location), `$output.score` (not state), `member.toolCard.approved` (inside an artifact, which never changes), `group.members` (fixed when the group is formed).
- Not writable, but allowed in `adaptive.reads`: provided attributes and process inputs.

---

## 8. Examples by slot

```text
# Conditions (if, requires, until, ensure)
member.mastery[@sql_tables] >= 0.5 and member.attempts < 3
avg(m.mastery[@sql_select] for m in group.members) >= 0.6
any(m in group.members where m.isMentor) and any(m in group.members where not m.isMentor)
count(l in people(LEARNER) where l.lastScore < 0.6) == 0
course.labAvailable and course.remainingTime > 30min
all(g in [@G1, @G2] where reached(g))
member.decisionLog.decision != "REJECT"

# People (performers, by, authors)
people(TRAINER)
member
group.challenger.members
filter(m in people(LEARNER) where m != member and any(g in member.groups where m in g.members))   # teammates

# forEach
people(LEARNER)
filter(l in people(LEARNER) where l.toolCard != null)
filter(g in course.groups where g.choice != null)

# uses
member.toolCard
collect(m.practiceLog for m in group.members)
[member.decisionLog, member.feedbackNotes]

# Effects
member.lastScore = $output.score
member.attempts = member.attempts + 1
course.board += $output.card
group.rivals = filter(g in course.groups where g != group)

# Wait
now() + 7d
```
