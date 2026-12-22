# Research: Web Trainer Console for LPMN Courses

What the existing code gives, what it lacks, and the decisions that close each gap. Sections cited as
`api §4` are in `docs/lpmn-api.md`, `metamodel §6.2` in `docs/lpmn-metamodel.md`, and so on.

## What exists

| Need (spec) | Exists | Where |
| --- | --- | --- |
| Save a model with its rules, get version or problems (FR-003, FR-005) | yes: `model.save`, receipt with `model` or `details.problems` | api §4, `lpmn_gateway.py` `_save_model` |
| List models and versions, what a start needs (FR-006, FR-008) | yes: `models()`, `model(name, version)` with `versions` and `start` | api §2, `lpmn_gateway.py` `model`, `_about` |
| Start a course, enrol, answer work (FR-007, FR-011) | yes, in the console | `console/app.js` `startDialog`, `enrolDialog`, `finish` |
| List courses (FR-010) | yes: `courses()` | `lpmn_gateway.py` `courses` |
| Course status, clock, course and member state with mastery (FR-012, FR-013, FR-014) | partly: `course()` has `status`, `now`, `people`, `outputs`, `state.course`, `state.members` (attributes + mastery), `state.groups` | `lpmn_engine/api.py` `CourseApi.course` |
| Progress of activities (FR-012a, FR-012b) | **no** | — |
| Variables of running process runs (FR-014a) | **no**: only the root process's `outputs` | — |
| The model's competences, for empty mastery cells (FR-013) | **no**: `mastery` has only the competences with a value | — |
| No login (FR-016) | partly: the server prints a URL with `#token=`; the bare address shows nothing | `lpmn_server.py` `main`, `console/app.js` |
| The engine config lets the console save models (assumption) | yes: `trainer-console: { authors: true, manages: true, observes: [facts] }` | `deployments/engine.yaml` |

## R1. Progress and process-run variables come from the engine, through an amended `course` query

**Decision**: amend api §2 (and the HTTP binding in §8) so that `course(course)` also returns
`competences`, `progress` and `runs`, as defined in [contracts/course-query.md](contracts/course-query.md).
The engine computes them from the state it already keeps; nothing new is saved, so the snapshot
format stays at 1.

**Rationale**: the console must not interpret models (constitution Principle I: one source; the
console's header comment: "It knows nothing of any model"). Progress depends on the expanded model
(shorthands, called processes, fragments), which only the engine's loader knows. A route outside the
API would add an API feature in code, which Principle I forbids. The amendment is additive: existing
adapters ignore the new keys.

**Alternatives considered**:
- *Derive progress in the browser from the model text and the event feed*: needs a YAML parser and a
  second implementation of the notation's shorthands; and the feed shows only work routed to the
  console, so work routed elsewhere would be missed.
- *A console-only HTTP route*: an undocumented API dialect (Principle I).
- *Save per-activity counters in the snapshot*: needs snapshot format 2 and a converter (snapshot
  contract, rule 5) for data that can be derived.

## R2. How progress is derived

**Decision**:
- **Which activities**: every activity node of the root process, and of the processes it calls
  (`calls`), depth-first in the order of the text; a called process's activities are nested under
  the calling activity. Activities of generated fragments are not listed; the adaptive activity
  itself is. Activity names are unique in a model (metamodel §12.1), so the name identifies the node.
- **Runs**: counted from the engine's records: `started` from the saved counter of instance ids
  (`activity#n`), ended instances in `Engine.closed` (with their reason) and open ones in the live
  frames. An instance waiting for an agent counts as open. *Found while implementing:* `closed` held
  only work items, so an activity with `calls` or `adaptive` left no record of how it ended. The
  engine now also records there how every instance ended (`SKIPPED` for one that never ran, which is
  not counted). The snapshot format is unchanged.
- **Can still start**: per kind of live part, as in the table *Can still start* of
  [contracts/course-query.md](contracts/course-query.md). An ended course has nothing that can start.
- **Called by several activities**: a process is listed once, under its first caller in text order,
  with the counts of all its calls; counting per caller would need state the engine does not keep.
- **Status**: `NOT_REACHED` (no run, can still start), `OPEN` (a run started, and one is open or more
  can start), `COMPLETED` (a run started, none open, none can start), `SKIPPED` (no run, none can
  start: a branch not taken, a jump past it, or the course ended).
- **Percentage** (in the console, FR-012b): `COMPLETED` over all listed activities minus `SKIPPED`;
  a course whose status is `COMPLETED` shows 100%.

**Rationale**: everything needed is in the engine's live state; it matches the spec's states and
FR-012a's "no more can start".

**Known limit**: a jump back (runtime §4.10) can make a `COMPLETED` activity `OPEN` again, and lower
the percentage. That is what happened in the course, so the console shows it. Recorded in the API
amendment.

**Alternatives considered**: counting only instances (no `SKIPPED`), which makes the percentage
never reach 100% when a branch is not taken.

## R3. Process-run variables are the inputs and outputs of running processes

**Decision**: `runs` lists every live process frame except the root's: process name, the activity
instance that called it, its `member` and `group` if inherited, its `inputs` (read-only, metamodel §4)
and its `outputs` as written so far. LPMN has no other process-local variables: state is member,
group or course state (metamodel §6.2). The root process's outputs stay in `outputs`.

**Rationale**: maps the clarified "variables of each running process run" onto the only per-run
values the language has, with the language's own names.

## R4. The competences come with the course

**Decision**: `course()` returns `competences: [{ name, title }]` of the course's model version, in
model order, so the mastery table has one column per competence (FR-013) even before anyone has a
value.

**Alternative considered**: adding them to `model().start`; rejected because the status view would
then need a second query per refresh, and the course's own version is what matters.

## R5. Default deployment rules

**Decision**: when no rules file is uploaded, the console sends, with the model text:

```yaml
course: <root process chosen by the presenter>
routes:
  - { to: <the adapter the console works as> }
```

`completion` is left out, so the engine's default (`TRAINER`) applies (api §8). The console offers the
root processes by reading the lines `- process: <name>` under `processes:` (notation §4: every model
lists its processes so); it preselects the first, and with one process asks nothing. The engine
remains the judge: a wrong name is refused with `INVALID_RULES`, shown like any other problem.

**Rationale**: the rules are an ordinary rules text stored with the version (spec assumption), and
one route without conditions also covers fragments (api §8). Reading the process names is a
convenience for the form, not an interpretation of the model.

**Alternatives considered**: a new optional `rules` in `model.save` (an API change for a console
convenience); asking the presenter to type the process name (error-prone in a demo).

## R6. Access without login: the token is handed to the page only in demo mode

**Decision**: with `--demo`, the server answers `GET /console/access` with the console adapter's name
and token, so opening the bare address works. It answers only when the `Host` header is
`127.0.0.1:<port>` or `localhost:<port>`, which blocks DNS rebinding; no CORS headers are sent, so
other sites cannot read it. Without `--demo` the route does not exist, and the console keeps the
printed link, now `#token=…&adapter=…`. The demo notice (FR-017) is always shown. See
[contracts/console-access.md](contracts/console-access.md).

**Rationale**: the adapter still authenticates with its token, as api §7 and §9 require; only the
way the page gets it changes, and only in a mode that is already marked as a demo. The server keeps
listening on 127.0.0.1 only.

**Alternatives considered**: removing tokens from the server (changes api §9 for every adapter);
keeping only the `#token=…&adapter=…` link (the bare address fails, against US4).

## R7. Staying current within 5 seconds

**Decision**: the console already reads `/events` in a loop (`follow`). While the status view is
open, it also queries `course()` after any event of that course and at least every 3 seconds, and
compares the new values with the shown ones to highlight changes (FR-015).

**Rationale**: the feed carries only the console's own work and the facts; work routed to other
adapters can change progress with no event for the console. A 3-second query of one course is cheap
(SC-004: 5 s).

## R8. Console code layout

**Decision**: split `console/app.js` (about 500 lines) into ES modules served by the engine, with no
build step and no dependency:

| Module | Responsibility |
| --- | --- |
| `gateway.js` | token, `call`, `send`, the event loop |
| `dom.js` | `el` and the shared form controls |
| `values.js` | writing every LPMN value readably (snapshot "Values" table, plus durations and sets) |
| `work.js` | open work: list, detail, answering (today's console) |
| `models.js` | upload, problems, models and versions, default rules |
| `courses.js` | start and enrol dialogs, course list |
| `status.js` | the status view: progress, mastery table, variables |
| `app.js` | the page: navigation between the views |

`lpmn_server.py`'s `PAGES` lists the new files. The CSP already allows `script-src 'self'`, which
covers modules.

**Rationale**: Principle V (one responsibility per module); the existing file would double in size.

**Alternatives considered**: one larger `app.js` (hard to read); a framework (a dependency with no
present need, Principle V).

## R9. Upload

**Decision**: a file chooser and a drop zone, each taking one model file and, optionally, one rules
file; the files are read as text in the browser and sent in `model.save`. Before sending, the console
checks that each file is non-empty UTF-8 text and that the command stays under the server's 1 MiB
limit (`MAX_BODY`); the reference examples are 16–28 KB. Anything else, including YAML errors, is the
engine's to report.

## R10. Testing

**Decision**:
- Python `unittest`, in `src/engine/tests/`: the new `course()` keys on small dedicated models
  (sequence, choice with a branch not taken, `forEach`, `calls`, a jump back, an ended course), and on
  all six examples through the simulator; `/console/access` in `test_server.py` (demo only, `Host`
  check).
- The console: the quickstart's browser scenarios, run by hand or with the built-in browser. No
  JavaScript test framework is added (Principle V: no dependency without a present need).

## Open questions for the specification

None new. The jump-back behaviour of R2 is written into the API amendment.
