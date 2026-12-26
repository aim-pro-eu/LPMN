# The inside of the engine

The modules of the Python package `lpmn_engine` below its interface: the engine and its records, expressions, types, and validation. For **contributors**, and for tests that drive the engine with Python objects.

**Status:** reference of [src/engine/lpmn_engine](../src/engine/lpmn_engine/), Dec 2026. It is **not normative**, and what it describes can change without notice. To run courses, read [lpmn-engine-library.md](lpmn-engine-library.md) instead: that is the interface for programs. What the engine must do is defined in [lpmn-runtime.md](lpmn-runtime.md), [lpmn-expressions.md](lpmn-expressions.md) and [lpmn-metamodel.md](lpmn-metamodel.md).

```text
YAML text ──► check_model / load_model ──► Model ──► CourseApi ──► Engine
                                                     JSON in/out   Python objects
```

| Module | Content |
| --- | --- |
| [api.py](../src/engine/lpmn_engine/api.py) | `CourseApi`: one course through JSON-shaped messages. **The recommended entry point** |
| [model.py](../src/engine/lpmn_engine/model.py) | reading and checking models; the classes of a model |
| [engine.py](../src/engine/lpmn_engine/engine.py) | `Engine`: executes one course; the completion policy |
| [state.py](../src/engine/lpmn_engine/state.py) | runtime records, `Refused`, the typing of values that enter |
| [expr.py](../src/engine/lpmn_engine/expr.py) | the parser and evaluator of expressions |
| [types.py](../src/engine/lpmn_engine/types.py) | types, and the static type of an expression |
| [validate.py](../src/engine/lpmn_engine/validate.py) | the validation rules |
| [soundness.py](../src/engine/lpmn_engine/soundness.py) | whether a generated fragment can always end |
| [snapshot.py](../src/engine/lpmn_engine/snapshot.py) | the state of a course as JSON, and back |
| [progress.py](../src/engine/lpmn_engine/progress.py) | what has run, and what can still start |

The package itself exports `CourseApi`, `Engine`, `ModelError`, `Refused`, `ValidationIssue`, `check_model`, `load_model` and `read_model`. Everything else is imported from its module. Names that start with `_` are internal to a module.

The examples are one program, with the model of [lpmn-engine-library.md §2](lpmn-engine-library.md#2-quick-start). `# →` shows the value of the expression before it, and the tests check it.

```yaml
# course.yaml
model: sqlCourse
competences:
  - { name: sqlSelect, title: "Writing SELECT queries" }
goals:
  - { name: canSelect, competence: sqlSelect, targetLevel: 0.6 }
artifactTypes:
  - name: Query
    attributes: [ { name: rows, type: Int } ]
state:
  member:
    - { name: score, type: Real | null }
services:
  - name: sandbox
    inputs:  [ { name: learners, type: Int } ]
    outputs: [ { name: ready, type: Bool } ]
processes:
  - process: main
    roles: { TRAINER: 1, LEARNER: 1..* }
    sequence:
      - { activity: lecture, type: LECTURE, performers: [TRAINER, LEARNER] }
      - activity: prepare
        type: STUDY
        invokes: sandbox
        with: { learners: size(people(LEARNER)) }
      - forEach: people(LEARNER)
        activity: solve
        type: EXERCISE
        performers: { LEARNER: member }
        timeout: 2d
        outputs: [ { name: query, type: Query } ]
      - forEach: people(LEARNER)
        activity: grade
        type: ASSESSMENT
        performers: { TRAINER: people(TRAINER) }
        outputs: [ { name: points, type: Real } ]
        effects: [ member.score = $output.points, "member.mastery[@sqlSelect] = $output.points" ]
      - name: closing
        choice:
          discuss: [ { activity: discuss, type: DISCUSSION, performers: [TRAINER, LEARNER] } ]
          finish: []
        by: people(TRAINER)
        timeout: 1d
        default: finish
```

```python
import json
from lpmn_engine import Engine, Refused, load_model

model = load_model(open("course.yaml").read())
```

## 1. `Engine`

`lpmn_engine.Engine` executes one course with Python calls instead of messages. `CourseApi` is built on it and is the better choice for applications. The engine alone is shorter in tests and simulations: it has no receipts, command ids or numbered events.

```text
Engine(model, agents=None, completion=None)
```

### Commands

Each is applied completely, or raises [`Refused`](#5-errors) and changes nothing, except that a refused fragment is recorded. All but `start` need a running course.

| Method | Does |
| --- | --- |
| `start(process, people, members=None, course=None, inputs=None, now="2027-01-11T09:00:00Z")` | starts the root process. `people` is role → ids; `members` and `course` give provided attributes |
| `add_person(person, roles, data=None)` | enrols someone. Blocks already reached get no run for them |
| `contribute(instance, outputs, by, agent_id=None)` | hands in outputs, all or none |
| `complete(instance, outputs, by, agent_id=None)` | hands in the rest and completes |
| `hand_in(instance, output, value, by)` | `contribute` with one output |
| `done(instance, by)` | `complete` with nothing more to hand in |
| `choose(choice, option, by)` | makes a choice |
| `advance(to)` | moves the clock to a time, or by a duration such as `"7d"`. Unlike `tick`, it refuses to go back |
| `service_succeeded(instance, outputs)`, `service_failed(instance, code)` | the answer of a service. A value of the wrong type is not refused: it is an error of the activity |
| `agent_failed(instance, code, agent_id=None)` | the agents of an activity without performers give up |
| `provide_fragment(instance, process, agent_id=None)` | a generated process. `instance` is the activity instance, `practice#1`, not the work item, `practice#1/1` |
| `generation_failed(instance, detail="", agent_id=None)` | the generator gives up |

### What is pending

| Method | Returns |
| --- | --- |
| `tasks(person)` | the activity instances that this person performs. `KeyError` if unknown |
| `open_instances(waiting_for=None)` | those that wait, for `PEOPLE`, `AGENTS`, `SERVICE`, `FRAGMENT`, `PROCESS` or `RESOURCES` |
| `open_choices(person=None)` | the choices that are open, for everyone or one person |
| `instance(id)` | one activity instance, also after it has ended, unless the course was restored since |
| `next_timer()` | when the next timer is due, or `None` |

### Attributes to read

| Attribute | Content |
| --- | --- |
| `status`, `now` | as in `CourseApi`; `now` is a `datetime` |
| `humans`, `groups`, `artifacts` | id → [record](#2-runtime-records) |
| `course.attributes` | the course's own state |
| `root` | the root process: `people`, `inputs`, `outputs`, `error` (code and detail, if it failed) |
| `history` | the log, as `LogEntry` objects. `CourseApi.take_events()` empties it |
| `work`, `closed` | the open work items; those that ended, with the reason |
| `generated` | the fragments received, as `GeneratedFragment` objects |

Change them only through commands: the engine does not notice other changes.

```python
engine = Engine(model)
engine.start("main", {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]})
engine.done("lecture#1", by="T")
engine.service_succeeded("prepare#1", {"ready": True})
engine.tasks("L1")                                              # → [solve#1]
engine.complete("solve#1", {"query": {"rows": 12}}, by="L1")
engine.advance("2d")                                            # L2 runs out of time
engine.closed["solve#2"]                                        # → 'TIMED_OUT'
engine.artifacts["Query#1"].authors                             # → [L1]
print(engine.history[0])
```

### Inside

The rest of the module is internal. Running work is a tree of *frames*, one for each executing node: `Frame` and its subclasses `ProcessFrame`, `SeqFrame`, `ActivityFrame`, `ChoiceFrame`, `IfFrame`, `ParallelFrame`, `ForEachFrame`, `RunFrame`, `RepeatFrame`, `WaitFrame` and `UpdateFrame`. Cancelling a frame cancels all below it. Other public-looking methods of `Engine`, such as `post`, `timer`, `log`, `jump`, `prepare`, `apply`, `register`, `navigate` and `fn_…`, are for frames and expressions. Do not call them from a host.

## 2. Runtime records

In `lpmn_engine.state`. They are the records of [runtime §1](lpmn-runtime.md). Two records are equal only if they are the same object, except `Prerequisite`, `LogEntry` and `Mastery`, which compare by content.

| Class | Attributes |
| --- | --- |
| `Human` | `id`, `attributes`, `mastery` (competence → level) |
| `Group` | `id`, `label`, `members`, `attributes` |
| `Artifact` | `id`, `type`, `attributes`, `authors`, `agents`, `activity`, `produced_in`, `created_at`, `previous`, `content`, `agent_id` |
| `Course` | `attributes` |
| `Instance` | an activity instance: `id`, `activity`, `process`, `attempt`, `subject` (the member), `group`, `state`, `assignments` (role → people), `people`, `agents`, `uses`, `outputs`, `done_by`, `waiting_for`, `timed_out`, `agent_id`, `started_at`, `ended_at` |
| `ChoiceInstance` | `id`, `options`, `choosers`, `subject`, `group`, `offered_at`, `state`, `branch`, `chosen_by` |
| `GeneratedFragment` | `instance`, `uses`, `iteration`, `attempt`, `process`, `state`, `issues`, `status` (`BOUND` or `DISCARDED`), `valid`, `generator`, `agent_id`, `created_at` |
| `LogEntry` | `at`, `action`, `target`, `actor`, `details`, `agent_id` |
| `Prerequisite` | `index`, `goal` |
| `Mastery` | a `dict`: the whole mastery map as a value of an expression |

An `Instance` has the `state` `READY`, `RUNNING`, `COMPLETED`, `FAILED`, `SKIPPED` or `CANCELLED`. One that timed out is `COMPLETED`, with `timed_out` true.

**Values that enter**

| Name | Does |
| --- | --- |
| `Intake(model, humans, groups, artifacts)` | turns JSON-like values into runtime values. `value(type, raw, create=False)` converts one; with `create`, artifacts and groups are new ones |
| `conform(model, type, value)` | returns a runtime value if it fits the type, with the promotions of metamodel §11 |
| `timestamp(raw)` | an ISO 8601 text as a `datetime`. Without a time zone it is UTC |
| `UNSET` | marks an attribute of a new group that will take its default |

`value`, `conform` and `timestamp` raise `EvalError` for a value that does not fit.

## 3. Expressions and types

### `lpmn_engine.expr`

| Function | Returns |
| --- | --- |
| `parse(source)` | the tree of an expression. A list is a set literal. Raises `ExprSyntaxError` |
| `parse_effect(text)` | (target, `SET` or `ADD`, value) of an effect line |
| `parse_path(text)` | (root, attribute, competence or `None`) of a state path |
| `parse_duration(text)` | a `timedelta`, from `45min` or `7d`. Units: `s`, `min`, `h`, `d`, `w` |
| `evaluate(tree, env)` | the value. Raises `EvalError` |
| `evaluate_condition(tree, env)` | `True` or `False`; `null` counts as false |
| `walk(tree)` | every part of a tree |
| `outputs_read(tree)` | the names read as `$output.<name>` |
| `depth(tree)` | how deep the tree is |
| `as_set(value)` | the value as an `LSet`: `null` is the empty set, one value a set of one |
| `is_number(value)`, `is_usable(number)` | whether it is a number, which a `Bool` is not; whether it can be stored |

A tree is a tuple whose first item is its kind, such as `("lit", 3)`. Its form is internal.

| Class | Is |
| --- | --- |
| `Env(host, process=None, member=None, group=None, variables=None)` | where an expression is evaluated. `host` is the engine; `variables` has names without `$`. `bind(name, value)` gives a copy with one more name |
| `LSet(items)` | an immutable set that keeps its order. Two with the same elements are equal, whatever the order. `LSet.merge(values)` flattens sets and drops `null` |
| `ElementRef(name)` | the value of `@name` |

An expression without state needs no engine. For one that reads the course, a frame gives the environment:

```python
from lpmn_engine.expr import Env, LSet, evaluate, parse, parse_duration, parse_effect

evaluate(parse("round(7 / 2) + 1"), Env(None))                  # → 5
evaluate(parse("$attempt > 2"), Env(None, variables={"attempt": 3}))                # → True
evaluate(parse("collect(m.score for m in people(LEARNER))"), engine.root.env())     # → []
evaluate(parse("size(people(LEARNER))"), engine.root.env())     # → 2

parse_effect("course.total += 1")                               # → (('course', 'total', None), 'ADD', ('lit', 1))
parse_duration("1.5h")                                          # → datetime.timedelta(seconds=5400)
LSet([1, 2, 2]) == LSet([2, 1])                                 # → True
```

`parse` checks only the grammar. Whether the names exist and the types fit is found by `Typing`.

### `lpmn_engine.types`

| Name | Is |
| --- | --- |
| `Type(base, is_set=False, optional=False)` | a type. `Type.parse("Set<Human>")` reads the notation, and `str(type)` writes it |
| `Scope(roots, process, variables, output)` | what an expression may refer to where it stands. `bind(name, type)` gives a copy with one more name |
| `Typing(model, kinds)` | the static types of one model. `kinds` is `model.source.kinds` |
| `ENUMERATIONS`, `PRIMITIVES`, `ELEMENTS`, `BUILT_IN_TYPES` | the types that exist without being declared |
| `PARAMETERS` | the functions of the language, with the types of their arguments |

`typing.check(tree, scope, want=None)` returns the problems of an expression where the type `want` is expected, as texts. `typing.infer(tree, scope)` returns its type, or `None`. `typing.fits(found, want)` says whether one type can be used for another.

```python
from lpmn_engine.types import Scope, Type, Typing

typing = Typing(model, model.source.kinds)
scope = Scope(roots=frozenset({"member", "course"}))
str(typing.infer(parse("member.score"), scope))                 # → 'Real | null'
typing.check(parse("member.score + 1"), scope, Type("Bool"))    # → ['expected Bool, found Real | null']
typing.check(parse("member.grade"), scope)                      # → ['`member` has no attribute `grade`']
```

## 4. The other modules

### `lpmn_engine.api`

Beside [`CourseApi`](lpmn-engine-library.md#4-your-own-storage-courseapi):

| Function | Returns |
| --- | --- |
| `encode(value)` | a runtime value as JSON: people, groups and artifacts become ids, times become ISO 8601 in UTC, durations seconds such as `"90s"`. `TypeError` if it has no JSON form |
| `schema(model, type, create=False, given=())` | the JSON Schema of a value of that type. With `create`, artifacts and groups are new ones, written out; otherwise they are ids. `given` names attributes that the model fills in |
| `due(frame)` | the deadline that would end this work: its own or one around it |
| `agent_id(command)` | the `agent` of a command, checked. Raises `Refused` |

```python
from datetime import timedelta
from lpmn_engine.api import encode, schema

encode(timedelta(minutes=1, seconds=30))                        # → '90s'
schema(model, Type.parse("Set<Human>"))
# → {'type': 'array', 'items': {'type': 'string', 'description': 'id of a person', 'x-lpmn-type': 'Human'}}
```

### Validation, snapshots and progress

Hosts seldom need these: `check_model` and `CourseApi` call them.

| Function | Does |
| --- | --- |
| `validate.validate(model, processes, source, fragment=False)` | the problems of a model that was read, by the rules of metamodel §12 |
| `soundness.check(model, fragment, people, free)` | the reasons why a valid fragment could get stuck. `people` is role → people; `free` is how many of each limited resource and agent are free. It explores at most `MAX_STATES` states |
| `snapshot.save(engine)` | the state of an engine as JSON. Unlike `CourseApi.save`, without `seq` |
| `snapshot.restore(engine, document)` | puts it into a **new** `Engine` with the same model and settings |
| `progress.progress(engine)` | how far each activity is ([API §2](lpmn-api.md#the-state-of-a-course)) |
| `progress.runs(engine)` | the process instances that are running, other than the root |
| `progress.reachable(engine)` | the names of the activities that can still start |
| `progress.listed(model, root)` | the activities of a process and those it calls, with process and depth |
| `progress.instances(engine, activity)` | how each instance of an activity stands |

```python
from lpmn_engine import snapshot
from lpmn_engine.progress import reachable

copy = Engine(model)
snapshot.restore(copy, json.loads(json.dumps(snapshot.save(engine))))
copy.now == engine.now                                          # → True
sorted(reachable(copy))                                         # → ['discuss', 'grade']
```

## 5. Errors

| Exception | Is a | Raised by | Means |
| --- | --- | --- | --- |
| `Refused` | `Exception` | the methods of `Engine` | a command broke a rule. Has `code` and `details`. `CourseApi.submit` turns it into a receipt. It is not the `Refused` of `lpmn_client`, which has the receipt |
| `expr.ExprSyntaxError` | `ValueError` | the `parse…` functions | the text is not an expression |
| `expr.EvalError` | `Exception` | `evaluate`, `conform`, `Intake`, `timestamp` | a value could not be computed or does not fit |

Those of reading models and of snapshots are in [lpmn-engine-library.md §6](lpmn-engine-library.md#6-errors).

```python
try:
    engine.done("grade#9", by="T")
except Refused as e:
    problem = e
problem.code, str(problem)                                      # → ('NOT_OPEN', 'grade#9 is not open')

engine.closed["lecture#1"]                                      # → 'COMPLETED'
try:
    engine.done("lecture#1", by="T")
except Refused as e:
    problem = e
problem.code, problem.details                                   # → ('CLOSED', {'reason': 'COMPLETED'})
```
