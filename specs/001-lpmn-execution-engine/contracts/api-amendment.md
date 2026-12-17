# Contract: amendment to docs/lpmn-api.md

**Approved by the user on 2026-12-17.**

This is the content of the amendment. It must be in `docs/lpmn-api.md` before the code is written (Principle I). After that, the document prevails over this file.

## Commands (§4)

| Type | Meaning | Needs |
| --- | --- | --- |
| `model.save` | save a model with its deployment rules, as a new version | `authors: true` |
| `course.start` | changed: names the model | `manages: true` |

```json
{ "id": "save-17", "type": "model.save",
  "data": { "model": "model: sqlCourse\n...", "rules": "course: introSql\n..." } }
```

Both values are the YAML texts. The receipt adds what was saved:

```json
{ "command": "save-17", "status": "ACCEPTED",
  "model": { "name": "sqlCourse", "version": 3, "new": true }, "warnings": [] }
```

`new` is false if both texts equal the latest version, which is then the one named.

```json
{ "id": "start-4", "type": "course.start", "course": "c-2027-01",
  "data": { "model": { "name": "sqlCourse", "version": 2 }, "people": { "TRAINER": ["T"], "LEARNER": ["L1", "L2"] } } }
```

Without `version`, the latest is used. The root process is `course` of the deployment rules. The event `course.started` has the model's name and version.

### Agent identifier

`work.contribute`, `work.complete` and `work.fail` may have `"agent": "<text>"`: the agent that did the work, for the profile named as `actor`, or for the generator of a `GENERATE` item.

- At most 200 characters, opaque, and without effect on permission or execution.
- Events that result have it as `agentId`.
- On work not done for an agent profile it is `INVALID_COMMAND`.

### New refusal codes

| `code` | Meaning |
| --- | --- |
| `INVALID_MODEL` | the model breaks a rule, or cannot be read; lists every problem |
| `INVALID_RULES` | the deployment rules are wrong, name an unknown adapter, or leave work without a route; lists them |
| `UNKNOWN_MODEL` | no such model or version |

`course.start` can also be refused with `INVALID_MODEL` or `INVALID_RULES`: a stored version may no longer fit a newer engine, or route work to an adapter that the operator has removed.

A problem is a `ValidationIssue` of runtime §1.8: `{ "rule": "12.5", "severity": "ERROR", "element": "grading", "message": "...", "line": 41, "column": 9 }`. `severity` is `ERROR` or `WARNING`. `line` and `column` are null for a fragment sent as JSON. `INVALID_FRAGMENT` uses the same form.

## Queries (§2)

| Operation | Result | Needs |
| --- | --- | --- |
| `models()` | name, title, latest version, when saved | `authors` or `manages` |
| `model(name, version?)` | both texts; every version with its time; and what starting needs: roles, provided attributes, inputs | `authors` or `manages` |

## Deployment (§7)

The deployment file becomes two: see [configuration.md](./configuration.md).

## HTTP (§8)

| Operation | Request |
| --- | --- |
| list models | `GET /models` |
| one model, the latest or a given version | `GET /models/{name}?version={n}` |

`GET /model` is removed. Everything else in §8 is unchanged.

| Status | When |
| --- | --- |
| 200 | any receipt, also `REFUSED` |
| 400 | not JSON, or a wrong parameter |
| 401 | no valid token |
| 403 | a query this adapter may not make |
| 404 | unknown path, course or model |
| 411, 413 | no length, or a body over 1 MiB |
| 503 | the engine cannot store; send the command again with the same `id` |

## Deleted courses

Any command or query about one is answered as for a course that does not exist. `course.start` with its name is refused with `ALREADY_STARTED`. Their events are gone from the feeds, so `seq` may have gaps: consumers must not expect consecutive numbers.

## Commands of no course

Once settled, the content of a command that belongs to no course is erased. Sent again, it is still recognised, and the receipt then has only `command`, `status` and `code`. Course names are kept after deletion, so they must not identify a person.

## Related amendment to docs/lpmn-runtime.md

- §1.8 `ValidationIssue` gets `line: Int?` and `column: Int?`, the place in the file; null for a fragment sent as data.
- §3.8 permits a simplified exploration: conditions and choices taken as free, and a `forEach` explored with at most two runs. An implementation says which it uses.
- §1.6 `Evidence`, §1.7 `Artifact`, §1.8 `GeneratedFragment` and §1.10 `LogEntry` get `agentId: String?`, the external system's identifier of the agent.
- §3.8 says whether failing counts as completing, for soundness: it does (decided 2026-12-17).
