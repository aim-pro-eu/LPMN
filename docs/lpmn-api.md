# LPMN Engine API

How an LPMN engine is connected to the systems around it: an LMS, a chat tool, a grader, an AI agent, a records system such as alm.

**Status:** working draft, Dec 2026. Normative for the APIs and interfaces used to implement an LPMN engine and to integrate it with other systems. The engine side, the gateway, its HTTP binding and one adapter, the trainer console, are implemented in the [prototype](../src/engine/README.md). It builds on [lpmn-runtime.md](lpmn-runtime.md). Decisions are in [§10](#10-decisions).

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
| **Engine** | executes the model, and applies the completion policy (§7) | know that adapters, systems or routes exist |

The adapter is meant to be small: connecting a new system takes a translation, not a distributed-systems project. Everything hard is solved once, in the gateway.

### What "agnostic" means here

| Agnostic to | How |
| --- | --- |
| the external system | its names and formats stay in its adapter; its ids are opaque strings everywhere else. Test: replacing one LMS with another changes one adapter and the routes, nothing else |
| the transport | the contract is JSON messages. HTTP, a queue, webhooks or a function call are bindings (§8) |
| who does the work | a person, an agent, a service and a fragment generator get the same work item and answer with the same commands |
| the engine | nothing here depends on the Python prototype |
| the subject | activities, outputs and artifact types come from the model, as data |

## 2. Interfaces

Adapters talk only to the gateway:

| Interface | Operation | Purpose |
| --- | --- | --- |
| **Commands** (in) | `submit(command) → receipt` | answer work, link references, start a course |
| **Events** (out) | `events(after) → event[]` | the adapter's own ordered feed, read from a position |
| **Queries** | `work(filter)`, `course(course)` | what is open now; the current state |

Queries return the feed position (`seq`) they are valid for. An adapter that starts late, or has lost its place, queries first and then follows the feed from there.

The gateway uses the same three on the engine, with three differences: work is always named by its id, the host passes the time, and there is one feed per course instead of one per adapter.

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

`accepts` is a JSON Schema per output, derived from the model, so an adapter can build a form or check a payload without knowing LPMN. (The schema above is shortened.) Not shown: the activity's description and resources; `outputs` handed in so far; `contributeBy` and `doneBy`; and for agents, `state`: that of the work's member and group, and of the course (runtime §3.4.2). `agents` lists the agent profiles of the activity, and `capabilities` gives the capabilities of each, and of the generator for `GENERATE`, so that the external system can choose the right agent. `refs` holds the references this adapter has linked to the work, and `people` those it has linked to the people in it (§5). Both are as they are when the item is read, also in an old event. `completeBy` lists who may complete it under the engine's policy (§7), so an adapter shows the button only to them.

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
| `course.start` | model, root process, people by role, provided attributes, inputs |
| `course.enrol` | add a person to the root process |

`work` and `actor` take either the LPMN id, `{ "id": "L3" }`, or the adapter's own reference, `{ "ref": "user-7" }`. A command that names work by its id, or a course, also has `"course": "c-2027-01"`; a reference already tells the course. `work.link` has `data: { ref }`, and `person.link` has `data: { person, ref }`. `id` is the external event's own id. `occurredAt` is when it happened there; if left out, it is when it arrived. Pausing and cancelling a course, and correcting a provided attribute (`person.correct`), are reserved names: they are not defined yet.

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
| `NOT_ALLOWED` | this adapter, or this actor under the completion policy, may not do this |
| `INVALID_COMMAND` | the message itself is malformed |
| `ID_REUSED` | the same command id with different content |
| `NOT_STARTED`, `ALREADY_STARTED`, `COURSE_ENDED` | the course is not in a state for this command |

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
- `cause` is the command that led to the event, with its adapter, so an external event can be traced to all its effects. It is null when a timer led to it.
- `work.opened` carries the whole work item, as it was when it opened.
- `state.changed` gives the old and new value, or for `+=` only what was `added`, so a growing set is not repeated each time.

## 7. Deployment file

The model says what is done and by whom. It does not say which system is involved, or whose word ends the work. A **deployment file** beside it does:

```yaml
course: firstBusinessPromptWorkshop
adapters:
  campus-lms:      { grace: 2min }
  trainer-console: { manages: true, observes: [facts] }   # may start courses and enrol people
  tutor-service:   {}
  alm:             { observes: [facts] }
routes:                                   # the first match wins
  - { activity: writeOwnPrompt,           to: campus-lms, holdEarly: 7d }
  - { kind: GENERATE,                     to: tutor-service }
  - { to: trainer-console }               # everything else
completion:                               # for the engine
  default: TRAINER
  activities:
    annotateTranscript: { completeBy: ALL }
    explainChoices:     { completeBy: [TRAINER], contributeBy: [TRAINER, PEER_OWNER] }
```

The gateway does not accept a deployment file that leaves some work without a route. If the model has an adaptive activity, this includes any work a generated fragment could add, so a last route without conditions is the simplest.

**Completion policy.** LPMN defines what happens when work completes, not who may say so: an activity often has a trainer and a learner together, and its output may be the learner's score. The engine therefore applies a policy to every `PERFORM` item:

| Key | Values | If left out |
| --- | --- | --- |
| `completeBy` | a list of roles of the activity: any one person in them; `ANY`: any performer; `ALL`: every performer must send `work.complete` | the `default` |
| `contributeBy` | a list of roles, or `ANY` | the same people as `completeBy` |
| `default` | a role, or `ANY`: that role's people if the activity has any, otherwise any performer | `TRAINER` |

The role is the one played *in that activity*, so in a peer review the learner acting as `TRAINER` completes it. With the default, a learner can neither hand in their own score nor end a lecture. Where a learner produces the work beside the trainer, as in `writeCardNow` of SCN04, a rule lets them. If nobody plays the roles of a rule, any performer may act, so the work can still end. Agents that assist people may hand in outputs but not complete. With `ALL`, earlier `work.complete` commands are accepted and the last one completes the work.

**Permissions**

- Only an adapter with `manages: true` may start a course or enrol people.
- An adapter is authenticated by the transport. It may answer only work routed to it, and it vouches for the `actor` it names. The engine checks that the actor takes part in the work.
- An adapter sees only its own work items. Facts and trace contain learners' results, so `observes` grants them explicitly. The query `course` needs `observes: [facts]`.
- `uses` lists what this item's performers may see. An adapter must not show it to anyone else.
- Person ids are opaque, so no name or email needs to enter the engine or the gateway. Links replace the single `Human.externalId` of runtime §1.5, which cannot serve two systems.
- Content (texts, files) is passed by URI, never inside messages.

**Deadlines and grace.** Arrival time decides whether work is on time. `grace` (default none) is for a system that delivers late: a command from it still counts if it arrives within the grace period and its `occurredAt` is not after the deadline.

- It applies only to deadlines of open work routed to that adapter.
- **The whole course pauses at that deadline** for the grace period, because a course has one clock. Other commands are `HELD` until it ends. So keep it to minutes.
- Setting it means trusting that system's clock.
- Afterwards the course continues as if the deadline had fired on time, so later waits are not shifted.

## 8. Delivery rules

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
| follow | `GET /events?after={seq}` |
| open work | `GET /work?course=&kind=&activity=` |
| state | `GET /courses/{course}` |
| courses, for adapters that manage them | `GET /courses` |
| what starting and enrolling need: roles, provided attributes, inputs | `GET /model` |

Each adapter authenticates with its own bearer token. A receipt is always status 200, also when the command is refused. After 503 the adapter sends the command again with the same `id`.

## 9. The same contract with different systems

| System | On `work.opened` | Sends |
| --- | --- | --- |
| **LMS** | creates the assignment and links it | a submission → `work.complete` |
| **Trainer console** | shows the task or choice. Built for LPMN, so it uses work ids and needs no links | scores, groups, choices |
| **AI grader** | runs the agent | `work.complete`, or `work.fail` |
| **Fragment generator** | generates | a process; on `INVALID_FRAGMENT`, a corrected one |
| **alm** | asks for a human decision. It also follows facts, for evidence and evaluations | the decision → `work.complete` |

### Checked so far

**The engine side**, in [api.py](../src/engine/lpmn_engine/api.py), with tests:

- 300 simulated courses (50 per scenario) run through the JSON messages. In each, replaying the journal gave the same feed, sending every command again had no effect, and every opened item was closed exactly once.
- All five kinds of work, every refusal code of the engine, the completion policy, and 3,000 malformed commands, all refused without effect.

**The gateway**, in [lpmn_gateway.py](../src/engine/lpmn_gateway.py), with tests:

- Every rule of §5, §7 and §8 that is the gateway's, including `STALE`, restarts, a half-written store and a full disk.
- The same 300 courses, with half of the activities routed at random to a simulated LMS that links late, delivers twice, and sometimes delivers after the deadline. Every command held was settled exactly once, and replaying the store gave every adapter the same feed.

**The HTTP binding and the trainer console**, in [lpmn_server.py](../src/engine/lpmn_server.py) and [console/](../src/engine/console/app.js): the server has tests. The console was tried in a browser: SCN01 and SCN04 were played to the end only by filling in its forms, and a small model with a choice, a service, an agent and `completeBy: ALL`. It has no automatic tests, and no trainer has used it.

Real external systems were **not** tried.

### What has to be built

| Part | Work |
| --- | --- |
| **Engine** | done, except storing the journal, which is the host's part |
| **Gateway** | done as a library. Missing: changing a deployment file while courses run |
| **HTTP binding** | done for one computer. Missing: TLS, and accounts for several trainers |
| **Adapters** | the trainer console is done. Then one per system |

## 10. Decisions

**Decided (16 Dec 2026):** systems connect through a small adapter each and one shared gateway. Adapters use their own references; addressing work by activity and member was dropped, because in SCN05 it matches several reviews at once.

| Question | Decision |
| --- | --- |
| On-time work that arrives late | arrival time decides, with an optional `grace` per adapter, off by default (§7) |
| Who completes the work | not a matter for LPMN. Work is complete when the engine accepts `work.complete`; who may send it is engine policy (§7) |
| An agent fails | `onError` runs, with code `AGENT_FAILED`. Adapters retry first, and `check_v5.py` warns if there is no handler. Added to the v5 specification |
| Wrong enrolment data | not a matter for LPMN either: provided attributes stay fixed in the model's semantics (runtime §3.1). A correction would be an audited engine command that affects only later decisions; `person.correct` is reserved, not designed |

No decision is open.
