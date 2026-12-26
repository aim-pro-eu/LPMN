# Research: A simple programming interface

The choices marked *(tried)* were checked on 2026-12-23 with a throwaway prototype of the client and the
local engine (about 140 lines, not kept). It ran the essay course of the adapters guide with an LMS, a
grader and a records system, in memory and over HTTP.

## R1. Where the code lives

- **Decision**: two new modules in `src/engine/`: `lpmn_client.py`, which imports only the standard
  library, and `lpmn_local.py`, which joins it to the gateway. Neither is part of the package
  `lpmn_engine`.
- **Rationale**: one folder on the import path serves both. An adapter elsewhere needs only a copy of
  `lpmn_client.py` (FR-002). `lpmn_engine` keeps its rule: no clock, network or files.
- **Alternatives**: a folder `src/client/`: a second import path for every Python user. An installable
  package: out of scope (spec, Assumptions).

## R2. One client, two connections *(tried)*

- **Decision**: `Client` has all the behaviour. It uses a *connection* with two operations, `submit(command)`
  and `query(path, parameters)`. `lpmn_client` has the one for HTTP, `lpmn_local` the one for a gateway
  in the same program. Both raise the same errors, and both give values that went through JSON.
- **Rationale**: the two cannot drift apart, because the difference is below everything an author sees
  (FR-015, SC-004). In the prototype, with the same command ids, both gave the same receipts, events and
  state, also when the grader failed or returned wrong values.
- The queries by path, with the checks of their parameters, are in one place, `Gateway.query`, which the server and
  the local connection both use. So a wrong parameter gives the same error in both. *(Added while building.)*
- **Note**: ids that the client makes are random and appear in `cause`. A comparison must give the ids.
- **Alternatives**: a local engine that starts a server on a port: needs a thread, a token and a port.

## R3. Errors

- **Decision**: three errors, told apart by what an author can do.

  | Error | When | What helps |
  | --- | --- | --- |
  | `Refused` | a receipt with `REFUSED` | depends on `code`; `ended` is true for `CLOSED` and `COURSE_ENDED` |
  | `RequestError` | 400, 401, 403, 404, 411, 413 | correct the program |
  | `Unavailable` | no answer, or 502, 503 or 504, after all attempts | try later with the same id |

- **Rationale**: FR-003, FR-004. A query that is not allowed is a `RequestError` with a `code`, since no
  command was refused. The local connection maps the gateway's exceptions to the same three.
- 502 and 504 come from a server in front of the engine, such as the one with TLS, while the engine restarts. The
  engine has not answered, so they are lost answers (FR-004). *(Added while building.)*
- `HELD` is no error: the command is safe with the gateway. The receipt has `held`.
- `lpmn_engine.Refused` stays as it is, for those who use the engine directly. The client cannot import it.

## R4. Sending again

- **Decision**: 6 attempts with pauses of 0.5, 1, 2, 4 and 8 seconds, as in the guide today; the number can
  be changed. The body is made once, so id and content stay the same. Redirects are not followed.
- **Rationale**: FR-004. The standard library would send the token on to the address of a redirect.

## R5. Work as an object

- **Decision**: `Work` gives the keys of the item under the names of the API (`work.completeBy`), and has
  `complete`, `contribute`, `fail` and `link`. Outputs are one dictionary. A key that an old stored event
  lacks has its empty value. Work can also be made from a reference or an id, without its item.
- **Rationale**: one concept has one name (constitution V), so the names are not changed to Python style. A
  dictionary keeps outputs apart from the arguments (spec, Edge Cases).
- A `Ref("user-7")` stands for the adapter's own name wherever an id can stand (FR-006).

## R6. Following events *(tried)*

- **Decision**: the client keeps no position. It asks without `after`, passes each event on, and then
  confirms the last one that was dealt with, with `GET /events?after=N&limit=0`. It does so also when the
  author's function raised an error.
- **Rationale**: FR-007. Without the confirmation, all events of the batch would come again, not only the one
  that failed. The gateway already accepts `limit=0`; amendment e documents it. When all went well, the
  request for the next batch, `after=N`, confirms this one, so nothing is asked twice. *(Simplified while building.)*
- `event.work` gives a `Work` for `work.opened`, `work.updated` and `work.closed`, so the author does not
  see that `data.work` has two forms. The events themselves stay as they are (FR-017).

## R7. Serving work *(tried)*

- **Decision**: for each open item of the kind: call the function, complete with what it returns.

  | What happens | Then |
  | --- | --- |
  | `CannotDo(code, message)` | `work.fail` at once, with both |
  | another exception | again; after the last try `work.fail` with `ADAPTER_ERROR` and the name of the exception's class |
  | refused: `INCOMPLETE`, `INVALID_VALUE`, `INVALID_FRAGMENT` | again, with the refusal in `work.refusal`; after the last try `work.fail` with that code |
  | refused, and `ended` | go on with the next work |
  | refused for another reason | raise it: the routes or the program are wrong |
  | held, or no answer | keep the command. As long as the work is open, send the same command again the next time, and do not do the work again |

- A held answer can still be refused, for example for a wrong value, and the work is then open with nobody working
  on it. The same command sent again has no effect and returns its current receipt (API §9), so the client learns of
  this without reading the feed, and tries again. *(Added while building.)*
- For `AGENT`, the actor is the first of `completeBy`. So it works for several profiles, and does not
  depend on amendment a.
- Between tries there is a pause of 1, then 2 seconds, which can be set to 0 for tests.
- **Continuous use**: `serve` and `follow` repeat every 2 seconds, and go on after `Unavailable`, with a line
  in the log of the program. `serve_once` and `follow_once` do one step and raise it (FR-010). In both, an
  error of the function that handles an event ends `follow`: the author decides what to do.

## R8. Time in the local engine

- **Decision**: with `start`, time stands still and moves only by `advance`. Without it, time is that of the
  computer, plus what was added by `advance`, as in the server's demo mode. Before every operation the
  gateway's `tick` is called, so no thread is needed (FR-013).
- **Rationale**: tests and simulations need a time that only they move; a real use needs real time. After a
  restart with a file, time is never before the last time stored.
- A file that another program uses is refused by the store already ("is in use by another program").
- The store had only the time of the last thing that happened. `Gateway.tick` got `keep`, with which `advance`
  stores the time in any case. A server does not use it: it would write to the disk twice a second. *(Added while building.)*

## R9. Amendment b: default rules

- **Decision**: made in the gateway, where the adapter's name is known. The root is the only process that is
  not named by `calls` or by `adaptive.fallback`. The latest version has "other rules" unless its rules,
  read as YAML, are only `course` and one route, `to` this adapter without conditions. If they are the
  default rules for the same root, their text is used again, so that a different way of writing them does
  not make a new version.
- **Checked**: each of the six example scenarios and the adaptive fixture has exactly one such process.
- **Limit**: a process that only generated fragments call counts as a second candidate, because nothing in
  the model uses it. Such a model needs rules. The message names the candidates.
- The adapter's name is written as a quoted text: it may have characters that mean something in YAML.
- `lpmn_admin.py save` still needs a file with rules: there is no adapter that saves.

## R10. Amendment d: details of a refused start

- **Decision**: the engine collects every problem of people, attributes and inputs before it refuses, in
  `details.problems` as for `INVALID_VALUE` elsewhere: path → message. Paths: `people.<role>`,
  `members.<person>.<attribute>`, `course.<attribute>`, `inputs.<name>`; for `course.enrol`: `person`,
  `roles.<role>`, `attributes.<attribute>`. The message has all of them, separated by `; `.
- **Rationale**: SC-007, and a trainer corrects everything at once. The code stays `INVALID_VALUE`. The
  message for a wrong value now names the attribute or input too (`hired of L1: 'x' is not a Int`), since several can
  stand beside each other. A message whose form is wrong, such as `people` that is no object, stays `INVALID_COMMAND` without problems.

## R11. Amendments a, c and e

- **a**: decided in `CourseApi`, when the command is applied, since only then is the work certain. The gateway
  passes a command without `actor` on, as it does today.
- **c**: `CourseApi._item` starts from one set of empty values (contracts/api-amendment.md) and fills in what
  the kind has. `state` is null except for `AGENT`, so nobody sees more than before (runtime §3.4.2).
- **e**: only documentation, with a test for each.
- The recorded courses in `tests/fixtures/snapshots/format-1` stay as a released engine wrote them. Their test adds the
  empty keys to the recorded items, which is what an adapter does with items stored before c. *(Added while building.)*

## R12. Examples as tests *(tried)*

- **Decision**: one test module reads the Python blocks of the guides. A `# →` gives the expected value of the
  expression before it. A block whose first line is a comment with a file name is a module that later blocks
  import. A failure names the document, the line and the expression.
- **Checked**: read this way, all 67 values that the library guide shows today are right, in under a second.
- **While building**: a block that is a file can also be YAML, so the guides' models and configurations are tested
  too. The adapters guide is played as well: its programs run as processes against a server, in the order of the
  guide, until the course ends. The messages for other languages are `http` blocks; each request is sent, and the
  answer must have every key and value that is printed. Shell commands are not in the tests: they need the fixed
  port, and are run by hand (quickstart §3).
- **Alternatives**: `doctest`: needs `>>>` before each line, so readers could not copy the examples.

## R13. The existing HTTP tests

| Test | Uses the client |
| --- | --- |
| `test_lms.py` | *Example* no: it shows that the document alone is enough. *Acceptance* yes, except the test without a valid token |
| `test_interrupt.py` | yes, with one attempt, since it has to notice each lost answer |
| `test_server.py`, `test_malformed.py` | no: they test the connection and malformed requests |
| `test_load.py` | no: it measures the server over kept connections |
