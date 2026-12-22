# The `lpmn_engine` package

How to use the LPMN engine as a Python library: its functions, classes and methods, with examples.

**Status:** reference of the Python package in [src/engine/lpmn_engine](../src/engine/lpmn_engine/), Dec 2026. It is **not normative**. What a model means is defined in [lpmn-metamodel.md](lpmn-metamodel.md), [lpmn-notation.md](lpmn-notation.md), [lpmn-expressions.md](lpmn-expressions.md) and [lpmn-runtime.md](lpmn-runtime.md), and the messages in [lpmn-api.md](lpmn-api.md). If this document disagrees with them, they are right.

| You want to | Read |
| --- | --- |
| run a course from Python | [§2](#2-quick-start), [§3](#3-embedding-it-in-an-application) and [§4](#4-courseapi) |
| check or inspect models | [§5](#5-models) |
| drive the engine with Python objects, for tests or simulations | [§6](#6-engine) and [§7](#7-runtime-records) |
| work on expressions, types or validation | [§8](#8-expressions-and-types) and [§9](#9-the-other-modules) |
| handle errors | [§10](#10-errors) |

## 1. Overview

The package executes one course at a time in memory. It has **no clock, threads, network or files**. The program that uses it, the *host*, passes commands and the time, and reads what is open. The same commands at the same times always give the same execution.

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

### What the package exports

```python
from lpmn_engine import (CourseApi, Engine, ModelError, Refused, ValidationIssue,
                         check_model, load_model, read_model)
```

Everything else is imported from its module, for example `from lpmn_engine.api import encode`. Only the eight names above are exported by the package itself. Names that start with `_` are internal.

### Setting it up

It needs Python 3.13 or later and PyYAML. It is **not an installable package** yet, so `src/engine` must be on the import path. From the repository root:

```bash
uv sync
PYTHONPATH=src/engine uv run python my_program.py
```

## 2. Quick start

The examples of §2 to §9 are one program: each uses what the ones before it defined. `# →` shows the value of the expression on that line.

### A model

One lecture, a service that prepares a sandbox, an exercise with a time limit for each learner, a grade, and a choice.

```python
import json

TEXT = """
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
"""

model, issues = check_model(TEXT)
issues                                            # → []
model.name                                        # → 'sqlCourse'
```

### Start the course

```python
course = CourseApi(model, "c-2027-01")

receipt = course.submit({
    "id": "cmd-1", "type": "course.start",
    "data": {"process": "main", "people": {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}},
}, at="2027-01-11T09:00:00Z")

receipt["status"]                                 # → 'ACCEPTED'
[i["id"] for i in course.work()["items"]]         # → ['lecture#1']
```

### Answer the work

By default the trainer completes what a trainer takes part in ([§4](#who-may-complete-the-work)):

```python
def answer(id, at, work, actor=None, **outputs):
    command = {"id": id, "type": "work.complete", "work": {"id": work}, "data": {"outputs": outputs}}
    if actor:
        command["actor"] = {"id": actor}
    return course.submit(command, at)

refused = answer("cmd-2", "2027-01-11T10:00:00Z", "lecture#1", "L1")
refused["status"], refused["code"]                # → ('REFUSED', 'NOT_ALLOWED')

answer("cmd-3", "2027-01-11T10:00:00Z", "lecture#1", "T")["status"]                 # → 'ACCEPTED'
```

Now the service is asked for. The host calls it and hands in the result; no `actor` is needed:

```python
item = course.work(kind="SERVICE")["items"][0]
item["service"], item["input"]                    # → ('sandbox', {'learners': 2})
answer("cmd-4", "2027-01-11T10:05:00Z", item["id"], ready=True)["status"]           # → 'ACCEPTED'
```

### Hand in an artifact

A new artifact is an object with its attributes, and `content` for the URI of what was made. A wrong value is refused, and changes nothing:

```python
wrong = answer("cmd-5", "2027-01-11T11:00:00Z", "solve#1", "L1", query={"rows": "many"})
wrong["code"], wrong["details"]                   # → ('INVALID_VALUE', {'problems': {'query': "'many' is not a Int"}})

answer("cmd-6", "2027-01-11T11:00:00Z", "solve#1", "L1",
       query={"rows": 12, "content": "urn:store:1"})["status"]                      # → 'ACCEPTED'
```

### Let time pass

L2 hands in nothing. The host calls `tick` when the time limit is reached:

```python
course.next_wakeup                                # → '2027-01-13T10:05:00Z'
course.tick(course.next_wakeup)["nextWakeup"]     # → None
[i["id"] for i in course.work()["items"]]         # → ['grade#1', 'grade#2']

late = answer("cmd-7", "2027-01-13T12:00:00Z", "solve#2", "L2")
late["code"], late["details"]                     # → ('CLOSED', {'reason': 'TIMED_OUT'})
```

### Save it, and go on later

```python
saved = json.dumps(course.save())                 # text, to keep wherever the host likes
course = CourseApi.restore(model, "c-2027-01", json.loads(saved))

answer("cmd-8", "2027-01-13T12:00:00Z", "grade#1", "T", points=0.8)["status"]       # → 'ACCEPTED'
answer("cmd-9", "2027-01-13T12:00:00Z", "grade#2", "T", points=0.3)["status"]       # → 'ACCEPTED'
answer("cmd-10", "2027-01-13T12:30:00Z", "closing#1", "T", option="finish")["status"]   # → 'ACCEPTED'

course.status                                     # → 'COMPLETED'
course.course()["state"]["members"]["L1"]         # → {'score': 0.8, 'mastery': {'sqlSelect': 0.8}}
```

## 3. Embedding it in an application

The library decides what a command means for the course. The [gateway](lpmn-api.md#1-the-idea) of this repository does the rest; without it, the host must:

| Concern | What the host does |
| --- | --- |
| **Time** | calls `tick` at `next_wakeup`. Nothing times out by itself |
| **Storage** | stores `save()`, the new events and the receipt together, before it answers |
| **Repeated commands** | keeps the ids and receipts of commands. The course forgets its own at `take_events()`, and they are not in `save()` |
| **Concurrency** | passes one command at a time to a course. There is no locking |
| **Unexpected exceptions** | discards the object, which may be half changed, and restores the last saved state |
| **Permissions** | decides who may send a command as whom, and who may see `course()` and the events, which hold everyone's results |

A minimal host that does the first three, with a dictionary where an application has a database:

```python
class Host:
    def __init__(self, model):
        self.model = model
        self.state, self.log, self.receipts = None, [], {}      # to be stored in one transaction

    def _open(self):
        return CourseApi.restore(self.model, "demo", self.state) if self.state else CourseApi(self.model, "demo")

    def submit(self, command, at):
        if command["id"] in self.receipts:                      # sent again: no second effect
            return self.receipts[command["id"]]
        course = self._open()
        receipt = course.submit(command, at)
        self._keep(course)
        self.receipts[command["id"]] = receipt
        return receipt

    def tick(self, at):
        """To be called by a scheduler when `next_wakeup` is reached."""
        course = self._open()
        course.tick(at)
        self._keep(course)

    def _keep(self, course):
        self.log += course.take_events()                        # before save, or after: `seq` goes on
        self.state = course.save()
        self.next_wakeup = course.next_wakeup

host = Host(model)
start = {"id": "s1", "type": "course.start", "data": {"process": "main", "people": {"TRAINER": ["T"], "LEARNER": ["L1"]}}}
host.submit(start, "2027-01-11T09:00:00Z")["status"]            # → 'ACCEPTED'
host.submit(start, "2027-01-11T09:05:00Z")["seq"]               # → 3
[e["type"] for e in host.log]                                   # → ['course.started', 'trace.activity_started', 'work.opened']
```

It restores the course for each command, which is the simplest correct way. An application with much traffic keeps the object in memory, and restores it only after a restart or an exception. A real host also compares the content of a repeated `id`, as `submit` does.

## 4. `CourseApi`

`lpmn_engine.api.CourseApi` is one course. Messages are dictionaries that can be written as JSON. Their full definition is in the API: [work items](lpmn-api.md#3-the-work-item), [commands and receipts](lpmn-api.md#4-commands), [events](lpmn-api.md#6-events).

### Creating one

```text
CourseApi(model, course, agents=None, completion=None)
```

| Parameter | Type | Meaning |
| --- | --- | --- |
| `model` | `Model` | from `check_model`, `load_model` or `read_model` |
| `course` | `str` | the course's name, written in work items and events |
| `agents` | `dict[str, int]` | how many activities an agent profile serves at once. A profile left out has no limit |
| `completion` | `dict` | [who may complete work](#who-may-complete-the-work). A wrong one raises `ValueError` |

The course is then `CREATED`, until a `course.start` is accepted.

### `submit(command, at) → dict`

Applies one command that arrived at `at`, an ISO 8601 time, and returns its receipt. Timers due by `at` fire first, so work that has reached its time limit is closed before the command is looked at. If `at` is earlier than the course's time, the course's time counts.

| `type` | Also in the command | Keys of `data` (**required**) |
| --- | --- | --- |
| `course.start` | | **`process`**, **`people`** (role → ids), `members` (id → provided attributes), `course` (provided attributes), `inputs` |
| `course.enrol` | | **`person`**, **`roles`**, `attributes` |
| `work.contribute` | `work`, `actor` | **`outputs`**: hands them in, and the work stays open. Only for `PERFORM` and `AGENT` |
| `work.complete` | `work`, `actor` | `outputs`: hands in the rest and completes the work |
| `work.fail` | `work`, for agents also `actor` | **`code`**, `message`. Not for the work of people, nor for choices |

- `work` and `actor` are `{"id": "..."}`. The `ref` form of the API is resolved by the gateway and does not exist here; neither do `work.link`, `person.link` and `model.save`.
- `actor` is needed for `PERFORM`, `CHOOSE` and `AGENT`. For `AGENT` it is the name of the agent profile.
- `agent`, optional, is the identifier of the agent that did the work, for work done for an agent profile.
- For `CHOOSE` the only output is `option`; for `GENERATE` it is `process`.

The receipt:

| Key | Meaning |
| --- | --- |
| `command` | the id of the command, or `None` if it had none |
| `status` | `ACCEPTED` or `REFUSED`. `HELD` comes only from a gateway |
| `code`, `message`, `details` | why it was refused ([codes](lpmn-api.md#4-commands)); `details` only if there are any |
| `seq` | the number of the last event |
| `nextWakeup` | when to call `tick`, or `None` |

A command that breaks a rule is **not** an exception: it gives a `REFUSED` receipt. The same command sent again gives the first receipt, and the same `id` with other content is refused with `ID_REUSED`, until `take_events()` or a restore.

### `tick(at) → dict`

Says that it is now `at`. Every timer due by then fires, in order. Returns `seq` and `nextWakeup`. Calling it early, late or too often is harmless: a timer that fires late still counts as of its own time.

### Properties

| Property | Type | Meaning |
| --- | --- | --- |
| `status` | `str` | `CREATED`, `RUNNING`, `COMPLETED` or `FAILED` |
| `now` | `datetime` or `None` | the course's time |
| `next_wakeup` | `str` or `None` | when the next timer is due; `None` if there is none, or the course is not running |
| `seq` | `int` | the number of the last event |
| `model`, `course_id`, `engine` | | the model, the name, and the [`Engine`](#6-engine) underneath |

### `work(kind=None, activity=None, performer=None) → dict`

The open work items, as `{"seq": ..., "items": [...]}`. The filters are combined. `kind` is `PERFORM`, `AGENT`, `SERVICE`, `GENERATE` or `CHOOSE`; `performer` is the id of a person who takes part.

```python
other = CourseApi(model, "c-2027-02")
other.submit(start, "2027-01-11T09:00:00Z")["status"]           # → 'ACCEPTED'
item = other.work(performer="L1")["items"][0]
item["kind"], item["performers"]                                # → ('PERFORM', {'TRAINER': ['T'], 'LEARNER': ['L1']})
item["completeBy"]                                              # → ['T']
```

A performer may only take part: whether they may complete the work is in `completeBy`. `accepts` has a JSON Schema for each output, from which a form can be built.

### `course() → dict`

The whole state: people, attributes, mastery, groups, artifacts, progress and running processes ([API §2](lpmn-api.md#the-state-of-a-course)).

```python
state = course.course()
[(p["activity"], p["status"]) for p in state["progress"]]
# → [('lecture', 'COMPLETED'), ('prepare', 'COMPLETED'), ('solve', 'COMPLETED'), ('grade', 'COMPLETED'), ('discuss', 'SKIPPED')]
state["artifacts"][0]["content"]                                # → 'urn:store:1'
```

### Events: `events(after=0, limit=None)` and `take_events()`

Both return events in order, with `seq`, `type`, `course`, `time`, `cause` and `data`. `cause` is the id of the command, or `None` if a timer was the cause.

- `events(after, limit)` only reads. It raises `ValueError` if `after` is before the events that are still in memory.
- `take_events()` returns the events since the last call and **forgets them, together with the receipts**. It is for a host that stores both. Without it, events stay in memory as long as the object.

```python
[(e["seq"], e["type"]) for e in other.events(after=1)]          # → [(2, 'trace.activity_started'), (3, 'work.opened')]
len(other.take_events()), other.take_events()                   # → (3, [])
other.seq                                                       # → 3
```

### `take_fragments() → list`

The processes that generators returned since the last call, the refused ones included, with what each generator was shown and the validation report. For a host that keeps them for audit. They are then forgotten, and are not in `save()`, so take them before saving.

### `save()` and `restore(model, course, saved, **config)`

`save()` returns the state as a JSON value. Events, receipts and generated fragments that were not taken are **not** in it, except the fragment that is running. `CourseApi.restore` is a class method that makes a course of it. `model` and `config` (`agents`, `completion`) must be those the course was created with: they are not in the saved state, and a mismatch is not always noticed. It raises `SnapshotError` for a document it cannot read. Use `json.dumps` and `json.loads`, and treat the content as opaque: its [format](../specs/001-lpmn-execution-engine/contracts/snapshot.md) is internal.

### Who may complete the work

LPMN does not say who declares work done, so it is a setting of the engine ([API §8](lpmn-api.md#completion-policy)):

```python
strict = CourseApi(model, "c-2027-03", completion={
    "default": "TRAINER",                                       # a role, or "ANY"
    "activities": {"lecture": {"completeBy": "ALL"}},           # roles of the activity, "ANY" or "ALL"
})
strict.submit(start, "2027-01-11T09:00:00Z")["status"]          # → 'ACCEPTED'
strict.work()["items"][0]["completeBy"]                         # → ['T', 'L1']
```

If nobody plays the roles of a rule in an activity, any performer may act. That is why `solve`, which has no trainer, was completed by the learner. The class behind it is `lpmn_engine.engine.CompletionPolicy(model, raw)`, with the methods `completers(instance)`, `contributors(instance)` and `needs_all(instance)`.

### Functions of the module

| Function | Returns |
| --- | --- |
| `encode(value)` | a runtime value as JSON: people, groups and artifacts become ids, times become ISO 8601 in UTC, durations seconds such as `"90s"`. `TypeError` if it has no JSON form |
| `schema(model, type, create=False, given=())` | the JSON Schema of a value of that type. With `create`, artifacts and groups are new ones, written out; otherwise they are ids. `given` names attributes that the model fills in |
| `due(frame)` | the deadline that would end this work: its own or one around it |
| `agent_id(command)` | the `agent` of a command, checked. Raises `Refused` |

```python
from datetime import timedelta
from lpmn_engine.api import encode, schema
from lpmn_engine.types import Type

encode(timedelta(minutes=1, seconds=30))                        # → '90s'
schema(model, Type.parse("Set<Human>"))
# → {'type': 'array', 'items': {'type': 'string', 'description': 'id of a person', 'x-lpmn-type': 'Human'}}
```

### Generated fragments

An adaptive activity opens a `GENERATE` item. The host has a process generated, and hands it in as data, in the form of the YAML notation:

```python
ADAPTIVE = """
model: adaptiveCourse
competences: [ { name: sqlSelect } ]
goals: [ { name: canSelect, competence: sqlSelect, targetLevel: 0.6 } ]
processes:
  - process: main
    roles: { TRAINER: 1, LEARNER: 1..* }
    sequence:
      - activity: practice
        type: EXERCISE
        goals: [canSelect]
        performers: [TRAINER, LEARNER]
        adaptive: { constraints: { maxActivities: 2 }, until: "true" }
"""
adaptive = CourseApi(load_model(ADAPTIVE), "c-2027-04")
adaptive.submit(start, "2027-01-11T09:00:00Z")["status"]        # → 'ACCEPTED'
item = adaptive.work(kind="GENERATE")["items"][0]
item["id"], item["input"]["constraints"]                        # → ('practice#1/1', {'maxActivities': 2})

def provide(id, *activities):
    steps = [{"activity": a, "type": "STUDY", "performers": ["LEARNER"]} for a in activities]
    fragment = {"process": "generated", "roles": {"TRAINER": 1, "LEARNER": "1..*"}, "sequence": steps}
    return adaptive.submit({"id": id, "type": "work.complete", "work": {"id": item["id"]},
                            "data": {"outputs": {"process": fragment}}}, "2027-01-11T09:01:00Z")

too_long = provide("g1", "read", "try", "repeat")
too_long["code"]                                                # → 'INVALID_FRAGMENT'
too_long["details"]["problems"][0]["message"]                   # → '3 activities, more than 2'

provide("g2", "read", "try")["status"]                          # → 'ACCEPTED'
[i["activity"] for i in adaptive.work()["items"]]               # → ['read']
[f["status"] for f in adaptive.take_fragments()]                # → ['DISCARDED', 'BOUND']
```

A refused fragment leaves the item open, so the generator can try again. This is the one refusal that is recorded: the attempt is counted, and gives a `trace.fragment_generated` event.

## 5. Models

### Reading and checking

All are in `lpmn_engine.model`; the package exports the first three.

| Function | Returns | Use it |
| --- | --- | --- |
| `check_model(text)` | `(Model or None, [ValidationIssue])` | to show an author every problem, warnings included. Does not raise for a bad model |
| `load_model(text)` | `Model` | when a bad model is an error. Raises `ModelError` with all errors; ignores warnings |
| `read_model(text)` | `Model` | for a stored model that was checked before. Reads it, without the validation rules |
| `check_fragment(model, raw)` | `(Process or None, [ValidationIssue])` | to check a generated process, given as data, on top of a model. Constraints and soundness are checked when it is handed in |
| `read_fragment(model, raw)` | `Process` | for a stored fragment. Raises `ModelError` |
| `load_yaml(text)` | the value | to read YAML 1.2 as models are read, with limits on size and depth. Raises `ModelError` |

`check_model` returns `None` for the model only if the text is not readable YAML. A model that comes with errors is there to be inspected, not to be executed: look for issues with the severity `ERROR` first.

```python
broken, issues = check_model(TEXT.replace("invokes: sandbox", "invokes: sandpit"))
[(i.rule, i.severity, i.element, i.line) for i in issues][0]    # → ('12.1', 'ERROR', 'prepare', 24)
str(issues[0])                                                  # → 'prepare: unknown service sandpit'

try:
    load_model("model: empty\nprocesses: 3")
except ModelError as e:
    problems = e.issues
problems[0].message                                             # → 'a model has at least one process'
```

**`ValidationIssue`** (immutable) has `rule`, a section of [metamodel §12](lpmn-metamodel.md) or of another document, `message`, `element`, `severity` (`ERROR` or `WARNING`), `line` and `column`. The last two are `None` for a fragment. `str(issue)` is the text for people, and `issue.as_json()` a dictionary.

**`ModelError`** is a `ValueError` whose `issues` has every problem found.

### `Model`

What was read, with every shorthand expanded.

| Attribute | Content |
| --- | --- |
| `name` | the name in `model:` |
| `roles` | the roles that can be used, the built-in ones included |
| `competences`, `competence_titles` | competence → its parent or `None`; competence → title |
| `goals` | goal → (competence, target level) |
| `strategies` | names |
| `artifact_types`, `artifact_type_titles` | type → its fields; type → title |
| `state` | `member`, `group` and `course` → their fields |
| `agents`, `resources` | name → the mapping as written |
| `services` | name → (input fields, output fields) |
| `processes` | name → `Process` |
| `source` | a `Source`: the names declared, and the line and column of each element |

`model.outputs_of(activity)` gives the fields of the activity's `$output`: its own, or those of the process or service it uses.

```python
model.goals                                                     # → {'canSelect': ('sqlSelect', 0.6)}
main = model.processes["main"]
main.roles                                                      # → {'TRAINER': (1, 1), 'LEARNER': (1, None)}
[type(n).__name__ for n in main.sequence]                       # → ['Activity', 'Activity', 'ForEach', 'ForEach', 'Choice']
```

### The nodes of a process

All are dataclasses. Every node has `name`, `title` and `description`. Attributes that hold an expression have its parsed tree ([§8](#8-expressions-and-types)), durations are `timedelta`, and what is left out is `None` or empty.

| Class | Its own attributes |
| --- | --- |
| `Process` | `roles` (role → (min, max or `None`)), `goals`, `strategies`, `inputs`, `outputs`, `sequence` |
| `Activity` | `type`, `modality`, `goals`, `calls`, `adaptive`, `invokes`, `arguments`, `performers`, `agents`, `requires`, `duration`, `timeout`, `resources`, `uses`, `outputs`, `effects`, `handlers` (`onUnmet`, `onTimeout`, `onError`) |
| `Update` | `effects` |
| `Wait` | `after` or `at` |
| `If` | `condition`, `branches` (`THEN`, `ELSE`) |
| `Parallel` | `branches` (label → nodes) |
| `Choice` | `branches`, `by`, `timeout`, `default` |
| `ForEach` | `over`, `binds` (`member` or `group`), `sequence`, `sequential`, `order_by`, `at_least`, `fraction`, `timeout` |
| `Repeat` | `sequence`, `until`, `max_iterations` |

And their parts:

| Class | Attributes |
| --- | --- |
| `Field` | `name`, `type`, `default`, `provided` |
| `Output` (a `Field`) | also `authors`, `given`, `previous`, `ensure` |
| `Effect` | `target` (root, attribute, competence or `None`), `op` (`SET` or `ADD`), `value`, `text` |
| `Handler` | `do`, `jump_to`, `max_attempts`, `exhausted` |
| `Adaptive` | `constraints`, `generator`, `until`, `max_iterations`, `fallback`, `reads` |

### Walking a model

| Function | Gives |
| --- | --- |
| `activities(nodes)` | every activity, at any depth, those of handlers included |
| `children(node)` | the sequences inside a block |
| `find_path(nodes, target)` | where a node is in a scope, as a jump finds it, or `None` |

```python
from lpmn_engine.model import activities

[a.name for a in activities(main.sequence)]                     # → ['lecture', 'prepare', 'solve', 'grade', 'discuss']
[a.name for a in activities(main.sequence) if a.timeout]        # → ['solve']
```

## 6. `Engine`

`lpmn_engine.Engine` executes one course with Python calls instead of messages. `CourseApi` is built on it and is the better choice for applications. The engine alone is shorter in tests and simulations: it has no receipts, command ids or numbered events.

```text
Engine(model, agents=None, completion=None)
```

### Commands

Each is applied completely, or raises [`Refused`](#10-errors) and changes nothing, except that a refused fragment is recorded. All but `start` need a running course.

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
| `humans`, `groups`, `artifacts` | id → [record](#7-runtime-records) |
| `course.attributes` | the course's own state |
| `root` | the root process: `people`, `inputs`, `outputs`, `error` (code and detail, if it failed) |
| `history` | the log, as `LogEntry` objects. `CourseApi.take_events()` empties it |
| `work`, `closed` | the open work items; those that ended, with the reason |
| `generated` | the fragments received, as `GeneratedFragment` objects |

Change them only through commands: the engine does not notice other changes.

```python
from lpmn_engine import Engine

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

## 7. Runtime records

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

## 8. Expressions and types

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
from lpmn_engine.types import Scope, Typing

typing = Typing(model, model.source.kinds)
scope = Scope(roots=frozenset({"member", "course"}))
str(typing.infer(parse("member.score"), scope))                 # → 'Real | null'
typing.check(parse("member.score + 1"), scope, Type("Bool"))    # → ['expected Bool, found Real | null']
typing.check(parse("member.grade"), scope)                      # → ['`member` has no attribute `grade`']
```

## 9. The other modules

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

## 10. Errors

| Exception | Is a | Raised by | Means |
| --- | --- | --- | --- |
| `ModelError` | `ValueError` | `load_model`, `read_model`, `read_fragment`, `load_yaml` | the model is not valid; see `issues` |
| `Refused` | `Exception` | the methods of `Engine` | a command broke a rule. Has `code` and `details`. `CourseApi.submit` turns it into a receipt |
| `ValueError` | | `CourseApi(...)`, `submit`, `tick`, `events` | a mistake of the host: a wrong completion policy, a time that is not ISO 8601, a position that is no longer in memory |
| `snapshot.SnapshotError` | `ValueError` | `restore`, `save` | the document cannot be read, or the state cannot be saved |
| `expr.ExprSyntaxError` | `ValueError` | the `parse…` functions | the text is not an expression |
| `expr.EvalError` | `Exception` | `evaluate`, `conform`, `Intake`, `timestamp` | a value could not be computed or does not fit |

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

An error **inside the course** is none of these. If an expression of the model cannot be evaluated or a service fails, the command is accepted, and the activity's `onError` runs. Without one the process fails, and `course()["error"]` says why.

Any other exception is a bug of the engine. The object may then be half changed: discard it, and restore the last saved state.

## 11. Limits

- One object is one course, used by one thread at a time.
- Events and receipts stay in memory until `take_events()`.
- A text is at most 1 MiB, and is nested at most 60 deep. An expression has at most 10,000 characters.
- `save()` writes the whole state each time, not a difference.
- Pausing, cancelling or changing a running course is not possible. What else is missing is in the [README of the engine](../src/engine/README.md#not-covered).
