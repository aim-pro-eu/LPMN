# Contract: `lpmn_client`

One file, `src/engine/lpmn_client.py`. It imports only the standard library, and can be copied. Names of
messages and keys are those of `docs/lpmn-api.md`.

## Connecting

| Call | Gives |
| --- | --- |
| `connect(url, token, attempts=6)` | a `Client` for a server |
| `LocalEngine(...).client(adapter)` | a `Client` for an engine in this program ([local-engine.md](local-engine.md)) |

## `Client`

Every method that sends a command returns a `Receipt` or raises an error, and takes `id=None`: the id of the
outside event, or a new one.

| Method | Sends or asks |
| --- | --- |
| `save_model(model, rules=None)` | `model.save` with the texts |
| `start(course, model, people, version=None, members=None, attributes=None, inputs=None)` | `course.start`; `attributes` are those of the course (`data.course`) |
| `enrol(course, person, roles, attributes=None)` | `course.enrol` |
| `link_person(person, ref)` | `person.link` |
| `send(type, id=None, **parts)` | any command, as the API has it |
| `work(course=None, kind=None, activity=None, performer=None)` | the open work, as a list of `Work`, with `seq` |
| `by_ref(ref)`, `by_id(course, id)` | a `Work` known only by its name; asks nothing |
| `course(course)`, `courses()`, `models()`, `model(name, version=None)` | the queries, as dictionaries |
| `events(after=None, limit=None)` | the feed itself, for those who keep their own position |
| `follow(handler, every=2)`, `follow_once(handler)` | see *Following* |
| `serve(function, kind, …)`, `serve_once(function, kind, …)` | see *Serving* |

## `Work`

- The keys of the item are attributes: `work.id`, `work.course`, `work.uses`, `work.completeBy`, …. `work.item`
  is the item itself.
- `work.refusal`: the last refusal of this work's outputs, or `None` (only while serving).
- A `Work` from `by_ref` or `by_id` has no item; asking for one of its other keys raises `AttributeError`.

| Method | Command |
| --- | --- |
| `complete(outputs=None, by=None, agent=None, id=None, occurred_at=None)` | `work.complete`. For `CHOOSE` the output is `option`, for `GENERATE` `process` |
| `contribute(outputs, by=None, agent=None, id=None, occurred_at=None)` | `work.contribute` |
| `fail(code, message="", by=None, agent=None, id=None, occurred_at=None)` | `work.fail` |
| `link(ref, id=None)` | `work.link` |

`by` is an LPMN id, or `Ref("user-7")` for the adapter's own name. It may be left out for work of one agent profile, `SERVICE` and `GENERATE`. `occurred_at` is an ISO 8601 text or a
`datetime` with a time zone.

## Answers and errors

| Name | Has |
| --- | --- |
| `Receipt` | the receipt as a dictionary, and `held` |
| `Refused` | `code`, `message`, `details`, `ended`, `receipt` |
| `RequestError` | `status`, `code` (or `None`): the request itself is wrong. Never sent again |
| `Unavailable` | no answer, or 502, 503 or 504, after all attempts. The command may have arrived: send it again with the same `id`, which is in `command_id` |

## Following

`handler` is a function for every event, or a dictionary from event type to function. A type without a function
is passed over, and confirmed.

- An `Event` is the event as a dictionary, with `work` for the three `work.` types and `receipt` for
  `command.settled`.
- An event is confirmed after its function has returned. If the function raises, the error goes on to the
  caller; the events before it are confirmed, and this one comes again.
- After a lost answer, events that were dealt with can come again (API §9). So a function checks `event.work.refs`
  before it creates something outside.
- `follow_once` deals with all events there are, those that come meanwhile included, and returns how many. `follow` repeats this, and goes on
  after `Unavailable`.

## Serving

`serve(function, kind, activity=None, agent=None, tries=3, pause=1, every=2)`

- `kind` is `AGENT`, `SERVICE` or `GENERATE`; anything else raises `ValueError`.
- `function(work)` returns the outputs as a dictionary, or `None` for none. It raises `CannotDo(code, message="")`
  if the work cannot be done.
- `agent` is the identifier of the agent that did it, for `AGENT` and `GENERATE`.
- What happens after an error, a refusal or `HELD` is in [research R7](../research.md#r7-serving-work-tried).
- `serve_once` does the work that is open now, and returns how much of it was settled. `serve` repeats this, and
  goes on after `Unavailable`.

## What it does not do

It has no state of courses, and no thread. One `Client` is used by one thread at a time; a program can have
several.
