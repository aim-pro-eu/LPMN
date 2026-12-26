# Running LPMN from Python

How to run courses inside a Python program, without a server, with examples.

**Status:** guide and reference of [lpmn_local.py](../src/engine/lpmn_local.py) and of the Python package [lpmn_engine](../src/engine/lpmn_engine/), Dec 2026. It is **not normative**. What a model means is defined in [lpmn-metamodel.md](lpmn-metamodel.md), [lpmn-notation.md](lpmn-notation.md), [lpmn-expressions.md](lpmn-expressions.md) and [lpmn-runtime.md](lpmn-runtime.md), and the messages in [lpmn-api.md](lpmn-api.md). If this document disagrees with them, they are right.

| You want to | Read |
| --- | --- |
| run a course: a test, a simulation, an experiment | [§2](#2-quick-start) and [§3](#3-the-local-engine) |
| build an application that keeps courses in its own database | [§4](#4-your-own-storage-courseapi) |
| check or inspect models | [§5](#5-models) |
| handle errors | [§6](#6-errors) |
| connect another system to an engine that runs as a server | [lpmn-adapters.md](lpmn-adapters.md) |
| work on the engine itself | [lpmn-engine-internals.md](lpmn-engine-internals.md) |

## 1. Which one to use

| | `LocalEngine` | `CourseApi` |
| --- | --- | --- |
| Is | a whole engine in your program: models, many courses, deadlines, files | one course in memory |
| You call | the methods of a client, the same as for a server | `submit` with messages in the form of JSON |
| Time | the engine deals with every deadline | you say when time has passed |
| Storage | in memory or in a file, by itself | you store the state, the events and the receipts |
| Use it | **unless you have a reason not to** | if courses must be in your own database |

Both need Python 3.13 or later and PyYAML. They are **not an installable package** yet, so `src/engine` must be on the import path. From the repository root:

```bash
uv sync
PYTHONPATH=src/engine uv run python my_program.py
```

The Python examples of this document are one program: each uses what the ones before it defined. `# →` shows the value of the expression before it. The tests run them all.

## 2. Quick start

`course.yaml` is a model: one lecture, a service that prepares a sandbox, an exercise with a time limit for each learner, a grade, and a choice.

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

This program runs a course of it from beginning to end:

```python
from lpmn_local import LocalEngine

engine = LocalEngine(start="2027-01-11T09:00:00Z")
me = engine.client()
me.save_model(open("course.yaml").read())
me.start("c-1", "sqlCourse", {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]})

me.work(activity="lecture")[0].complete(by="T")
me.serve_once(lambda work: {"ready": True}, "SERVICE")          # the sandbox
me.work(activity="solve")[0].complete({"query": {"rows": 12, "content": "urn:store:1"}}, by="L1")
engine.advance("2d")                                            # L2 hands in nothing, and runs out of time
for work in me.work(activity="grade"):
    work.complete({"points": 0.8 if work.member == "L1" else 0.3}, by="T")
me.work(kind="CHOOSE")[0].complete({"option": "finish"}, by="T")

course = me.course("c-1")
course["status"]                                                # → 'COMPLETED'
course["state"]["members"]["L1"]                                # → {'score': 0.8, 'mastery': {'sqlSelect': 0.8}}
```

There is no server, token or configuration file. The [deployment rules](lpmn-api.md#default-rules) are left out too, so all work comes to this program. By default the trainer completes what a trainer takes part in, such as the lecture ([API §8](lpmn-api.md#completion-policy)).

## 3. The local engine

```text
LocalEngine(path=None, config=None, start=None)
```

| Parameter | Meaning | If left out |
| --- | --- | --- |
| `path` | the file that keeps models and courses | in memory, lost at the end |
| `config` | the text of an [engine configuration](lpmn-api.md#7-engine-configuration) | one adapter, `local`, that may do everything |
| `start` | the time at the beginning, as ISO 8601 text or `datetime`. Time then stands still, and moves only by `advance` | the time of this computer |

| Member | Does |
| --- | --- |
| `client(adapter=None)` | the client of an adapter. Without a name if there is only one |
| `now` | the time, a `datetime` in UTC |
| `advance(to=None)` | moves time, and returns it |
| `close()`, or `with` | closes the file |

### Asking and answering

`client()` gives the `Client` of [lpmn_client.py](../src/engine/lpmn_client.py), the one that [adapters](lpmn-adapters.md) use with a server. So a program can later work with a server: only the line that makes the client changes.

| Method | Does |
| --- | --- |
| `save_model(model, rules=None)` | saves a model, as a new version if it has changed |
| `start(course, model, people, version=None, members=None, attributes=None, inputs=None)` | starts a course. `members` and `attributes` are the provided attributes of people and of the course |
| `enrol(course, person, roles, attributes=None)` | adds a person |
| `work(course=None, kind=None, activity=None, performer=None)` | the open work, as a list |
| `course(course)`, `courses()`, `model(name, version=None)`, `models()` | what the engine knows, as dictionaries ([API §2](lpmn-api.md#2-interfaces)) |
| `events(after=None, limit=None)` | what has happened ([API §6](lpmn-api.md#6-events)). `after=0` gives all that was not deleted |
| `serve_once(function, kind)` | lets a function do all open work of the kind `AGENT`, `SERVICE` or `GENERATE` |
| `follow_once(function)` | passes each new event to a function |

Work has the [keys of a work item](lpmn-api.md#the-keys) as attributes, and is answered with `complete(outputs, by)`, `contribute(outputs, by)` or `fail(code, message, by)`:

```python
me.start("c-2", "sqlCourse", {"TRAINER": ["T"], "LEARNER": ["L1"]})["status"]           # → 'ACCEPTED'
lecture = me.work("c-2")[0]
lecture.kind, lecture.activity, lecture.completeBy              # → ('PERFORM', 'lecture', ['T'])
lecture.performers                                              # → {'TRAINER': ['T'], 'LEARNER': ['L1']}
```

What the engine does not accept is an exception, and changes nothing. A refused start or enrolment has all problems, by path:

```python
from lpmn_client import Refused

def refusal(call, *arguments, **named):
    try:
        call(*arguments, **named)
    except Refused as e:
        return e

e = refusal(lecture.complete, by="L1")
e.code, e.message                                               # → ('NOT_ALLOWED', 'L1 may not complete lecture#1')
e = refusal(me.start, "c-3", "sqlCourse", {"LEARNER": ["L1"], "GUEST": ["G"]})
e.code, e.details
# → ('INVALID_VALUE', {'problems': {'people.GUEST': 'unknown role GUEST', 'people.TRAINER': 'main needs 1..1 TRAINER, not 0'}})
```

### Time

All that is due takes effect before the engine answers anything, so there is nothing to call when a deadline passes. `advance` takes a duration, a moment, or nothing: then time goes to the next moment at which something happens by itself.

```python
lecture.complete(by="T")["status"]                              # → 'ACCEPTED'
me.serve_once(lambda work: {"ready": True}, "SERVICE")          # → 1
solve = me.work("c-2")[0]
engine.now.isoformat(), solve.dueAt                             # → ('2027-01-13T09:00:00+00:00', '2027-01-15T09:00:00Z')
engine.advance("1d").isoformat()                                # → '2027-01-14T09:00:00+00:00'
engine.advance().isoformat()                                    # → '2027-01-15T09:00:00+00:00'
refusal(solve.complete, by="L1").details                        # → {'reason': 'TIMED_OUT'}
```

Time never goes back: asking for that raises `ValueError`. Without `start` the engine uses the time of the computer, and `advance` puts it ahead of that.

### A file

With `path`, everything is kept in a file, and the next run goes on from there. The time that `advance` reached is kept too. One program at a time can use the file; it can also be the store of a [server](../src/engine/README.md#running-it) later.

```python
with LocalEngine("courses.db", start="2027-01-11T09:00:00Z") as first:
    first.client().save_model(open("course.yaml").read())
    first.client().start("c-1", "sqlCourse", {"TRAINER": ["T"], "LEARNER": ["L1"]})

again = LocalEngine("courses.db")
[w.id for w in again.client().work()]                           # → ['lecture#1']
again.close()
```

### Several adapters

To try out an adapter, or permissions, give a configuration, and rules that send the work to the adapters. Each client then sees only its own work, and may do only what its adapter may:

```python
several = LocalEngine(config="""
adapters:
  console: { authors: true, manages: true }
  sandboxes: {}
""", start="2027-01-11T09:00:00Z")
console, sandboxes = several.client("console"), several.client("sandboxes")
rules = """
course: main
routes:
  - { kind: SERVICE, to: sandboxes }
  - { to: console }
"""
console.save_model(open("course.yaml").read(), rules)["status"]                         # → 'ACCEPTED'
console.start("c-1", "sqlCourse", {"TRAINER": ["T"], "LEARNER": ["L1"]})["status"]      # → 'ACCEPTED'
console.work()[0].complete(by="T")["status"]                    # → 'ACCEPTED'
[w.activity for w in console.work()], [w.activity for w in sandboxes.work()]            # → ([], ['prepare'])
refusal(sandboxes.enrol, "c-1", "L2", ["LEARNER"]).code         # → 'NOT_ALLOWED'
```

## 4. Your own storage: `CourseApi`

`lpmn_engine.CourseApi` executes one course at a time in memory. It has **no clock, threads, network or files**. The program that uses it, the *host*, passes commands and the time, and reads what is open. The same commands at the same times always give the same execution.

Messages are dictionaries that can be written as JSON. Their full definition is in the API: [work items](lpmn-api.md#3-the-work-item), [commands and receipts](lpmn-api.md#4-commands), [events](lpmn-api.md#6-events).

```python
import json
from lpmn_engine import CourseApi, ModelError, check_model, load_model

TEXT = open("course.yaml").read()
model, issues = check_model(TEXT)
issues                                                          # → []
```

### Starting the course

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

By default the trainer completes what a trainer takes part in ([below](#who-may-complete-the-work)):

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

### What the host must do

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
| `work.fail` | `work`, `actor` | **`code`**, `message`. Not for the work of people, nor for choices |

- `work` and `actor` are `{"id": "..."}`. The `ref` form of the API is resolved by the gateway and does not exist here; neither do `work.link`, `person.link` and `model.save`.
- `actor` is needed for `PERFORM` and `CHOOSE`. For `AGENT` it is the name of the agent profile, and may be left out if there is only one.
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
| `model`, `course_id`, `engine` | | the model, the name, and the [`Engine`](lpmn-engine-internals.md#1-engine) underneath |

### `work(kind=None, activity=None, performer=None) → dict`

The open work items, as `{"seq": ..., "items": [...]}`. The filters are combined. `kind` is `PERFORM`, `AGENT`, `SERVICE`, `GENERATE` or `CHOOSE`; `performer` is the id of a person who takes part.

```python
other = CourseApi(model, "c-2027-02")
other.submit(start, "2027-01-11T09:00:00Z")["status"]           # → 'ACCEPTED'
item = other.work(performer="L1")["items"][0]
item["kind"], item["performers"]                                # → ('PERFORM', {'TRAINER': ['T'], 'LEARNER': ['L1']})
item["completeBy"]                                              # → ['T']
```

Every item has the same [keys](lpmn-api.md#the-keys), but `refs` and `people` are added by the gateway. A performer may only take part: whether they may complete the work is in `completeBy`. `accepts` has a JSON Schema for each output, from which a form can be built.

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

All are dataclasses. Every node has `name`, `title` and `description`. Attributes that hold an expression have its parsed tree ([internals §3](lpmn-engine-internals.md#3-expressions-and-types)), durations are `timedelta`, and what is left out is `None` or empty.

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

## 6. Errors

| Exception | Is a | Raised by | Means |
| --- | --- | --- | --- |
| `lpmn_client.Refused` | `Exception` | the methods of a client that send a command | the engine refused it. Has `code`, `message`, `details`, and `ended` if the work or its course is over |
| `lpmn_client.RequestError` | `Exception` | the methods of a client | the request itself is wrong, for example a course that does not exist, or a query that the adapter may not make. Has `status` and, for some, `code` |
| `lpmn_client.Unavailable` | `Exception` | the same | the engine failed: the store cannot be written, or an unexpected error has occurred in the course. Has `command_id` |
| `ValueError` | | `LocalEngine`, `client`, `advance` | a time or a name that is wrong, or an engine that is closed |
| `lpmn_config.ConfigError` | `ValueError` | `LocalEngine` | the configuration is wrong |
| `lpmn_store.StoreError` | `RuntimeError` | `LocalEngine`, `advance` | the file is in use or damaged, or cannot be written |
| `ModelError` | `ValueError` | `load_model`, `read_model`, `read_fragment`, `load_yaml` | the model is not valid; see `issues` |
| `ValueError` | | `CourseApi(...)`, `submit`, `tick`, `events` | a mistake of the host: a wrong completion policy, a time that is not ISO 8601, a position that is no longer in memory |
| `snapshot.SnapshotError` | `ValueError` | `restore`, `save` | the document cannot be read, or the state cannot be saved |

`CourseApi.submit` does not raise an exception for a refused command: it returns a receipt.

An error **inside the course** is none of these. If an expression of the model cannot be evaluated or a service fails, the command is accepted, and the activity's `onError` runs. Without one the process fails, and `course()["error"]` says why.

Any other exception of `CourseApi` is a bug of the engine. The object may then be half changed: discard it, and restore the last saved state.

## 7. Limits

- A `CourseApi` is one course. It, and a client, are used by one thread at a time.
- In a `CourseApi`, events and receipts stay in memory until `take_events()`.
- A text is at most 1 MiB, and is nested at most 60 deep. An expression has at most 10,000 characters.
- `save()` writes the whole state each time, not a difference.
- Pausing, cancelling or changing a running course is not possible. What else is missing is in the [README of the engine](../src/engine/README.md#not-covered).
