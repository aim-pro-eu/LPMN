# Writing an LPMN adapter

How to connect a system (an LMS, a chat tool, an AI agent, a records system) to a running LPMN engine, with code.

**Status:** guide, Dec 2026. It is **not normative**: the messages and their rules are defined in [lpmn-api.md](lpmn-api.md), and if this document disagrees with it, the API is right. The examples are in Python and use the client [lpmn_client.py](../src/engine/lpmn_client.py), which needs only the standard library. For other languages, [§7](#7-without-the-client-the-messages) has the messages themselves. The tests run every example.

| You want to | Read |
| --- | --- |
| know what an adapter must do, and what it can leave to the gateway | [§1](#1-what-an-adapter-does) |
| set up an engine to try the examples | [§2](#2-setting-up) |
| talk to the gateway | [§3](#3-the-client) |
| connect something that does work by itself: an agent, a grader, a service | [§4](#4-an-adapter-that-does-the-work-itself) |
| connect a system where people work, such as an LMS | [§5](#5-an-adapter-for-a-system-where-people-work) |
| follow the results of courses | [§6](#6-an-adapter-that-only-observes) |
| write an adapter in another language | [§7](#7-without-the-client-the-messages) |
| look up kinds of work and refusals | [§8](#8-reference) |
| check an adapter before using it | [§9](#9-checking-an-adapter) |

## 1. What an adapter does

An adapter is a small program between one outside system and the gateway. It translates in both directions:

```text
                 work items, events                 tasks, assignments, prompts
 gateway  ───────────────────────────►  adapter  ───────────────────────────►  outside system
          ◄───────────────────────────           ◄───────────────────────────
                 commands                           submissions, answers
```

The adapter always makes the call. The gateway never contacts it, so an adapter needs no public address, and what happens while it is off waits in its feed.

| The adapter | The gateway does this, so the adapter need not |
| --- | --- |
| turns a work item into a task of its system | decide which work goes to which system |
| turns an answer of its system into a command | remember which assignment is which work item |
| sends a command again if there was no answer (the client below does this) | recognise a command that comes twice |
| says when something happened | decide whether it was on time |
| withdraws a task when its work has ended | wait for work that is not open or not linked yet |

An adapter keeps **no state of the course**. If you find yourself storing what a learner has done, or what comes next, that belongs to the model.

There are three kinds, and each has an example below:

| Kind | Example | Method of the client | Section |
| --- | --- | --- | --- |
| does the work itself | AI grader, service, fragment generator | `serve` | §4 |
| passes the work to people elsewhere | LMS, chat tool | `follow_once`, `by_ref` | §5 |
| only observes | records system, dashboard | `follow` | §6 |

## 2. Setting up

The examples use one small course: each learner writes an essay in an LMS, and an AI agent grades it. If the agent fails, the trainer grades by hand.

`essay.yaml`, the model:

```yaml
# essay.yaml
model: essayCourse
agents:
  - { name: grader, capabilities: [grading] }
artifactTypes:
  - { name: Essay, attributes: [ { name: words, type: Int } ] }
state:
  member:
    - { name: essay, type: Essay | null }
    - { name: score, type: Real | null }
processes:
  - process: main
    roles: { TRAINER: 1, LEARNER: 1..* }
    sequence:
      - name: essays
        forEach: people(LEARNER)
        sequence:
          - activity: writeEssay
            title: "Write a short essay"
            type: EXERCISE
            performers: { LEARNER: member }
            outputs: [ { name: text, type: Essay } ]
            effects: [ member.essay = $output.text ]
          - activity: gradeEssay
            title: "Grade the essay from 0 to 1"
            type: ASSESSMENT
            agents: [grader]
            uses: [member.essay]
            outputs: [ { name: mark, type: Real } ]
            effects: [ member.score = $output.mark ]
            onError:
              do:
                activity: gradeByHand
                title: "Grade the essay by hand"
                type: ASSESSMENT
                performers: [TRAINER]
                uses: [member.essay]
                outputs: [ { name: handMark, type: Real } ]
                effects: [ member.score = $output.handMark ]
```

`engine.yaml`, the [engine configuration](lpmn-api.md#7-engine-configuration). Each adapter gets a name and only the permissions that it needs. Two of these need none, because doing work is not a permission:

```yaml
# engine.yaml
adapters:
  trainer-console: { authors: true, manages: true, observes: [facts] }
  campus-lms:      {}
  essay-grader:    {}
  records:         { observes: [facts] }
```

`rules.yaml`, the [deployment rules](lpmn-api.md#8-deployment-rules) of the model. They send work to the adapters by name. **Do not leave them out here**: a model that is saved without rules sends *all* its work to the adapter that saves it, also work that this adapter cannot do.

```yaml
# rules.yaml
course: main
routes:
  - { activity: writeEssay, to: campus-lms }
  - { kind: AGENT, to: essay-grader }
  - { to: trainer-console }
```

Save the model, and start the server. It makes a token for each adapter, in `courses.db.tokens.json`. From the repository root, with the three files there:

```bash
export PYTHONPATH=src/engine
uv run python src/engine/lpmn_admin.py save essay.yaml rules.yaml --config engine.yaml --store courses.db
uv run python src/engine/lpmn_server.py --config engine.yaml --store courses.db
```

The server listens only on this computer, at `http://127.0.0.1:8731`, without TLS. For an adapter elsewhere, put a web server with TLS in front of it.

**The token is the identity of the adapter**: whoever has it can do whatever the adapter may. Give each adapter only its own, for example in an environment variable, and keep it out of git and of logs.

## 3. The client

`lpmn_client.py` is one file. `PYTHONPATH=src/engine` above lets the examples find it; for an adapter that runs elsewhere, copy the file beside it. `connect` gives the client of one adapter, whose token says which one it is.

The first line of each example is the name of its file. Keep them all in one folder, for these commands the root of the repository. This one starts a course, for which an adapter needs `manages: true`, so it uses the token of the trainer console. The console can do the same by hand.

```python
# start_course.py
import json
import sys

from lpmn_client import connect

tokens = json.load(open("courses.db.tokens.json"))
console = connect("http://127.0.0.1:8731", tokens["trainer-console"])
print(console.start(sys.argv[1], "essayCourse", {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}))
```

```bash
uv run python start_course.py essays-1
```

Ids of people and names of courses must not identify anyone: use `L1`, not a name or an email address.

What a method that sends a command can end with:

| Result | Means | What to do |
| --- | --- | --- |
| a `Receipt` | the command counts | nothing. If `held` is true, the gateway keeps it until it can be applied, and its final receipt comes as an event ([§5](#5-an-adapter-for-a-system-where-people-work)) |
| `Refused` | the engine did not accept it, and nothing changed | see its `code` ([§8](#refusals)). If `ended` is true, the work or its course is over |
| `RequestError` | the request itself is wrong: the token, a name, a parameter | correct the adapter |
| `Unavailable` | no answer, although the client tried again for some time | try later, **with the same id**: it is in `command_id`. The command may have arrived |

**The id of a command.** Give the id that the event has in your system, such as that of a submission: `complete(..., id="submission-501")`. However often it is sent, it counts once. Without `id` the client makes one, and uses it for all its own attempts.

## 4. An adapter that does the work itself

Write a function that gets a work item and returns its outputs. `serve` does the rest:

```python
# grader.py
import os

from lpmn_client import connect


def grade(work):
    essay = work.uses[0]["content"]                              # the URI of the essay
    return {"mark": 0.8}                                         # here you would fetch it and ask your AI model


if __name__ == "__main__":
    connect("http://127.0.0.1:8731", os.environ["LPMN_TOKEN"]).serve(grade, "AGENT", agent="essay-model-3")
```

In a terminal of its own:

```bash
export PYTHONPATH=src/engine
export LPMN_TOKEN=$(uv run python -c "import json; print(json.load(open('courses.db.tokens.json'))['essay-grader'])")
uv run python grader.py
```

| If | then `serve` |
| --- | --- |
| the function returns outputs | completes the work with them. The outputs are those in `work.accepts` |
| it raises an error | calls it again, three times in all, with a pause. After that it reports that the work failed, and the `onError` of the model takes over |
| the engine refuses the outputs, for example a mark that is no number | the same; `work.refusal` then has the reason, which can be given to an AI model |
| it raises `CannotDo(code, message)` | reports the failure at once, because trying again would not help |
| the work ends meanwhile, for example by its deadline | goes on with the next |
| the engine cannot be reached | waits, and goes on |

- **Nothing is kept in the adapter.** Work that is done is no longer open, so after a restart it goes on with what is left. Work that was interrupted is done again.
- **`agent`** says which agent it really was. The engine only records it.
- **The message of an unexpected error is not sent**, only its kind, because it may contain a learner's text, and messages are kept in the log of the course. The two texts of `CannotDo` are sent as they are.
- **`serve_once`** does what is open now and returns, for a program with a loop of its own.

A **service** is the same with the kind `SERVICE`: its arguments are in `work.input`. So is a **fragment generator**, with `GENERATE`: goals and constraints are in `work.input`, and it returns `{"process": ...}`. With `activity=` a function serves only one activity.

## 5. An adapter for a system where people work

An LMS does not know `writeEssay#1`. It has its own assignments and users, and reports *"user 7 submitted assignment 1"*, perhaps days later. The adapter connects the two with **references**: it tells the gateway once how the LMS calls a piece of work or a person, and then uses the LMS's own names.

```text
gateway → adapter   work.opened    writeEssay#1, for L1, who is "user-7"
adapter → LMS       create an assignment for user-7
adapter → gateway   work.link      writeEssay#1 is "assignment-1/user-7"
   ... days later ...
LMS → adapter       submission-501: assignment-1, user-7
adapter → gateway   work.complete  submission-501, "assignment-1/user-7", by "user-7"
```

The adapter:

```python
# lms_adapter.py
from lpmn_client import Client, Event, Ref, Refused


class LmsAdapter:
    def __init__(self, gateway: Client, lms):
        self.gateway, self.lms = gateway, lms

    def step(self):
        self.gateway.follow_once({
            "work.opened": self.on_opened, "work.closed": self.on_closed, "command.settled": self.on_settled})
        for submission in self.lms.new_submissions():
            self.on_submission(submission)

    # -- from the gateway to the LMS

    def on_opened(self, event: Event):
        work = event.work
        if work.refs:
            return                                               # linked already: this event came twice
        user = work.people[work.member]                          # the learner, as the LMS calls them
        assignment = self.lms.create_assignment(f"{work.course}/{work.id}", work.title, user, work.dueAt)
        work.link(f"{assignment}/{user}")

    def on_closed(self, event: Event):
        if event["data"]["reason"] != "COMPLETED":               # its time is over, for example
            self.lms.close_assignment(f"{event['course']}/{event['data']['work']}")

    def on_settled(self, event: Event):
        """What became of a submission that was held."""
        if event.receipt["status"] == "REFUSED":
            self.tell(event.receipt["command"], Refused(event.receipt))

    # -- from the LMS to the gateway

    def on_submission(self, s: dict):
        work = self.gateway.by_ref(f"{s['assignment']}/{s['user']}")
        try:
            work.complete({"text": {"content": s["uri"], "words": s["words"]}},
                          by=Ref(s["user"]), id=s["id"], occurred_at=s["at"])
        except Refused as refusal:
            self.tell(s["id"], refusal)
        self.lms.passed_on(s["id"])                              # only now is it safe with the gateway

    def tell(self, submission: str, refusal: Refused):
        self.lms.tell(submission, "This assignment has ended." if refusal.ended else
                      "Your work could not be accepted. Please tell your trainer.")
```

To make the example complete, this stands for the LMS and its learners. In a real adapter, each method is a call to the LMS's API:

```python
# fake_lms.py
import uuid
from datetime import datetime, timezone


class FakeLms:
    def __init__(self):
        self.assignments, self.submissions, self.messages = {}, {}, []

    # what the adapter uses
    def create_assignment(self, key: str, title: str, user: str, due: str | None) -> str:
        """The same `key` gives the same assignment, however often it is asked for."""
        if key not in self.assignments:
            self.assignments[key] = {"id": f"assignment-{uuid.uuid4().hex[:8]}", "title": title, "user": user, "due": due, "open": True}
        return self.assignments[key]["id"]

    def close_assignment(self, key: str):
        if key in self.assignments:
            self.assignments[key]["open"] = False

    def new_submissions(self) -> list[dict]: return [s for s in self.submissions.values() if not s["passedOn"]]

    def passed_on(self, id: str): self.submissions[id]["passedOn"] = True

    def tell(self, id: str, text: str): self.messages.append((id, text))

    # what learners do
    def submit(self, assignment: str, user: str) -> str:
        id = f"submission-{uuid.uuid4().hex[:8]}"
        self.submissions[id] = {"id": id, "assignment": assignment, "user": user, "uri": f"urn:store:{id}", "words": 120,
                                "at": datetime.now(timezone.utc).isoformat(), "passedOn": False}
        return id

    def everyone_submits(self):
        done = {s["assignment"] for s in self.submissions.values()}
        for a in self.assignments.values():
            if a["open"] and a["id"] not in done:
                self.submit(a["id"], a["user"])
```

And the main program:

```python
# run_lms.py
import os
import time

from fake_lms import FakeLms
from lms_adapter import LmsAdapter
from lpmn_client import Unavailable, connect

gateway, lms = connect("http://127.0.0.1:8731", os.environ["LPMN_TOKEN"]), FakeLms()
for person, user in {"L1": "user-7", "L2": "user-8"}.items():
    gateway.link_person(person, user)                            # which user of the LMS each person is
adapter = LmsAdapter(gateway, lms)
while True:
    try:
        adapter.step()
    except Unavailable as e:
        print(e)                                                 # nothing is lost: the next step goes on from here
    lms.everyone_submits()                                       # only because this LMS is not a real one
    time.sleep(2)
```

```bash
export PYTHONPATH=src/engine
export LPMN_TOKEN=$(uv run python -c "import json; print(json.load(open('courses.db.tokens.json'))['campus-lms'])")
uv run python run_lms.py
```

With the grader and this one running, the course `essays-1` goes to its end by itself: the console shows both scores.

### Why it is written this way

**Creating things once.** An event is confirmed only after its function has returned. If the adapter stops after creating the assignment and before linking it, the event comes again, still without `refs`. Two checks prevent a second assignment: `refs` shows that the work is linked already, and the `key`, made of the course and the work item, makes the LMS return the assignment that exists. If your LMS has no such key, search for the assignment before you create it, for example by a hidden field.

**Types without a function** are confirmed too, and do not come again. So do not leave out `command.settled`: without it nobody learns what became of a submission that was held.

**References.** They are opaque texts, private to your adapter. A reference names one open work item at a time. An assignment that many learners share is therefore not enough by itself, and the reference here includes the user. `Ref(...)` marks the LMS's name of a person where an LPMN id could stand.

**People first.** `work.people` has only people who are linked. If one is missing, the example stops with a `KeyError` before the event is confirmed, and the event comes again after you have linked them. Use the opaque account id of the LMS, never an email address.

**Too early is not your problem.** A submission may come before its work is linked. The gateway keeps it, and applies it when the link arrives. After `holdEarly` of the route, 10 minutes by default, it is refused with `NOT_OPEN`.

**Too late is not your decision.** Send every submission with `occurred_at`, also after the deadline. The engine decides, and `ended` tells you that it is over.

**Content stays outside.** Send the URI of a text or file, never the text or file itself.

**Webhooks.** If the LMS calls you, call `on_submission` from your web handler, and answer the LMS with success only after it has returned. If the LMS does not hear from you it delivers again, with the same id, which is harmless. A client is for one thread at a time, so make one for each.

## 6. An adapter that only observes

An adapter with `observes: [facts]` gets the results of all courses: `course.started`, `artifact.produced`, `state.changed`, `evidence.recorded` and others ([API §6](lpmn-api.md#6-events)). It sends no commands.

```python
# records.py
import json
import os
import sqlite3

from lpmn_client import connect

db = sqlite3.connect("records.db")
db.execute("CREATE TABLE IF NOT EXISTS fact (seq INTEGER PRIMARY KEY, course TEXT, time TEXT, type TEXT, data TEXT)")


def keep(event):
    with db:                                                     # on the disk before the event is confirmed
        db.execute("INSERT OR IGNORE INTO fact VALUES (?, ?, ?, ?, ?)",
                   (event["seq"], event["course"], event["time"], event["type"], json.dumps(event["data"])))


connect("http://127.0.0.1:8731", os.environ["LPMN_TOKEN"]).follow(keep)
```

```bash
export PYTHONPATH=src/engine
export LPMN_TOKEN=$(uv run python -c "import json; print(json.load(open('courses.db.tokens.json'))['records'])")
uv run python records.py
```

`seq` is the number of the event in this adapter's own feed. It only grows and is never used twice, so as a primary key it removes events that come twice. Numbers may be missing, when the operator has deleted a course.

For a view of how a course is now, do not add up the events: ask `course(name)`, which has the whole state ([API §2](lpmn-api.md#the-state-of-a-course)). These are learners' results, so keep them as safe as the LMS does.

## 7. Without the client: the messages

An adapter can be written in any language that speaks HTTP and JSON. This is the grader of §4 as messages; the [API](lpmn-api.md#2-interfaces) has all of them. Every request has two headers, `Authorization: Bearer <token>` and `Content-Type: application/json`. The answers are shortened.

**What is open?** Ask again every few seconds:

```http
GET /work?kind=AGENT

200
{ "seq": 1, "items": [
  { "id": "gradeEssay#1", "course": "essays-1", "kind": "AGENT", "activity": "gradeEssay",
    "completeBy": ["grader"], "uses": [ { "type": "Essay", "content": "urn:store:9001" } ],
    "accepts": { "mark": { "type": "Real", "required": true } } } ] }
```

**Hand in the result.** The `id` is yours to choose, and new for each command:

```http
POST /commands
{ "id": "grade-1", "type": "work.complete", "course": "essays-1", "work": { "id": "gradeEssay#1" },
  "agent": "essay-model-3", "data": { "outputs": { "mark": "good" } } }

200
{ "command": "grade-1", "status": "REFUSED", "code": "INVALID_VALUE",
  "details": { "problems": { "mark": "'good' is not a Real" } } }
```

**Status 200 does not mean accepted**: what counts is `status` in the receipt. A refused command stays refused, so the next try is a new command with a new `id`:

```http
POST /commands
{ "id": "grade-2", "type": "work.complete", "course": "essays-1", "work": { "id": "gradeEssay#1" },
  "agent": "essay-model-3", "data": { "outputs": { "mark": 0.8 } } }

200
{ "command": "grade-2", "status": "ACCEPTED" }
```

If it cannot be done after your own retries, send `work.fail` with `"data": { "code": "...", "message": "..." }`, without any learner's text. Otherwise the course waits.

**Follow events**, if people do the work elsewhere. Without `after`, the feed goes on from the last confirmed event:

```http
GET /events?limit=100

200
[ { "seq": 1, "type": "work.opened", "course": "essays-1", "data": { "work": { "id": "gradeEssay#1" } } },
  { "seq": 2, "type": "work.closed", "course": "essays-1", "data": { "work": "gradeEssay#1", "reason": "COMPLETED" } } ]
```

Asking for what is after 2 confirms everything up to 2. So ask only after you have dealt with it. The gateway remembers the place; the adapter need not:

```http
GET /events?after=2&limit=100

200
[]
```

What your own client has to do:

| What happens | What to do |
| --- | --- |
| no answer, or 502, 503, 504 | send **the same command with the same `id` and content** again, and wait longer each time. It counts once |
| still 503 for one command, while others work | stop, keep the command, and tell the operator: that course may have stopped |
| 400, 401, 403, 404, 411, 413 | a mistake in the request. Do not repeat |
| `HELD` | the command is safe. Wait for `command.settled` in the feed |
| the same event twice | make sure that handling it again does no harm |

## 8. Reference

### Kinds of work

What `complete` needs for each `kind` of work item. `accepts` in the item describes each output with a JSON Schema, so you can build a form from it, or check a value before sending it.

| `kind` | Done by | `by` | `outputs` |
| --- | --- | --- | --- |
| `PERFORM` | people | one of `completeBy` | those in `accepts` |
| `AGENT` | an agent | none if the activity has one agent profile; otherwise one of `completeBy` | those in `accepts` |
| `SERVICE` | the adapter's system; the arguments are in `input` | none | those in `accepts` |
| `GENERATE` | a fragment generator; goals and constraints are in `input` | none | `process`: an LPMN process |
| `CHOOSE` | people | one of `completeBy` | `option`: one of the labels |

- **An artifact that is handed in** is an object: its attributes, and its URI in `content`. One that exists already is named by its id.
- **Outputs that come one at a time** can be sent with `contribute`. The work stays open until `complete`, which may then leave them out. Only for `PERFORM` and `AGENT`.
- **`fail`** is not for `PERFORM` or `CHOOSE`: the work of people does not fail.

### Refusals

The codes an adapter meets most ([all of them](lpmn-api.md#4-commands)):

| `code` | Usual reason | What to do |
| --- | --- | --- |
| `CLOSED`, `COURSE_ENDED` | the work or the whole course has ended, often because its time was over | tell the person; withdraw the task |
| `NOT_OPEN` | the reference was never linked, or the work id is wrong | look for the missing `work.link` |
| `INCOMPLETE`, `INVALID_VALUE` | an output is missing or does not fit `accepts`; `details` says which | correct it, and send it with a **new** `id`. `serve` calls your function again |
| `INVALID_FRAGMENT` | the generated process breaks a rule; `details.problems` lists them | generate again: the item stays open |
| `STALE` | an old submission, for an earlier attempt | nothing |
| `NOT_ALLOWED` | the work is not routed to this adapter, or the actor may not complete it | check the routes and `completion` |
| `REF_IN_USE` | the reference already names other open work, or another person | make the reference more specific |
| `ID_REUSED` | an `id` was used for a different command | a mistake in the adapter: use the id of the outside event |

`ACCEPTED` does not say that the result was good. If it breaks an `ensure` rule of the model, `work.closed` follows with the reason `FAILED`.

## 9. Checking an adapter

### Without a server

A [local engine](lpmn-engine-library.md#3-the-local-engine) runs the course inside a test, with the same client and a time that you move. This tries the grader and the LMS adapter together, with a submission that comes before its work is linked:

```python
from fake_lms import FakeLms
from grader import grade
from lms_adapter import LmsAdapter
from lpmn_client import Ref
from lpmn_local import LocalEngine

engine = LocalEngine(config=open("engine.yaml").read(), start="2027-01-11T09:00:00Z")
trainer, gateway, grader = (engine.client(a) for a in ("trainer-console", "campus-lms", "essay-grader"))
trainer.save_model(open("essay.yaml").read(), open("rules.yaml").read())
trainer.start("essays-1", "essayCourse", {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]})

gateway.link_person("L1", "user-7")
gateway.link_person("L2", "user-8")
early = gateway.by_ref("quiz-3/user-7").complete({"text": {"words": 90}}, by=Ref("user-7"), id="early")
early.held                                                       # → True

lms = FakeLms()
adapter = LmsAdapter(gateway, lms)
adapter.step()                                                   # makes and links two assignments
[a["user"] for a in lms.assignments.values()]                    # → ['user-7', 'user-8']
lms.everyone_submits()
adapter.step()
grader.serve_once(grade, "AGENT")                                # → 2
trainer.course("essays-1")["status"]                             # → 'COMPLETED'

engine.advance("10min")                                          # nobody has linked `quiz-3`
adapter.step()
lms.messages                                                     # → [('early', 'Your work could not be accepted. Please tell your trainer.')]
```

### With a server

Then run it against a real server with synthetic people, and cause the problems on purpose:

| Try this | Expected |
| --- | --- |
| deliver the same submission twice | it counts once |
| stop the adapter between creating the assignment and linking it, and start it again | one assignment, linked |
| stop the server while the adapter runs, and start it again | the adapter goes on; nothing is lost or doubled |
| submit after the work has ended | the learner is told |
| let the function of the agent raise an error each time | the work of `onError` opens |

With `--demo`, the server lets you move the clock to the next deadline from the trainer console, so you need not wait for a time limit.

For a complete adapter for people, see the trainer console in [console/](../src/engine/console/), whose connection is in [gateway.js](../src/engine/console/gateway.js).

### Before you use it

- [ ] It has a name of its own in the engine configuration, with only the permissions it needs.
- [ ] Its token is not in the code, in git or in logs.
- [ ] A command about an event of your system has that event's id.
- [ ] An event that comes twice creates nothing twice.
- [ ] It handles `Refused`, and `command.settled` if it uses references.
- [ ] It withdraws a task when `work.closed` has a reason other than `COMPLETED`.
- [ ] It shows `uses` only to the performers of the item.
- [ ] It sends no names, email addresses or contents: only opaque ids and URIs.
