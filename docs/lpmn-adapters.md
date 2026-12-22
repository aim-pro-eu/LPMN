# Writing an LPMN adapter

How to connect a system (an LMS, a chat tool, an AI agent, a records system) to a running LPMN engine, with code.

**Status:** guide, Dec 2026. It is **not normative**: the messages and their rules are defined in [lpmn-api.md](lpmn-api.md), and if this document disagrees with it, the API is right. The examples are in Python and use only its standard library, but an adapter can be written in any language that speaks HTTP and JSON.

| You want to | Read |
| --- | --- |
| know what an adapter must do, and what it can leave to the gateway | [§1](#1-what-an-adapter-does) |
| set up an engine to try the examples | [§2](#2-setting-up) |
| talk to the gateway | [§3](#3-the-connection) |
| connect something that does work by itself: an agent, a grader, a service | [§4](#4-an-adapter-that-does-the-work-itself) |
| connect a system where people work, such as an LMS | [§5](#5-an-adapter-for-a-system-where-people-work) |
| follow the results of courses | [§6](#6-an-adapter-that-only-observes) |
| answer every kind of work, and every receipt | [§7](#7-reference) |
| check an adapter before using it | [§8](#8-checking-an-adapter) |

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
| sends a command again if there was no answer | recognise a command that comes twice |
| says when something happened | decide whether it was on time |
| withdraws a task when its work has ended | wait for work that is not open or not linked yet |

An adapter keeps **no state of the course**. If you find yourself storing what a learner has done, or what comes next, that belongs to the model.

There are three kinds, and each has an example below:

| Kind | Example | Reads | Section |
| --- | --- | --- | --- |
| does the work itself | AI grader, service, fragment generator | its open work | §4 |
| passes the work to people elsewhere | LMS, chat tool | its events | §5 |
| only observes | records system, dashboard | facts | §6 |

## 2. Setting up

The examples use one small course: each learner writes an essay in an LMS, and an AI agent grades it. If the agent fails, the trainer grades by hand.

`essay.yaml`, the model:

```yaml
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
adapters:
  trainer-console: { authors: true, manages: true, observes: [facts] }
  campus-lms:      {}
  essay-grader:    {}
  records:         { observes: [facts] }
```

`rules.yaml`, the [deployment rules](lpmn-api.md#8-deployment-rules) of the model. They send work to the adapters by name:

```yaml
course: main
routes:
  - { activity: writeEssay, to: campus-lms }
  - { kind: AGENT, to: essay-grader }
  - { to: trainer-console }
```

Save the model, and start the server. It makes a token for each adapter, in `courses.db.tokens.json`. From the repository root, with the three files there:

```bash
uv run python src/engine/lpmn_admin.py save essay.yaml rules.yaml --config engine.yaml --store courses.db
uv run python src/engine/lpmn_server.py --config engine.yaml --store courses.db
```

The server listens only on this computer, at `http://127.0.0.1:8731`, without TLS. For an adapter elsewhere, put a web server with TLS in front of it.

**The token is the identity of the adapter**: whoever has it can do whatever the adapter may. Give each adapter only its own, for example in an environment variable, and keep it out of git and of logs.

## 3. The connection

The first line of each example is the name of its file. Keep them all in one folder, for these commands the root of the repository.

All examples share this client. It has what every adapter needs: the token, sending again, and following the feed.

```python
# lpmn_client.py
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


class GatewayError(Exception):
    """The gateway refused the request itself: a wrong token, path or parameter. Sending it again does not help."""


class Client:
    def __init__(self, url: str, token: str, attempts: int = 6):
        self.url, self.token, self.attempts = url.rstrip("/"), token, attempts
        self.after = None                          # None: go on after the last confirmed event

    def get(self, path: str, **query):
        query = {k: v for k, v in query.items() if v is not None}
        return self._ask(path + ("?" + urllib.parse.urlencode(query) if query else ""))

    def send(self, type: str, id: str | None = None, **rest) -> dict:
        """Send a command and return its receipt. `id` is that of the outside event, if there is one."""
        return self._ask("/commands", {"id": id or str(uuid.uuid4()), "type": type, **rest})

    def news(self, handle):
        """Pass each new event to `handle`. Asking for what is after N confirms everything up to N."""
        for event in self.get("/events", after=self.after, limit=100):
            handle(event)
            self.after = event["seq"]              # only now: if `handle` fails, the event comes again

    def _ask(self, path: str, body: dict | None = None):
        data = None if body is None else json.dumps(body).encode()
        for attempt in range(self.attempts):
            if attempt:
                time.sleep(min(2 ** attempt / 4, 10))
            request = urllib.request.Request(self.url + path, data, {
                "Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=30) as answer:
                    return json.load(answer)
            except urllib.error.HTTPError as e:
                if e.code != 503:                  # 503: the engine could not store it, so send it again
                    raise GatewayError(f"{e.code}: {e.read().decode()}") from e
                problem = e
            except (OSError, http.client.HTTPException) as e:
                problem = e                        # no answer: it may have arrived or not
        raise ConnectionError(f"no answer from the gateway after {self.attempts} attempts") from problem
```

Three things in it matter:

- **The same command is sent again with the same `id`.** After a lost answer nobody knows whether the command arrived. The gateway recognises the `id` and returns the receipt, so it never counts twice. A new `id` would be a new command.
- **Status 200 does not mean accepted.** A refused command also gets 200. What counts is `status` in the receipt: `ACCEPTED`, `REFUSED` or `HELD` ([§7](#receipts)).
- **The adapter does not store its place in the feed.** The gateway does. A new `Client` asks without `after`, and gets everything that was not confirmed. If the adapter stopped while handling an event, that event comes again.

So an event can come **twice**, and handling it twice must do no harm. The examples show how.

### Starting a course

Starting a course is a command too, for an adapter with `manages: true`. This script uses the token of the trainer console. The console can do the same by hand.

```python
# start_course.py
import json
import sys

from lpmn_client import Client

tokens = json.load(open("courses.db.tokens.json"))
console = Client("http://127.0.0.1:8731", tokens["trainer-console"])
receipt = console.send("course.start", course=sys.argv[1], data={
    "model": {"name": "essayCourse"},
    "people": {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}})
print(receipt)
```

Ids of people and names of courses must not identify anyone: use `L1`, not a name or an email address.

## 4. An adapter that does the work itself

The simplest kind: ask what is open, do it, and hand in the result. It names work by its LPMN id, so it needs no links.

```python
# grader.py
import os
import time

from lpmn_client import Client


def grade(uri: str) -> float:
    """Here you would fetch the text and ask your AI model."""
    return 0.8


class Grader:
    def __init__(self, gateway: Client, grade=grade):
        self.gateway, self.grade = gateway, grade
        self.answered = set()

    def step(self):
        for item in self.gateway.get("/work", kind="AGENT")["items"]:
            if (item["course"], item["id"]) not in self.answered:
                self.do(item)
                self.answered.add((item["course"], item["id"]))

    def do(self, item: dict):
        target = {"course": item["course"], "work": {"id": item["id"]},
                  "actor": {"id": item["completeBy"][0]},        # the agent profile of the model: "grader"
                  "agent": "essay-model-3"}                      # which agent it really was; only recorded
        essay = item["uses"][0]
        problem = None
        for _ in range(3):                                       # its own retries come first
            try:
                mark = self.grade(essay["content"])
            except Exception as e:
                problem = {"code": "MODEL_ERROR", "message": type(e).__name__}
                continue
            receipt = self.gateway.send("work.complete", **target, data={"outputs": {"mark": mark}})
            if receipt["status"] != "REFUSED" or receipt["code"] in ("CLOSED", "COURSE_ENDED"):
                return                                           # done, kept for later, or no longer needed
            problem = {"code": receipt["code"], "message": receipt["message"]}
        self.gateway.send("work.fail", **target, data=problem)   # the model's `onError` takes over


if __name__ == "__main__":
    grader = Grader(Client("http://127.0.0.1:8731", os.environ["LPMN_TOKEN"]))
    while True:
        try:
            grader.step()
        except ConnectionError as e:
            print(e)
        time.sleep(2)
```

- **It asks for open work instead of following events.** Work that is done is no longer in the list, so after a restart the list is exactly what is left to do.
- **`answered` is only for commands that are `HELD`.** Their work stays open for a while, and must not be done again. It may be lost at a restart: the work is then graded once more, and the second answer is refused.
- **It fails explicitly.** `work.fail` runs the `onError` of the model at once, so send it only when your own retries are used up. Without it the work stays open, and the course waits.
- **A refused command stays refused.** Each new try is a new command with a new `id`, which `send` makes.
- **Messages go into the log of the course.** So put no learner's text in `message`.

To run it, with `jq` or by copying the token from the file:

```bash
LPMN_TOKEN=$(jq -r '."essay-grader"' courses.db.tokens.json) python grader.py
```

An adapter for a `SERVICE` or a fragment generator has the same shape, with another filter and other outputs ([§7](#kinds-of-work)).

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

To make the example complete, this stands for the LMS. In a real adapter, each method is a call to the LMS's API:

```python
# fake_lms.py
class FakeLms:
    def __init__(self):
        self.assignments, self.submissions, self.messages = {}, {}, []

    # what the adapter uses
    def create_assignment(self, key: str, title: str, user: str, due: str | None) -> str:
        """The same `key` gives the same assignment, however often it is asked for."""
        if key not in self.assignments:
            self.assignments[key] = {"id": f"assignment-{len(self.assignments) + 1}", "title": title, "user": user,
                                     "due": due, "open": True}
        return self.assignments[key]["id"]

    def close_assignment(self, key: str):
        if key in self.assignments:
            self.assignments[key]["open"] = False

    def new_submissions(self) -> list[dict]: return [s for s in self.submissions.values() if not s["passedOn"]]

    def passed_on(self, id: str): self.submissions[id]["passedOn"] = True

    def tell(self, id: str, text: str): self.messages.append((id, text))

    # what a learner does
    def submit(self, assignment: str, user: str, uri: str, words: int, at: str) -> str:
        id = f"submission-{len(self.submissions) + 501}"
        self.submissions[id] = {"id": id, "assignment": assignment, "user": user, "uri": uri, "words": words,
                                "at": at, "passedOn": False}
        return id
```

The adapter:

```python
# lms_adapter.py
from lpmn_client import Client


class LmsAdapter:
    def __init__(self, gateway: Client, lms):
        self.gateway, self.lms = gateway, lms

    def link_people(self, users: dict):
        """Before the course starts: which user of the LMS each person is, such as {"L1": "user-7"}."""
        for person, user in users.items():
            receipt = self.gateway.send("person.link", data={"person": person, "ref": user})
            if receipt["status"] == "REFUSED":
                raise ValueError(f"{user}: {receipt['message']}")

    def step(self):
        self.gateway.news(self.on_event)
        for submission in self.lms.new_submissions():
            self.on_submission(submission)

    # -- from the gateway to the LMS

    def on_event(self, event: dict):
        if event["type"] == "work.opened":
            self.on_work(event["data"]["work"])
        elif event["type"] == "work.closed" and event["data"]["reason"] != "COMPLETED":
            self.lms.close_assignment(f"{event['course']}/{event['data']['work']}")
        elif event["type"] == "command.settled":                 # the final receipt of one that was HELD
            self.on_receipt(event["data"]["receipt"])

    def on_work(self, item: dict):
        if item["refs"]:
            return                                               # linked already: this event came twice
        user = item["people"][item["completeBy"][0]]             # the learner, as the LMS calls them
        assignment = self.lms.create_assignment(f"{item['course']}/{item['id']}", item["title"], user, item["dueAt"])
        receipt = self.gateway.send("work.link", course=item["course"], work={"id": item["id"]},
                                    data={"ref": f"{assignment}/{user}"})
        if receipt["status"] == "REFUSED":                       # a mistake in how references are made
            raise ValueError(f"{item['id']}: {receipt['message']}")

    # -- from the LMS to the gateway

    def on_submission(self, s: dict):
        receipt = self.gateway.send(
            "work.complete", id=s["id"],                         # the LMS's own id: sent twice, it counts once
            work={"ref": f"{s['assignment']}/{s['user']}"}, actor={"ref": s["user"]},
            occurredAt=s["at"], data={"outputs": {"text": {"content": s["uri"], "words": s["words"]}}})
        self.on_receipt(receipt)
        self.lms.passed_on(s["id"])                              # only now is it safe with the gateway

    def on_receipt(self, receipt: dict):
        if receipt["status"] == "REFUSED":
            ended = receipt["code"] in ("CLOSED", "COURSE_ENDED")
            self.lms.tell(receipt["command"], "This assignment has ended." if ended else
                          "Your work could not be accepted. Please tell your trainer.")
```

And its main program. Nobody submits anything to the simulated LMS here: put your own in its place.

```python
# run_lms.py
import os
import time

from fake_lms import FakeLms
from lms_adapter import LmsAdapter
from lpmn_client import Client

adapter = LmsAdapter(Client("http://127.0.0.1:8731", os.environ["LPMN_TOKEN"]), FakeLms())
adapter.link_people({"L1": "user-7", "L2": "user-8"})
while True:
    try:
        adapter.step()
    except ConnectionError as e:
        print(e)                                                 # nothing is lost: the next step goes on from here
    time.sleep(2)
```

### Why it is written this way

**Creating things once.** The adapter may stop after creating the assignment and before linking it. The event then comes again, still without `refs`. Two checks prevent a second assignment: `refs` shows that the work is linked already, and the `key`, made of the course and the work item, makes the LMS return the assignment that exists. If your LMS has no such key, search for the assignment before you create it, for example by a hidden field.

**References.** They are opaque texts, private to your adapter. A reference names one open work item at a time. An assignment that many learners share is therefore not enough by itself, and the reference here includes the user.

**People first.** `item["people"]` has only people who are linked. So link them before the course starts. If one is missing, the example stops with a `KeyError` before the event is confirmed, and the event comes again after you have linked them. Use the opaque account id of the LMS, never an email address.

**Too early is not your problem.** A submission may come before its work is linked. The gateway keeps it (`HELD`), and applies it when the link arrives. Do not send it again: its final receipt comes in the feed, as `command.settled`. After `holdEarly` of the route, 10 minutes by default, it is refused with `NOT_OPEN`.

**Too late is not your decision.** Send every submission with `occurredAt`, also after the deadline. The engine decides, and `CLOSED` or `COURSE_ENDED` tells you that it is over.

**Content stays outside.** Send the URI of a text or file, never the text or file itself.

**Webhooks.** If the LMS calls you, call `on_submission` from your web handler, and answer the LMS with success only after `send` has returned. If the LMS does not hear from you it delivers again, with the same id, which is harmless.

## 6. An adapter that only observes

An adapter with `observes: [facts]` gets the results of all courses: `course.started`, `artifact.produced`, `state.changed`, `evidence.recorded` and others ([API §6](lpmn-api.md#6-events)). It sends no commands.

```python
# records.py
import json
import sqlite3

from lpmn_client import Client


class Records:
    def __init__(self, gateway: Client, path: str):
        self.gateway, self.db = gateway, sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS fact (seq INTEGER PRIMARY KEY, course TEXT, time TEXT, type TEXT, data TEXT)")

    def step(self): self.gateway.news(self.on_event)

    def on_event(self, e: dict):
        with self.db:                                            # on the disk before the event is confirmed
            self.db.execute("INSERT OR IGNORE INTO fact VALUES (?, ?, ?, ?, ?)",
                            (e["seq"], e["course"], e["time"], e["type"], json.dumps(e["data"])))
```

`seq` is the number of the event in this adapter's own feed. It only grows and is never used twice, so as a primary key it removes events that come twice. Numbers may be missing, when the operator has deleted a course.

For a view of how a course is now, do not add up the events: ask `GET /courses/{course}`, which has the whole state ([API §2](lpmn-api.md#the-state-of-a-course)). These are learners' results, so keep them as safe as the LMS does.

## 7. Reference

### Kinds of work

What to send with `work.complete` for each `kind` of work item. `accepts` in the item describes each output with a JSON Schema, so you can build a form from it, or check a value before sending it.

| `kind` | Done by | `actor` | `outputs` |
| --- | --- | --- | --- |
| `PERFORM` | people | one of `completeBy` | those in `accepts` |
| `AGENT` | an agent | one of `completeBy`: the agent profile | those in `accepts` |
| `SERVICE` | the adapter's system; the arguments are in `input` | none | those in `accepts` |
| `GENERATE` | a fragment generator; goals and constraints are in `input` | none | `process`: an LPMN process |
| `CHOOSE` | people | one of `completeBy` | `option`: one of the labels |

- **An artifact that is handed in** is an object: its attributes, and its URI in `content`. One that exists already is named by its id.
- **Outputs that come one at a time** can be sent with `work.contribute`. The work stays open until `work.complete`, which may then leave them out. Only for `PERFORM` and `AGENT`.
- **`work.fail`** is not for `PERFORM` or `CHOOSE`: the work of people does not fail.

### Receipts

| `status` | What it means | What to do |
| --- | --- | --- |
| `ACCEPTED` | the command is stored and applied | nothing |
| `HELD` | the gateway keeps it, at the latest until `until` | wait for `command.settled` in the feed. Do not send it again |
| `REFUSED` | it changed nothing, and stays refused | see `code` |

The codes an adapter meets most ([all of them](lpmn-api.md#4-commands)):

| `code` | Usual reason | What to do |
| --- | --- | --- |
| `CLOSED`, `COURSE_ENDED` | the work or the whole course has ended, often because its time was over | tell the person; withdraw the task |
| `NOT_OPEN` | the reference was never linked, or the work id is wrong | look for the missing `work.link` |
| `INCOMPLETE`, `INVALID_VALUE` | an output is missing or does not fit `accepts`; `details` says which | correct it, and send it with a **new** `id` |
| `INVALID_FRAGMENT` | the generated process breaks a rule; `details.problems` lists them | generate again: the item stays open |
| `STALE` | an old submission, for an earlier attempt | nothing |
| `NOT_ALLOWED` | the work is not routed to this adapter, or the actor may not complete it | check the routes and `completion` |
| `REF_IN_USE` | the reference already names other open work, or another person | make the reference more specific |
| `ID_REUSED` | an `id` was used for a different command | a mistake in the adapter: use the id of the outside event |

`ACCEPTED` does not say that the result was good. If it breaks an `ensure` rule of the model, `work.closed` follows with the reason `FAILED`.

### When something does not answer

| What happens | What to do |
| --- | --- |
| no answer, or 503 | send the same command again, with the same `id`, and wait longer each time |
| still 503 for one command, while others work | stop, keep the command, and tell the operator: that course may have stopped |
| 401 | the token is wrong. Do not repeat |
| 400, 403, 404 | a mistake in the request. Do not repeat |

## 8. Checking an adapter

Run it against a real server with synthetic people, and cause the problems on purpose:

| Try this | Expected |
| --- | --- |
| send the same submission twice | the same receipt; one `work.closed` |
| submit before the work is linked | `HELD`, then `command.settled` with `ACCEPTED` |
| stop the adapter between creating the assignment and linking it, and start it again | one assignment, linked |
| stop the server while the adapter runs, and start it again | the adapter goes on; nothing is lost or doubled |
| submit after the work has ended | `CLOSED` or `COURSE_ENDED`, and the learner is told |
| let the agent fail | `work.fail`, and the work of `onError` opens |

With `--demo`, the server lets you move the clock to the next deadline from the trainer console, so you need not wait for a time limit.

The tests have a simulated LMS that delivers twice, links late and loses its place: [test_lms.py](../src/engine/tests/test_lms.py). For a complete adapter for people, see the trainer console in [console/](../src/engine/console/), whose connection is in [gateway.js](../src/engine/console/gateway.js).

### Before you use it

- [ ] It has a name of its own in the engine configuration, with only the permissions it needs.
- [ ] Its token is not in the code, in git or in logs.
- [ ] A command sent again has the same `id` and the same content.
- [ ] It reads `status` in every receipt, and handles `REFUSED` and `HELD`.
- [ ] It asks for the next events only after it has dealt with the ones before.
- [ ] An event that comes twice creates nothing twice.
- [ ] It withdraws a task when `work.closed` has a reason other than `COMPLETED`.
- [ ] It shows `uses` only to the performers of the item.
- [ ] It sends no names, email addresses or contents: only opaque ids and URIs.
