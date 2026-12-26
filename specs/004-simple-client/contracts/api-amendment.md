# Contract: amendments to docs/lpmn-api.md

Written in that document first (constitution, Principle I), and recorded in its §11 *Decisions*. All are
additive: a command that is valid today keeps its effect, and stored events and receipts do not change.

## a. `actor` for the work of one agent (§4)

`actor` may be left out of `work.contribute`, `work.complete` and `work.fail` when the work is of the kind
`AGENT` and has exactly one agent profile. That profile is then the actor.

| Work | Without `actor` |
| --- | --- |
| `AGENT`, one profile | accepted; the events name the profile |
| `AGENT`, several profiles | `INVALID_COMMAND` |
| `PERFORM`, `CHOOSE` | `INVALID_COMMAND`, as today |
| `SERVICE`, `GENERATE` | no actor is needed, as today |

## b. `rules` in `model.save` (§4, §8)

`data` is `model`, and `rules` unless the default rules are wanted. The permission is `authors`, as today.

The default rules, for a model with the root `main` that `course-designer` saves:

```yaml
course: main
routes:
  - { to: "course-designer" }
```

- The **root** is the only process that no other process of the model names, in `calls` or as the `fallback`
  of an adaptive activity.
- The rules are stored with the version, as if they had been sent. The receipt has them, only if they were
  left out:

```json
{ "command": "save-18", "status": "ACCEPTED", "warnings": [],
  "model": { "name": "sqlCourse", "version": 4, "new": true },
  "rules": "course: main\nroutes:\n  - { to: \"course-designer\" }\n" }
```

- If the model has no such process or several, the save is refused with `INVALID_RULES`; the message names
  the candidates.
- If the latest version of the model has rules other than default rules of the same adapter, the save is
  refused with `INVALID_RULES`: they would be lost.
- `rules` that is there but is no text, `null` included, stays `INVALID_COMMAND`.
- §8 warns: the adapter that saves gets **all** the work, also if it cannot do it.

## c. One shape of work items (§3)

Every item has all of these keys. Those that do not apply to its `kind` have the empty value.

| Key | Empty value | Applies to |
| --- | --- | --- |
| `id`, `course`, `kind`, `activity`, `title`, `description`, `attempt`, `openedAt`, `accepts` | – | all |
| `member`, `group`, `dueAt` | `null` | all, if there is one |
| `performers`, `people` | `{}` | all; people if they are linked |
| `refs`, `uses`, `resources` | `[]` | all, if there are any |
| `agents` | `[]` | all but `CHOOSE` |
| `capabilities` | `{}` | all but `CHOOSE` |
| `completeBy` | `[]` | `PERFORM`, `AGENT`, `CHOOSE` |
| `contributeBy`, `doneBy` | `[]` | `PERFORM`, `AGENT` |
| `outputs` | `{}` | `PERFORM`, `AGENT` |
| `service` | `null` | `SERVICE` |
| `input` | `null` | `SERVICE`, `GENERATE` |
| `state` | `null` | `AGENT` |

`title` may be `null`, as today. Items in events stored before this amendment lack the new keys.

## d. Why a start or an enrolment is refused (§4)

A refusal with `INVALID_VALUE` of `course.start` or `course.enrol` because of people, attributes or inputs
lists **all** problems, by path:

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
| | `members.<person>.<attribute>` | unknown, missing or wrong value |
| | `course.<attribute>` | the same |
| | `inputs.<name>` | missing or wrong value |
| `course.enrol` | `person` | takes part already |
| | `roles.<role>` | unknown role; no place left |
| | `attributes.<attribute>` | unknown, missing or wrong value |

A message of the wrong form stays `INVALID_COMMAND`, without `problems`.

An input that the process does not have is ignored today, and stays so (FR-017). The same holds for
`members` of someone who does not take part.

## e. Parameters that exist (§2, §9)

| Operation | Request |
| --- | --- |
| follow | `GET /events?after={seq}&limit={n}`: at most `n` events. With `limit=0` it gives none, and only confirms what is up to `after` |
| open work | `GET /work?course=&kind=&activity=&performer=`: `performer` is the LPMN id of a person who takes part in the work |

## Tests

| Amendment | Where |
| --- | --- |
| a | `test_api.py`; held until linked: `test_gateway.py` |
| b | `test_models_api.py`: each refusal, saving twice, another adapter, an adapter's name with `: ` in it |
| c | `test_api.py`: the keys of all five kinds are equal |
| d | `test_api.py`: one test for each row of the table, and one with several problems |
| e | `test_gateway.py`, `test_server.py` |
