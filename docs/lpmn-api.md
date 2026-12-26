# LPMN Engine API

How an LPMN engine is connected to the systems around it: an LMS, a chat tool, a grader, an AI agent, a records system such as alm.

**Status:** working draft, Dec 2026. Normative for the APIs and interfaces used to implement an LPMN engine and to integrate it with other systems. The engine side, the gateway, its HTTP binding and one adapter, the trainer console, are implemented in [src/engine](../src/engine/README.md). It builds on [lpmn-runtime.md](lpmn-runtime.md). Decisions are in [§11](#11-decisions).

## 1. The idea

A running course only ever waits for two things: **time**, and **someone or something outside to do a piece of work**. So the API has one central concept, the **work item**. The engine publishes work items, and outside systems answer them.

```text
 external system ◄──► adapter ◄──────► gateway ◄──────► engine
                      translates       connects         decides
                      one per system   one, shared      one, pure
```

| Part | Does | Does not |
| --- | --- | --- |
| **Adapter** | turns one system's events into commands, and work items into that system's tasks | keep LPMN state, retry, or decide anything about the course |
| **Gateway** | matches references, holds early events, removes duplicates, routes, checks permissions, runs the clock | know any system's formats, or the meaning of a model |
| **Engine** | executes the model, and applies the completion policy (§8) | know that adapters, systems or routes exist |

The adapter is meant to be small: connecting a new system takes a translation, not a distributed-systems project. Everything hard is solved once, in the gateway.

### What "agnostic" means here

| Agnostic to | How |
| --- | --- |
| the external system | its names and formats stay in its adapter; its ids are opaque strings everywhere else. Test: replacing one LMS with another changes one adapter and the routes, nothing else |
| the transport | the contract is JSON messages. HTTP, a queue, webhooks or a function call are bindings (§9) |
| who does the work | a person, an agent, a service and a fragment generator get the same work item and answer with the same commands |
| the engine | nothing here depends on the Python engine |
| the subject | activities, outputs and artifact types come from the model, as data |

## 2. Interfaces

Adapters talk only to the gateway:

| Interface | Operation | Purpose |
| --- | --- | --- |
| **Commands** (in) | `submit(command) → receipt` | answer work, link references, start a course |
| **Events** (out) | `events(after, limit?) → event[]` | the adapter's own ordered feed, read from a position; at most `limit` events |
| **Queries** | `work(filter)`, `course(course)` | what is open now, if wanted only of one `course`, `kind`, `activity` or `performer`; the current state |
| | `models()`, `model(name, version?)` | the stored models; the texts of one, its versions, and what starting a course from it needs (roles, provided attributes, inputs) |

Queries return the feed position (`seq`) they are valid for. An adapter that starts late, or has lost its place, queries first and then follows the feed from there.

The gateway uses the same three on the engine, with three differences: work is always named by its id, the host passes the time, and there is one feed per course instead of one per adapter. Models are the gateway's business: the engine is given the model of each course.

### The state of a course

`course(course)` also gives, for dashboards and the trainer console:

- `competences`: the competences of the course's model version, in model order, so a mastery not
  yet written shows as missing rather than unknown.
- `progress`: every activity of the root process and of the processes it calls, in the order of the
  text, with how many of its instances have started and ended, and whether more can start.
  Activities of generated fragments are not listed; their adaptive activity is.
- `runs`: the process instances that are running, other than the root, with their inputs and the
  outputs written so far.
- `artifactTypes`: the artifact types of the course's model version, in model order, so a view can
  show an attribute that has no value yet.
- `artifacts`: every artifact recorded in the course (runtime §1.7), in the order recorded, which a
  restore keeps. Each is written as in `uses` (§3).

`progress` describes the course as it is. A jump back (runtime §4.10) can make an activity that was
`COMPLETED` `OPEN` again.

Example of an answer:

```json
{
  "seq": 41, "course": "c-2027-01", "model": "sqlCourse", "version": 3,
  "status": "RUNNING", "error": null, "now": "2027-01-12T18:03:11Z", "nextWakeup": "...",
  "people": { "TRAINER": ["T"], "LEARNER": ["L1", "L2"] },
  "outputs": {},
  "state": { "course": {}, "members": { "L1": { "mastery": { "sql_select": 0.4 } } }, "groups": {} },

  "competences": [ { "name": "sql_select", "title": "Writing SELECT queries" } ],

  "progress": [
    { "activity": "lecture",  "title": "Lecture", "process": "introSql", "depth": 0,
      "status": "COMPLETED", "runs": { "started": 1, "open": 0, "completed": 1, "timedOut": 0, "failed": 0, "cancelled": 0 } },
    { "activity": "practice", "title": "Practice", "process": "introSql", "depth": 0,
      "status": "OPEN",      "runs": { "started": 2, "open": 1, "completed": 1, "timedOut": 0, "failed": 0, "cancelled": 0 } },
    { "activity": "solve",    "title": "Solve",    "process": "exercise", "depth": 1,
      "status": "OPEN",      "runs": { "started": 1, "open": 1, "completed": 0, "timedOut": 0, "failed": 0, "cancelled": 0 } },
    { "activity": "remedial", "title": "Remedial", "process": "introSql", "depth": 0,
      "status": "SKIPPED",   "runs": { "started": 0, "open": 0, "completed": 0, "timedOut": 0, "failed": 0, "cancelled": 0 } }
  ],

  "runs": [
    { "process": "exercise", "calledBy": "practice#2", "member": "L2", "group": null,
      "inputs": { "dataset": "urn:store:12" }, "outputs": { "score": null } }
  ],

  "artifactTypes": [ { "name": "Query", "title": "SQL query", "attributes": ["correct"] } ],
  "artifacts": [
    { "artifact": "Query#1", "type": "Query", "attributes": { "correct": false }, "authors": ["L2"],
      "agents": [], "activity": "solve", "createdAt": "2027-01-12T17:40:00Z", "previous": null,
      "content": "urn:store:31" },
    { "artifact": "Query#2", "type": "Query", "attributes": { "correct": true }, "authors": ["L2"],
      "agents": [], "activity": "solve", "createdAt": "2027-01-12T18:01:00Z", "previous": "Query#1",
      "content": "urn:store:32" }
  ]
}
```

| Key | Meaning |
| --- | --- |
| `competences[]` | `name`, `title` (null if the model gives none) |
| `progress[].process`, `depth` | the process the activity belongs to; 0 for the root process, +1 for each `calls`. A process called by several activities is listed once, under its first caller in text order; its counts include the instances of every call |
| `progress[].status` | `NOT_REACHED`: none started, one can still start. `OPEN`: one started, and one is open or more can start. `COMPLETED`: one started, none open, none can start. `SKIPPED`: none started and none can start |
| `progress[].runs` | instance counts. `started` = `open` + the four reasons of `work.closed` (§6). An instance waiting for an agent is `open` |
| `runs[]` | `calledBy` is the instance id of the calling activity; values are written as in the other queries |
| `artifactTypes[]` | `name`; `title` (null if the model gives none); `attributes`: the declared attribute names, in model order |
| `artifacts[]` | `artifact` (the id), `type`, `attributes` (values as in the other queries), `authors`, `agents` (agent profiles), `activity` (its name), `createdAt`, `previous` (the id of the artifact it revises, or null), `content` (null if none), and `agentId` only when the external system gave one. The runtime record without `producedIn`. A model without artifact types gives two empty lists |


**Can still start.** An activity *can still start* while the course is running and a live part of it
can still reach the activity:

| Live part | Reaches |
| --- | --- |
| a sequence at position *i* | the nodes at positions ≥ *i*, and what they contain (runtime §3.2) |
| an `if` | the branch its condition chose (runtime §3.2) |
| a choice not yet made / made | every branch / the branch chosen (runtime §1.4, runtime §3.2) |
| a parallel block | its branches that have not ended (runtime §3.2) |
| a `forEach` | its body, while runs are running or still to start (runtime §3.3) |
| a `repeat` | its body, until the block ends |
| an activity with `calls` or `adaptive` that is running | the process it runs (runtime §4.7) |

A node before a sequence's position is not reachable: a jump (runtime §3.6) can make it reachable again only
once the jump happens, and then its status changes (runtime §4.10). In an ended course nothing can start.

## 3. The work item

```json
{
  "id": "writeOwnPrompt#7",
  "course": "c-2027-01",
  "kind": "PERFORM",
  "activity": "writeOwnPrompt",
  "title": "Write your own prompt",
  "attempt": 2,
  "member": "L3",
  "group": null,
  "performers": { "LEARNER": ["L3"] },
  "completeBy": ["L3"],
  "uses": [{ "artifact": "DemoTranscript#1", "type": "DemoTranscript", "content": "urn:store:8812" }],
  "accepts": {
    "prompt": { "type": "BusinessPrompt", "required": true, "schema": { "type": "object" } }
  },
  "openedAt": "2027-01-11T10:40:00Z",
  "dueAt": null,
  "refs": ["assignment-42/attempt-2/user-7"],
  "people": { "L3": "user-7" }
}
```

`accepts` is a JSON Schema per output, derived from the model, so an adapter can build a form or check a payload without knowing LPMN. (The schema above is shortened, and so is the item: [below](#the-keys) are all its keys.) `outputs` has what was handed in so far, and `state`, for agents, that of the work's member and group, and of the course (runtime §3.4.2). `agents` lists the agent profiles of the activity, and `capabilities` gives the capabilities of each, and of the generator for `GENERATE`, so that the external system can choose the right agent. `refs` holds the references this adapter has linked to the work, and `people` those it has linked to the people in it (§5). Both are as they are when the item is read, also in an old event. `completeBy` lists who may complete it under the engine's policy (§8), so an adapter shows the button only to them.

| `kind` | Opened when | Who may answer | `accepts` |
| --- | --- | --- | --- |
| `PERFORM` | an activity with performers is running | the performers the policy allows | the activity's outputs |
| `AGENT` | an activity with only agents is running | an assigned agent | the activity's outputs |
| `SERVICE` | an `invokes` activity is running; `input` holds the arguments | the routed adapter | the service's outputs |
| `GENERATE` | an adaptive activity needs a fragment, once per fragment; `input` holds goals, constraints, performers, and as `state` the paths of `adaptive.reads`, or all the activity sees (runtime §3.8) | the routed adapter | `process`: an LPMN process |
| `CHOOSE` | a choice is open | a chooser | `option`: one of the labels |

- An activity waiting for a room or an agent is not open, so it has no work item yet.
- `dueAt` is the earliest of the activity's `timeout` and those of the blocks (completion `timeout`) and calls around it.
- An activity with `calls` has no work item; the activities inside it do.

### The keys

Every item has all of these keys, whatever its `kind`. One that does not apply has the empty value.

| Key | Empty value | Applies to |
| --- | --- | --- |
| `id`, `course`, `kind`, `activity`, `title`, `description`, `attempt`, `openedAt`, `accepts` | – | all; `title` and `description` are `null` if the model gives none |
| `member`, `group`, `dueAt` | `null` | all, if there is one |
| `performers`, `people` | `{}` | all, if there are any |
| `refs`, `uses`, `resources` | `[]` | all, if there are any |
| `agents` | `[]` | all but `CHOOSE` |
| `capabilities` | `{}` | all but `CHOOSE` |
| `completeBy` | `[]` | `PERFORM`, `AGENT`, `CHOOSE` |
| `contributeBy`, `doneBy` | `[]` | `PERFORM`, `AGENT` |
| `outputs` | `{}` | `PERFORM`, `AGENT` |
| `service` | `null` | `SERVICE` |
| `input` | `null` | `SERVICE`, `GENERATE` |
| `state` | `null` | `AGENT` |

Items in events that were stored before 23 Dec 2026 lack the keys that did not apply to them.

An id in a schema is marked with `x-lpmn-type`: `Human`, `Group`, `Artifact` or a type of artifact. An adapter can then offer a choice of people or of the artifacts in `uses`.

## 4. Commands

```json
{
  "id": "evt-99812",
  "type": "work.complete",
  "work": { "ref": "assignment-42/attempt-2/user-7" },
  "actor": { "ref": "user-7" },
  "occurredAt": "2027-01-12T18:03:11Z",
  "data": { "outputs": { "prompt": { "task": "SOCIAL_POST", "fictionalDataOnly": true, "content": "urn:store:9001" } } }
}
```

| Type | Meaning |
| --- | --- |
| `work.contribute` | hand in some outputs; the work stays open. Handing one in again replaces it. Only for `PERFORM` and `AGENT` |
| `work.complete` | hand in any remaining outputs and say it is done, in one step. **The work is complete when the engine accepts this command** |
| `work.fail` | the work cannot be done: `{ code, message }`. Not for `PERFORM` or `CHOOSE`. Sent only after the adapter's own retries, because the activity's `onError` runs at once |
| `work.link` | "this work item is my `<ref>`" (§5) |
| `person.link` | "this person is my `<ref>`" (§5) |
| `model.save` | save a model with its deployment rules, or with the default rules, as a new version (see below) |
| `course.start` | the model, people by role, provided attributes, inputs |
| `course.enrol` | add a person to the root process |

`work` and `actor` take either the LPMN id, `{ "id": "L3" }`, or the adapter's own reference, `{ "ref": "user-7" }`. A command that names work by its id, or a course, also has `"course": "c-2027-01"`; a reference already tells the course. `work.link` has `data: { ref }`, and `person.link` has `data: { person, ref }`. `id` is the external event's own id. `occurredAt` is when it happened there; if left out, it is when it arrived. Pausing and cancelling a course, and correcting a provided attribute (`person.correct`), are reserved names: they are not defined yet.

**Actor.** It says who did the work, so the work of people always needs it. It may be left out of `work.contribute`, `work.complete` and `work.fail` when the work is of the kind `AGENT` and has exactly one agent profile: that profile is then the actor, also in the events. With several profiles, leaving it out is `INVALID_COMMAND`. `SERVICE` and `GENERATE` need no actor.

**Agents.** A profile only says what kind of agent the work needs. `work.contribute`, `work.complete` and `work.fail` may therefore name the agent that did it, with `"agent": "<its identifier>"` beside `actor`; for a `GENERATE` item, it is the agent that generated the process. It is opaque, at most 200 characters, and has no effect on permission or execution. The engine records it as `agentId` (runtime §1). On work that is not done for an agent profile it is `INVALID_COMMAND`.

**Models.** `model.save` has the YAML texts of the model and of its deployment rules (§8):

```json
{ "id": "save-17", "type": "model.save",
  "data": { "model": "model: sqlCourse\n...", "rules": "course: introSql\n..." } }
```

A model is stored under the name in `model:`, as version 1, 2, 3, and so on. A version is the two texts exactly as received; it never changes and is never deleted. The receipt says what was saved, and has the warnings:

```json
{ "command": "save-17", "status": "ACCEPTED",
  "model": { "name": "sqlCourse", "version": 3, "new": true }, "warnings": [] }
```

`rules` may be left out. The gateway then makes the [default rules](#default-rules) (§8) and stores them as if they had been sent. Only in this case the receipt has their text:

```json
{ "command": "save-18", "status": "ACCEPTED",
  "model": { "name": "sqlCourse", "version": 4, "new": true }, "warnings": [],
  "rules": "course: introSql\nroutes:\n  - { to: \"course-designer\" }\n" }
```

If both texts equal those of the latest version, nothing is saved: `new` is false and `version` is that one. `course.start` names the model, and a version if it is not to be the latest. A course keeps the version it was started from:

```json
{ "id": "start-4", "type": "course.start", "course": "c-2027-01",
  "data": { "model": { "name": "sqlCourse", "version": 2 }, "people": { "TRAINER": ["T"], "LEARNER": ["L1", "L2"] } } }
```

**Course names** are chosen by whoever starts the course, and are never used again, even after the operator has deleted the course. They must not identify a person.

**Receipt.** Every command gets one, with status `ACCEPTED`, `REFUSED` or `HELD`:

```json
{ "command": "evt-99812", "status": "REFUSED", "code": "CLOSED", "message": "the work timed out" }
```

`HELD` means the gateway keeps the command, at the latest until the time in `until`, and will send the final receipt later, as a `command.settled` event. An adapter never has to retry because of timing. A refused command changes nothing in the course, and stays refused: to try again, for example with a missing output, send a new command with a new `id`.

| `code` | Meaning |
| --- | --- |
| `NOT_OPEN` | it was held, and no matching work opened in time (§5) |
| `CLOSED` | the work has ended; `reason` as in `work.closed` |
| `STALE` | it happened before the attempt its reference now points to (§5) |
| `REF_IN_USE` | the reference already names other open work |
| `INCOMPLETE` | required outputs are missing; lists them |
| `INVALID_VALUE` | a value does not fit `accepts`; lists the problems |
| `INVALID_FRAGMENT` | the generated process breaks a rule; lists them. The item stays open for another try |
| `INVALID_MODEL` | the model breaks a rule or cannot be read; lists every problem |
| `INVALID_RULES` | the deployment rules are wrong, name an unknown adapter, or leave work without a route; or they were left out where default rules cannot be made (§8); lists the problems |
| `UNKNOWN_MODEL` | there is no such model or version |
| `NOT_ALLOWED` | this adapter, or this actor under the completion policy, may not do this |
| `INVALID_COMMAND` | the message itself is malformed |
| `ID_REUSED` | the same command id with different content |
| `NOT_STARTED`, `ALREADY_STARTED`, `COURSE_ENDED` | the course is not in a state for this command |

The problems of `INVALID_MODEL` and `INVALID_FRAGMENT` are `ValidationIssue`s of runtime §1.8, in `details.problems`: `{ "rule": "12.5", "severity": "ERROR", "element": "grading", "message": "...", "line": 41, "column": 9 }`. `line` and `column` are null for a fragment, which is sent as data. `course.start` can also be refused with `INVALID_MODEL` or `INVALID_RULES`: a stored version may no longer fit a newer engine, or may route work to an adapter that has been removed.

When `course.start` or `course.enrol` is refused with `INVALID_VALUE` because of people, attributes or inputs, `details.problems` has **all** the problems, by path, and `message` has them in one text:

```json
{ "command": "start-5", "status": "REFUSED", "code": "INVALID_VALUE",
  "message": "main needs 1..* LEARNER, not 0; T has no value for the provided attribute department",
  "details": { "problems": {
    "people.LEARNER": "main needs 1..* LEARNER, not 0",
    "members.T.department": "T has no value for the provided attribute department" } } }
```

| Command | Path | Problems |
| --- | --- | --- |
| `course.start` | `people.<role>` | unknown role; too few or too many people |
| | `members.<person>.<attribute>` | unknown attribute; missing or wrong value |
| | `course.<attribute>` | the same |
| | `inputs.<name>` | missing or wrong value |
| `course.enrol` | `person` | takes part already |
| | `roles.<role>` | unknown role; no place left |
| | `attributes.<attribute>` | unknown attribute; missing or wrong value |

A person's id can contain a dot, but the name of an attribute cannot: it is what follows the last dot. A message of the wrong form, such as `people` that is no object, is `INVALID_COMMAND`, without `problems`.

A wrong value from a `SERVICE` is different: runtime §3.9 makes it an error of the activity, so the command is accepted and `onError` runs.

## 5. References: connecting external events to work

An LMS reports *"attempt 2 of assignment 42 by user 7 was submitted"*. It knows nothing of `writeOwnPrompt#7`. The adapter connects the two by **linking its own reference** when the work opens:

```text
gateway → adapter   work.opened   writeOwnPrompt#7
adapter → LMS       create the assignment
adapter → gateway   work.link     writeOwnPrompt#7 = "assignment-42/attempt-2/user-7"
   ...
LMS → adapter       submitted: assignment 42, attempt 2, user 7
adapter → gateway   work.complete, ref "assignment-42/attempt-2/user-7"
```

The gateway stores the links, so the adapter keeps nothing.

- References are opaque strings, private to each adapter. Two systems may use the same one.
- One reference names at most **one open work item**. If one assignment serves many people, the reference includes the person.
- People are linked the same way, once, with `person.link`. A reference cannot be moved to another person. Use the system's opaque account id, never an email address.

**Events that come too early.** The LMS may report before the link exists, or a learner may submit before the course gets there. The gateway holds a command with an unknown reference and applies it when the reference is linked. After `holdEarly` (default 10 minutes, set per route) it is refused with `NOT_OPEN`. An unknown reference does not tell the route, so the gateway first holds for the longest time among the adapter's routes, and checks the right one when the link arrives. A command also waits for an `actor` whose reference is not linked yet. The default covers the delay of linking; a longer time lets learners work ahead, which is a teaching decision.

**Repeated work.** A retry or an iteration is a new work item, so it is best given a new reference. If the system cannot tell attempts apart, the reference may be linked again once the first item has closed. Then anything that happened before the new item opened is refused as `STALE`, so an old submission cannot count for the new attempt. The learner may also be faster than the adapter, and submit again before the new item is linked. The gateway then holds the command instead of refusing it as `CLOSED`, if the same activity is open again for the same member or group, and the adapter has not linked that item.

**Waiting for an external event in a model.** `wait` handles only time. To wait for something outside ("the ethics board has approved"), use an activity with `invokes`: its work item stays open until the answer comes, hours or weeks later, and `timeout` and `onError` already work. No new construct is needed.

## 6. Events

```json
{ "seq": 213, "type": "work.closed", "course": "c-2027-01", "time": "2027-01-12T18:03:12Z",
  "cause": "campus-lms/evt-99812", "data": { "work": "writeOwnPrompt#7", "reason": "COMPLETED" } }
```

| Group | Types | For |
| --- | --- | --- |
| **Work** | `work.opened`, `work.updated`, `work.closed` (`COMPLETED`, `TIMED_OUT`, `FAILED`, `CANCELLED`), `command.settled` | adapters that do work |
| **Facts** | `course.started`, `course.ended`, `person.enrolled`, `group.formed`, `artifact.produced`, `state.changed`, `evidence.recorded` | records, dashboards, alm |
| **Trace** | the other entries of the runtime log (§1.10): decisions, jumps, runs, expression errors | debugging, process mining |

- Every `work.opened` is followed by exactly one `work.closed`. On any reason but `COMPLETED`, the adapter withdraws the task in its system. `FAILED` also has a `code` and `detail`: an accepted `work.complete` can still end this way, when the result breaks an `ensure` rule of the model, so `ACCEPTED` alone does not mean the result was good.
- `course.started` has the name and version of the model.
- An event about work done for an agent profile has `agentId`, if the command gave the agent's identifier (§4).
- `cause` is the command that led to the event, with its adapter, so an external event can be traced to all its effects. It is null when a timer led to it.
- `work.opened` carries the whole work item, as it was when it opened.
- `state.changed` gives the old and new value, or for `+=` only what was `added`, so a growing set is not repeated each time.

## 7. Engine configuration

The model says what is done and by whom. It does not say which system is involved, or whose word ends the work. Two YAML texts beside it do:

| | Engine configuration (this chapter) | Deployment rules ([§8](#8-deployment-rules)) |
| --- | --- | --- |
| Says | which adapters exist, and what each may do | where the work of a model goes, and who may complete it |
| There is | one for the whole engine | one for each version of a model |
| Written by | the operator, never an adapter | whoever saves the model, with `model.save` (§4) |
| Takes effect | when the engine starts, for all courses | for courses started from that version |

They are separate so that saving a model can grant nothing: permissions are only in the engine configuration.

### Keys

The only key of the file is `adapters`. It maps the name of each adapter to its settings:

| Key | Values | If left out | Meaning |
| --- | --- | --- | --- |
| `authors` | `true`, `false` | `false` | may save models, and list and fetch them |
| `manages` | `true`, `false` | `false` | may start courses, enrol people and list courses; may list and fetch models |
| `observes` | a list of `facts` and `trace` | nothing | the groups of events (§6) it receives besides those of its own work. `facts` also allows the query `course` |
| `grace` | a duration | `0s` | how late it may deliver work that was done on time (see *Deadlines and grace*) |

An adapter without settings, `{}`, can still do the work that is routed to it.

### How to write it

1. Give each outside system one adapter, with a name of its own. The deployment rules use this name in `to`.
2. Add only the permissions that it needs. An adapter that only does work needs none.
3. Add `grace` only if the system delivers late and its clock can be trusted.

The smallest useful file has one adapter that does everything, as when a trainer works only with the console:

```yaml
adapters:
  trainer-console: { authors: true, manages: true, observes: [facts] }
```

With several systems, each has its own part:

```yaml
adapters:
  course-designer: { authors: true }                      # may save models
  campus-lms:      { grace: 2min }                        # only does work, and may deliver it late
  trainer-console: { manages: true, observes: [facts] }   # may start courses and enrol people
  tutor-service:   {}                                     # only does work
  alm:             { observes: [facts] }                  # does work, and follows the results
```

### Rules for the text

The engine does not start with a configuration that breaks one of these:

- There is at least one adapter.
- The name of an adapter is a text that is not empty and has no `/`, because `cause` (§6) is written `adapter/command`.
- There are no other keys, and no key is written twice.
- `authors` and `manages` are `true` or `false`. `yes` and `1` are not.
- `observes` is a list, also with one value: `[facts]`, not `facts`.
- A duration is one number with one unit, `s`, `min`, `h`, `d` or `w`, and at most 3650 days: `90s`, `2min`, `1.5h`. `1h30min` is not one.

The file has no tokens or passwords. How an adapter is authenticated is a matter of the transport (§9).

A change takes effect when the engine is started again. **An adapter cannot be removed while the rules of a running course name it:** the engine then does not start. Stored models that name it do not matter until a course is started from them, which is refused with `INVALID_RULES`.

### Permissions

- Only an adapter with `manages: true` may start a course or enrol people.
- Only an adapter with `authors: true` may save a model. Both kinds may list and fetch models.
- An adapter is authenticated by the transport. It may answer only work routed to it, and it vouches for the `actor` it names. The engine checks that the actor takes part in the work.
- An adapter sees only its own work items. Facts and trace contain learners' results, so `observes` grants them explicitly. The query `course` needs `observes: [facts]`.
- `uses` lists what this item's performers may see. An adapter must not show it to anyone else.
- Person ids are opaque, so no name or email needs to enter the engine or the gateway. Links replace the single `Human.externalId` of runtime §1.5, which cannot serve two systems.
- Content (texts, files) is passed by URI, never inside messages.

### Deadlines and grace

Arrival time decides whether work is on time. `grace` (default none) is for a system that delivers late: a command from it still counts if it arrives within the grace period and its `occurredAt` is not after the deadline.

For example, with `campus-lms: { grace: 2min }` and work due at 10:00:

| Happened | Arrived | Result |
| --- | --- | --- |
| 09:59 | 10:01 | counts |
| 10:00:30 | 10:01 | `HELD` until 10:02, then refused as `CLOSED` |
| 09:59 | 10:03 | refused as `CLOSED` |

- It applies only to deadlines of open work routed to that adapter.
- **The whole course pauses at that deadline** for the grace period, because a course has one clock. Other commands are `HELD` until it ends. So keep it to minutes.
- Setting it means trusting that system's clock.
- Afterwards the course continues as if the deadline had fired on time, so later waits are not shifted.

`grace` is for work that comes too late. For events that come too early, see `holdEarly` in §8.

## 8. Deployment rules

The deployment rules belong to one model, and are saved with each version of it (§4). They say which process is the course, which adapter gets each work item, and who may complete it.

### Keys

| Key | Values | If left out | Used by |
| --- | --- | --- | --- |
| `course` | the name of a process of the model: the root process | not allowed | gateway |
| `routes` | a list of routes | allowed only if the model has no work | gateway |
| `completion` | who may complete the work of people | the `TRAINER` completes it | engine |
| `agents` | for each agent profile, how many activities it does at once | no limit | engine |

A whole text:

```yaml
course: firstBusinessPromptWorkshop       # the root process
routes:                                   # the first match wins
  - { activity: writeOwnPrompt,           to: campus-lms, holdEarly: 7d }
  - { kind: GENERATE,                     to: tutor-service }
  - { to: trainer-console }               # everything else
completion:                               # for the engine
  default: TRAINER
  activities:
    annotateTranscript: { completeBy: ALL }
    explainChoices:     { completeBy: [TRAINER], contributeBy: [TRAINER, PEER_OWNER] }
agents: { grader: 5 }                     # for the engine: at most 5 activities at once; default: no limit
```

### How to write them

1. Name the root process in `course`.
2. Write a last route without conditions, to the adapter that takes everything else. This is often enough:

   ```yaml
   course: firstBusinessPromptWorkshop
   routes:
     - { to: trainer-console }
   ```

3. Above it, add a route for each kind of work, service or activity that goes to another system.
4. Add `completion` only for activities that someone other than the trainer completes.
5. Add `agents` only if an agent can do a limited number of activities at once.

### Routes

| Key | Values | If left out |
| --- | --- | --- |
| `kind` | a kind of work item (§3): `PERFORM`, `AGENT`, `SERVICE`, `GENERATE`, `CHOOSE` | any kind |
| `activity` | the name of an activity or a choice of the model | any |
| `service` | the name of a service of the model. Only `SERVICE` work has one | any |
| `to` | an adapter of the engine configuration | not allowed |
| `holdEarly` | a duration, as in §7; `0s` for none | `10min` |

- A route fits if **all** its conditions do.
- **The first route that fits wins.** So write the special ones first: a route below one without conditions is never used, and this is not reported.
- **All work must have a route.** If the model has an adaptive activity, this includes any work a generated fragment could add. Its activities have names that nobody knows yet, so only a route without `activity` is sure to fit them, and a last route without conditions is the simplest.

```yaml
routes:
  - { activity: finalQuiz, to: campus-lms, holdEarly: 0s }   # one activity; nothing may be handed in early
  - { service: plagiarismCheck, to: checker }                # one service, wherever it is called
  - { kind: AGENT, to: tutor-service }                       # all work of agents alone
  - { to: trainer-console }                                  # everything else
```

`holdEarly` is how long the gateway keeps a command that comes before its work is linked (§5). The default covers the delay of linking. A longer time, such as `7d`, lets learners work ahead.

### Completion policy

LPMN defines what happens when work completes, not who may say so: an activity often has a trainer and a learner together, and its output may be the learner's score. The engine therefore applies a policy to every `PERFORM` item. `completion` has a `default`, and exceptions by name in `activities`:

| Key | Values | If left out |
| --- | --- | --- |
| `default` | a role, or `ANY`: that role's people if the activity has any, otherwise any performer | `TRAINER` |
| `activities.<name>.completeBy` | a list of roles of the activity: any one person in them; `ANY`: any performer; `ALL`: every performer must send `work.complete` | the `default` |
| `activities.<name>.contributeBy` | a list of roles of the activity, or `ANY` | the same people as `completeBy` |

```yaml
completion:
  default: TRAINER                                  # one role, not a list
  activities:
    annotateTranscript: { completeBy: ALL }         # each of the pair says "done"
    explainChoices:                                 # the trainer decides, and a peer owner may hand in outputs
      completeBy: [TRAINER]
      contributeBy: [TRAINER, PEER_OWNER]
```

- The role is the one played *in that activity*, so in a peer review the learner acting as `TRAINER` completes it.
- With the default, a learner can neither hand in their own score nor end a lecture. Where a learner produces the work beside the trainer, as in `writeCardNow` of SCN04, a rule lets them.
- If nobody plays the roles of a rule, any performer may act, so the work can still end.
- Agents that assist people may hand in outputs but not complete.
- With `ALL`, earlier `work.complete` commands are accepted and the last one completes the work.
- `activities` can name only activities that people do: not a choice, and not an activity with `calls` or `adaptive`.

### Agents

`agents` limits how many activity instances a profile serves at once (runtime §3.4.2). An instance that finds no free agent waits.

```yaml
agents: { grader: 5, tutor: 20 }          # any other profile has no limit
```

Each key is an agent profile of the model, and each limit is an integer of at least 1.

### Default rules

If `model.save` has no `rules`, the gateway makes these, here for the root process `firstBusinessPromptWorkshop` and the adapter `course-designer`, which saves the model:

```yaml
course: firstBusinessPromptWorkshop
routes:
  - { to: "course-designer" }
```

- `course` is the only process that no other process of the model uses, in `calls` or as the `fallback` of an adaptive activity.
- **All work goes to the adapter that saves the model**, also if it cannot do it, for example because it only writes models. If another adapter is to do the work, send rules.
- They need no permission but `authors`, and are stored with the version like other rules.

The save is refused with `INVALID_RULES`

- if the model has no such process, or several. The message names the candidates. A process that only generated fragments call counts as one, because nothing in the model uses it;
- if the latest version of the model has other rules than default rules of the same adapter, because they would be lost. Send the rules again, or changed.

`rules` that is there but is not a text, such as `null`, is `INVALID_COMMAND`.

### When they are checked

The gateway checks the rules against the model and the engine configuration when they are saved, and again when a course is started. If anything is wrong they are refused with `INVALID_RULES`, and the receipt lists the problems. Common mistakes:

| Mistake | Instead |
| --- | --- |
| no last route without conditions, so some work has no route | add `- { to: <adapter> }` at the end |
| `to` names an adapter that is not in the engine configuration | correct the name, or ask the operator to add the adapter |
| `adapters` in the rules, to grant a permission | only the operator can, in the engine configuration (§7) |
| `completeBy: TRAINER` | roles are a list: `completeBy: [TRAINER]`. Only `ANY` and `ALL` are written alone |
| `completeBy` with a role that the activity does not have | use the roles in its `performers` |

To change the rules, save the model again with the new ones: this makes a new version. A running course keeps the version, and so the rules, it was started from.

## 9. Delivery rules

| Rule | Kept by | Why |
| --- | --- | --- |
| **Commands are idempotent by adapter and `id`.** The same id and content has no further effect and returns the current receipt | gateway and engine | external systems redeliver; the gateway may crash between sending and recording |
| **Commands of one course run one at a time**, each completely or not at all | engine | execution is deterministic |
| **Due timers fire before a command is applied** | gateway | a deadline means the same for every system |
| **Events are stored together with the state change** | engine | otherwise one can exist without the other |
| **Events are delivered at least once, in `seq` order.** Consumers skip a `seq` they have seen | gateway | a crash between receiving and saving |
| **Links, held commands and feed positions survive a restart.** Reading the feed after `seq` confirms everything up to it | gateway | a held submission is a learner's work |
| **Before creating something outside, check whether the work item already has a `ref`** | adapter | an event delivered twice must not create two assignments |

**Transport bindings.** The messages map directly to [CloudEvents](https://cloudevents.io): the adapter, `id`, `type` and `occurredAt` of a command, or the course, `seq`, `type` and `time` of an event, become the envelope, and the rest is `data`. Reading the feed is the base form; webhooks or a queue can push the same events. Over HTTP, for an adapter:

| Operation | Request |
| --- | --- |
| submit | `POST /commands` |
| follow | `GET /events?after={seq}&limit={n}`: at most `n` events, or all without `limit`. With `limit=0` it gives none, and only confirms everything up to `after` |
| open work | `GET /work?course=&kind=&activity=&performer=`: `performer` is the LPMN id of a person who takes part in the work |
| state, with `competences`, `progress` and `runs` (§2) | `GET /courses/{course}` |
| courses, for adapters that manage them | `GET /courses` |
| models, for adapters that manage courses or save models | `GET /models` |
| one model, its latest version or another | `GET /models/{name}?version={n}` |

Each adapter authenticates with its own bearer token. A receipt is always status 200, also when the command is refused. Other answers:

| Status | When |
| --- | --- |
| 400 | not JSON, or a wrong parameter |
| 401 | no valid token |
| 403 | a query this adapter may not make |
| 404 | unknown path, course or model |
| 411, 413 | no length, or a body over 1 MiB |
| 503 | the engine cannot store anything; send the command again with the same `id` |

**Deleted data.** The operator can delete an ended course with all its data; there is no command for it. An adapter is then told that the course does not exist, and the course's events are gone from the feeds. So `seq` may have gaps: it only grows, and no number is used twice. The content of a command that belongs to no course (`person.link`, a refused `course.start`, work whose reference was never linked) is erased once it is settled. Sent again, it is still recognised, and the receipt then has only `command`, `status` and `code`.

## 10. The same contract with different systems

| System | On `work.opened` | Sends |
| --- | --- | --- |
| **LMS** | creates the assignment and links it | a submission → `work.complete` |
| **Trainer console** | shows the task or choice. Built for LPMN, so it uses work ids and needs no links | scores, groups, choices |
| **AI grader** | runs the agent | `work.complete`, or `work.fail` |
| **Fragment generator** | generates | a process; on `INVALID_FRAGMENT`, a corrected one |
| **alm** | asks for a human decision. It also follows facts, for evidence and evaluations | the decision → `work.complete` |

### Checked so far

With automatic tests, in [src/engine/tests/](../src/engine/tests/):

- **Engine.** Every rule of runtime §3 and every refusal code of §4 has a test. 350 simulated courses (50 for each of the six scenarios, and 50 with generated fragments and AI agents) run through the JSON messages to the end.
- **Gateway.** Every rule of §5 and §7 to §9. In the simulated courses, half of the activities go to a simulated LMS that links late, delivers twice, and sometimes delivers after the deadline. Every command held was settled exactly once.
- **Restarts.** The same courses were restored from their saved state after every command, and gave the same events as a copy that was never interrupted. 1,000 simulated failures and 50 real kills of the program lost no accepted command, and repeated none.
- **HTTP.** A simulated LMS that knows only this document completes a course. 3,000 malformed models, fragments and messages were refused, and changed nothing.
- **Python client.** In 100 simulated courses, requests were lost before or after they arrived, or arrived twice, and adapters started anew: every submission counted exactly once. The older tests of the LMS scenarios and of the kills use it too.
- **Local engine.** The six scenarios and the one with generated fragments, played with the same commands at the same times inside a program and over HTTP, gave the same receipts, events and state.
- **Guides.** The Python examples and messages of [lpmn-adapters.md](lpmn-adapters.md), [lpmn-engine-library.md](lpmn-engine-library.md) and [lpmn-engine-internals.md](lpmn-engine-internals.md) are run by the tests.
- **Load.** 100 courses of 30 learners at once, on a laptop.

**The trainer console** has no automatic tests, and no trainer has used it. It was tried in a browser: SCN01 and SCN04 were played to the end only by filling in its forms, and a small model with a choice, a service, an agent and `completeBy: ALL`. So were refused starts and enrolments, whose messages appear at their fields.

Real external systems were **not** tried.

### What has to be built

| Part | Work |
| --- | --- |
| **Engine and gateway** | done. What they do not cover is in their [README](../src/engine/README.md#not-covered) |
| **HTTP binding** | done for one computer. Missing: TLS, and accounts for several trainers |
| **Adapters** | the trainer console is done, and a [client](../src/engine/lpmn_client.py) for adapters in Python. Then one per system |

## 11. Decisions

**Decided (16 Dec 2026):** systems connect through a small adapter each and one shared gateway. Adapters use their own references; addressing work by activity and member was dropped, because in SCN05 it matches several reviews at once.

| Question | Decision |
| --- | --- |
| On-time work that arrives late | arrival time decides, with an optional `grace` per adapter, off by default (§7) |
| Where models and rules live | models are saved through the API, as versions that never change. Who may do what is set by the operator, outside the API; routes and completion are saved with the model (§7, §8) (17 Dec 2026) |
| Which agent did the work | the external system may say so, with `agent`; the engine only records it (§4) (17 Dec 2026) |
| Who completes the work | not a matter for LPMN. Work is complete when the engine accepts `work.complete`; who may send it is engine policy (§8) |
| An agent fails | `onError` runs, with code `AGENT_FAILED`. Adapters retry first, and `check_v5.py` warns if there is no handler. Added to the v5 specification |
| Wrong enrolment data | not a matter for LPMN either: provided attributes stay fixed in the model's semantics (runtime §3.1). A correction would be an audited engine command that affects only later decisions; `person.correct` is reserved, not designed |
| What a dashboard shows of a course | `course` also gives `competences`, `progress` and `runs`, computed from the state, which is unchanged (§2) (20 Dec 2026) |
| What a view shows of the work produced | `course` also gives `artifactTypes` and every recorded `artifact`, in the form of `uses`. One query, so a view refreshed from it is never out of step with itself; a separate query would need a second request per refresh, and a view built from `artifact.produced` misses what came before it started (§2) (21 Dec 2026) |
| A model saved without rules | the gateway makes default rules, which name the only possible root process and send all work to the adapter that saves. Any adapter with `authors` may do this. Rules that someone wrote are never replaced by them (§8) (23 Dec 2026) |
| Work of one agent profile, sent without `actor` | the profile is the actor, since it can be no other. For the work of people `actor` stays obligatory, because it records who did it (§4) (23 Dec 2026) |
| The keys of a work item | the same for every kind, with an empty value for what does not apply, so an adapter needs no case for a missing key (§3) (23 Dec 2026) |
| Why a start or an enrolment is refused | all problems at once, by path in `details.problems`, so a form can show each at its field (§4) (23 Dec 2026) |
| Confirming events without reading more | `limit=0` on the feed. `limit` and the filter `performer` existed in the implementation, and are now part of the API (§2, §9) (23 Dec 2026) |

No decision is open.
