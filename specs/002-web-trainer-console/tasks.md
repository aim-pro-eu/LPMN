---

description: "Task list for the web trainer console"
---

# Tasks: Web Trainer Console for LPMN Courses

**Input**: Design documents from `specs/002-web-trainer-console/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: included for the engine and the server, because the constitution requires an automated
test for every change of behaviour (Principle III) and the contracts list them. The console has no
automated tests (research R10); it is validated with the quickstart's browser scenarios.

**Organization**: tasks are grouped by user story, so each story can be built and checked on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story of spec.md the task belongs to (US1–US4)
- Paths are from the repository root. Field citations such as `data-model.md` `ProgressEntry.status`
  point to the canonical rule; a task states a constraint only where it narrows that rule.

---

## Phase 1: Setup

**Purpose**: the files every later phase builds on.

- [X] T001 Create the branch `002-web-trainer-console` from `main` and commit the design documents in `specs/002-web-trainer-console/` there, so implementation commits land on the feature branch
- [X] T002 Run the three quality gates of `.specify/memory/constitution.md` (check_v5 on `docs/examples/*.yaml`, `unittest discover -s src/engine/tests`, `src/engine/simulate.py`) and note in `specs/002-web-trainer-console/quickstart.md` §1 any gate that already fails on `main`, so later failures are not blamed on this feature

---

## Phase 2: Foundational (console split, no behaviour change)

**Purpose**: split `src/engine/console/app.js` into the modules of research R8, so the new views have
somewhere to go. Behaviour must stay exactly as today.

**⚠️ CRITICAL**: US1–US4 console work starts only after this phase. Specification and engine work of US3 (T024–T033)
does not depend on it and may start at once.

- [X] T003 Switch `src/engine/console/index.html` to `<script type="module" src="app.js">` and add `gateway.js`, `dom.js`, `values.js`, `work.js`, `courses.js`, `models.js`, `status.js` to `PAGES` in `src/engine/lpmn_server.py` (served as `text/javascript`)
- [X] T004 [P] Move `el`, `$` and the form controls (`control`, `field`, `objectControl`, `listControl`, `groupsControl`, `collect`, `options`, `dialog`) from `src/engine/console/app.js` to `src/engine/console/dom.js`, exported
- [X] T005 [P] Move the token handling, `call`, `send`, `once`, `explain`, `say` and the event loop `follow` from `src/engine/console/app.js` to `src/engine/console/gateway.js`; `follow` gains a subscriber list so views can react to events (needed by T042)
- [X] T006 In `main()` of `src/engine/lpmn_server.py`, print the console link as `#token=…&adapter=…` (the `--console` name; `contracts/console-access.md`); in `src/engine/console/gateway.js`, read `adapter=` with the token and keep both as `data-model.md` `BrowserState.token` and `data-model.md` `BrowserState.adapter`; add a test to `src/engine/tests/test_server.py` that the printed link has `adapter=` (depends on T005)
- [X] T007 [P] Create `src/engine/console/values.js`: one exported `show(value)` that writes every value as the API encodes it (`encode` in `src/engine/lpmn_engine/api.py`: ids, ISO times, durations in seconds, `@element`, lists) readably (time in local time, duration in days/hours/minutes, person by id and by the name in `data-model.md` `BrowserState.names` when known, set as its size and expandable); replace the value formatting now in `app.js` with it
- [X] T008 Move the open-work list, detail and answering (`drawList`, `drawDetail`, `select`, `finish`, `forWhom`, `due`, `tellEnd`) to `src/engine/console/work.js` (depends on T004, T005, T007)
- [X] T009 Move the start and enrol dialogs (`startDialog`, `enrolDialog`, `aboutModel`, `attributesTable`) and the course selector to `src/engine/console/courses.js` (depends on T004, T005)
- [X] T010 Reduce `src/engine/console/app.js` to the page: header, navigation between the views *Models*, *Courses* (today's work view), *Status*, and `load`; add the view containers and the navigation to `src/engine/console/index.html` (depends on T008, T009)
- [X] T011 Check by hand that today's flow is unchanged: with a model saved by `lpmn_admin.py`, start a course, answer work, enrol a person, skip to a deadline (quickstart 3.8 and 3.11, without the status view); fix any regression in `src/engine/console/`

**Checkpoint**: the console works as before, from modules, with empty *Models* and *Status* views.

---

## Phase 3: User Story 1 – Upload an LPMN model (P1) 🎯 MVP

**Goal**: save a model, with or without rules, from the browser, and see its version or every problem.

**Independent test**: quickstart 3.2–3.7, with the server started with the `#token=…&adapter=…` link
that Phase 2 prints (or `--demo` once US4 is done); `test_models_api.py` for SC-003.

- [X] T012 [US1] In `src/engine/console/models.js`, draw the list of models from `GET /models` (title, `data-model.md` `ModelVersion.name`, latest version, `data-model.md` `ModelVersion.savedAt`) and, on choosing one, its versions from `GET /models/{name}`; a version whose `data-model.md` `ModelVersion.start` is null is marked "cannot be started" (contracts/console-views.md *Models*)
- [X] T013 [US1] In `src/engine/console/models.js`, add the upload form: a file chooser and a drop zone, one model file (required) and one rules file (optional); read both as text; refuse before sending an empty file, a file that is not valid UTF-8, or a `model.save` command over 1 MiB (`MAX_BODY` in `src/engine/lpmn_server.py`), each with its reason (research R9)
- [X] T014 [US1] In `src/engine/console/models.js`, build the default rules of research R5 when no rules file is given: offer the names from lines `- process: <name>` under `processes:`, preselect the first, ask nothing when there is one; text per `data-model.md` `DeploymentRules.course`, `data-model.md` `DeploymentRules.routes` (to the adapter in `data-model.md` `BrowserState.adapter`), with `data-model.md` `DeploymentRules.completion` and `data-model.md` `DeploymentRules.agents` left out
- [X] T015 [US1] In `src/engine/console/models.js`, send `model.save` with `data-model.md` `ModelVersion.model` and `data-model.md` `ModelVersion.rules` through `send` of `gateway.js` and show the receipt: "Saved as *name* version *n*" (`data-model.md` `ModelVersion.name`, `data-model.md` `ModelVersion.version`), "Nothing changed: same as version *n*" when `new` is false, the warnings, and "Saved with the default rules …" when T014's rules were used; refresh the list
- [X] T016 [US1] In `src/engine/console/models.js`, show a refusal with `INVALID_MODEL` or `INVALID_RULES` as a table of `rule`, `severity`, `element`, `line:column` (blank when null), `message` from `details.problems`; any other code as its message
- [X] T017 [P] [US1] In `src/engine/tests/test_models_api.py`, for every file in `src/engine/tests/fixtures/invalid/`, check that the `problems` of a refused `model.save` are the problems `src/tools/check_v5.py` reports, with the same rule, element, line and column (SC-003); the console then shows `details.problems` exactly as received
- [X] T018 [P] [US1] Add the styles of the drop zone, model list and problems table to `src/engine/console/style.css`

**Checkpoint**: models can be saved and inspected from the browser.

---

## Phase 4: User Story 2 – Create a course from an uploaded model (P1)

**Goal**: start a course from any stored model and version, and run it.

**Independent test**: quickstart 3.8 and 3.9 after saving SCN01 (by US1, or by `lpmn_admin.py`).

- [X] T019 [US2] In `src/engine/console/models.js`, add *Start a course* to each model and version that can be started; it opens the start dialog of `src/engine/console/courses.js` for that model and `data-model.md` `ModelVersion.version`
- [X] T020 [US2] In `src/engine/console/courses.js`, let the start dialog choose the version (default the latest) and build its fields from `data-model.md` `ModelVersion.start`: people per role with min/max, provided member and course attributes, process inputs; mark the required ones
- [X] T021 [US2] In `src/engine/console/courses.js`, show a `course.start` refusal next to a field when its `details` or message names one (for example `people.LEARNER`, `members.L1`, or the name for `data-model.md` `Course.course`), otherwise above the form; keep what was typed. First check what the engine does with `people: { LEARNER: [L1, L1] }` and with one id under two roles: if it refuses, show the refusal; if it accepts, record it as an open question in `src/engine/README.md` and raise it for `docs/lpmn-api.md`, without adding the rule only in the console (Principle I)
- [X] T022 [US2] In `src/engine/console/courses.js`, list the courses from `GET /courses` with `data-model.md` `Course.model`, `data-model.md` `Course.version` and `data-model.md` `Course.status`, and switch the selected course from the list as well as from the header
- [X] T023 [P] [US2] Add the styles of the course list and field errors to `src/engine/console/style.css`

**Checkpoint**: US1 + US2 make a complete demo without the status view.

---

## Phase 5: User Story 3 – See the status of a course (P2)

**Goal**: progress, mastery and variables of a course, current within 5 seconds.

**Independent test**: quickstart 3.10–3.12, and `unittest` for the engine part.

### Specification first (Principle I)

- [X] T024 [US3] Amend `docs/lpmn-api.md` §2 with the whole section *Text to add to api §2* of `specs/002-web-trainer-console/contracts/course-query.md` (the new keys, the example answer and its key table, and *Can still start*), as a subsection *The state of a course*, and add `competences`, `progress`, `runs` to the description of `GET /courses/{course}` in §8; get the maintainer's approval before the engine tasks T027–T033 are merged

### Tests (write first; they fail until T027–T032)

- [X] T025 [P] [US3] Add small dedicated models in `src/engine/tests/fixtures/progress/`: `sequence.yaml`, `branches.yaml` (an `if` and a choice), `foreach.yaml` (three learners), `calls.yaml`, `parallel.yaml`, `repeat.yaml`, `jump.yaml` (a handler jumping back), each valid for `src/tools/check_v5.py`
- [X] T026 [US3] Write `src/engine/tests/test_progress.py` with every case of `contracts/course-query.md` *Tests* except the examples, and one case per row of its *Can still start* table, through `CourseApi.course()` on the fixtures of T025

### Engine

- [X] T027 [US3] Create `src/engine/lpmn_engine/progress.py` with `progress(engine) -> list`: the activities of the root process and of the processes it calls, depth-first in text order, fragments excluded, a process called by several activities listed once under its first caller with the counts of all its calls; fields per `data-model.md` `ProgressEntry.activity`, `data-model.md` `ProgressEntry.process`, `data-model.md` `ProgressEntry.depth`; counts per `data-model.md` `ProgressEntry.runs` from `Engine.closed` and the live frames (an instance waiting for an agent counts as open)
- [X] T028 [US3] In `src/engine/lpmn_engine/progress.py`, decide "can still start" from the live frames by *Can still start* in `docs/lpmn-api.md` §2 (from T024), citing the runtime section of each row, and set `data-model.md` `ProgressEntry.status`; cite `api §2` and `runtime §4.10` for the jump-back case
- [X] T029 [US3] In `src/engine/lpmn_engine/progress.py`, add `runs(engine) -> list` per `data-model.md` `ProcessRun.process`, `data-model.md` `ProcessRun.calledBy`, `data-model.md` `ProcessRun.member`, `data-model.md` `ProcessRun.group`, `data-model.md` `ProcessRun.inputs`, `data-model.md` `ProcessRun.outputs`, values written with `encode` of `api.py`
- [X] T030 [US3] In `CourseApi.course` of `src/engine/lpmn_engine/api.py`, add `competences` (`data-model.md` `Competence.name`, `data-model.md` `Competence.title`), `progress` and `runs` from `progress.py`; check that `Gateway.course` in `src/engine/lpmn_gateway.py` passes them on unchanged
- [X] T031 [US3] In `src/engine/simulate.py`, check at the end of every course that each `progress` entry is `COMPLETED` or `SKIPPED`, and exit with status 1 otherwise; this covers the six examples (`contracts/course-query.md` *Tests*, last case)
- [X] T032 [US3] Run `uv run python -m unittest discover -s src/engine/tests` and `uv run python src/engine/simulate.py` until both pass; a failing example is judged against the specification, never changed only to pass (Principle III)
- [X] T033 [US3] Document the new keys in `src/engine/README.md` (*How it works*: `progress.py`) and point to `docs/lpmn-api.md` §2 for their meaning

### Console

- [X] T034 [US3] Create `src/engine/console/status.js`: the summary (status, `error` for a failed course, model and version, clock, next deadline) and the overall percentage of FR-012b: `COMPLETED` over all entries minus `SKIPPED`, rounded down, 100% when `data-model.md` `Course.status` is `COMPLETED`
- [X] T035 [US3] In `src/engine/console/status.js`, draw one progress row per entry, indented by `data-model.md` `ProgressEntry.depth`, with its status and "*n* of *m* done" when `data-model.md` `ProgressEntry.runs.started` > 1, plus timed-out and failed counts when not zero; `SKIPPED` rows greyed out
- [X] T036 [US3] In `src/engine/console/status.js`, draw the learner table: one row per member of `data-model.md` `Course.people`, one column per `Competence` in order (value and a bar, empty when absent from `data-model.md` `Course.state.members` mastery), then the member attributes of `data-model.md` `Course.state.members`; headers stay in view when it scrolls
- [X] T037 [US3] In `src/engine/console/status.js`, list the course variables (`data-model.md` `Course.state.course`, `data-model.md` `Course.outputs`) and one collapsed group per `ProcessRun` (process, called by, member or group; inside, inputs and outputs), all values through `values.js`
- [X] T038 [US3] In `src/engine/console/status.js`, refresh from `GET /courses/{course}` after every event of that course (subscriber of T005) and at least every 3 seconds while the view is shown (research R7); compare with `data-model.md` `BrowserState.lastShown` and highlight changed values for 3 seconds; stop the timer when the view is hidden
- [X] T039 [P] [US3] Add the styles of the summary, progress rows, mastery bars, sticky headers, collapsed runs and the change highlight to `src/engine/console/style.css`

**Checkpoint**: the status view shows the engine's values (quickstart §4) and follows the course.

---

## Phase 6: User Story 4 – Use the console without signing in (P3)

**Goal**: the bare address works in demo mode, and every view says it is a demo.

**Independent test**: quickstart 3.1 and §5; `test_server.py`.

- [ ] T040 [P] [US4] Add to `src/engine/tests/test_server.py` the first four cases of `contracts/console-access.md` *Tests* (the fifth is in T006)
- [ ] T041 [US4] In `src/engine/lpmn_server.py`, answer `GET /console/access` only with `--demo` and a `Host` of `127.0.0.1:<port>` or `localhost:<port>` (403 otherwise, 404 without `--demo`), with no CORS header; with `--demo`, print the bare address instead of the link (`contracts/console-access.md`)
- [ ] T042 [US4] In `src/engine/console/gateway.js`, add `/console/access` as step 2 of the order in `contracts/console-access.md` *The page*, after the link read in Phase 2, for `data-model.md` `BrowserState.token` and `data-model.md` `BrowserState.adapter`; without either, show how to start the server with `--demo` or to use the printed link
- [ ] T043 [US4] Show the demo notice of `contracts/console-access.md` in the header of `src/engine/console/index.html`, on every view, not dismissable, styled in `src/engine/console/style.css`

**Checkpoint**: all four stories work; quickstart 3.1 passes in a fresh private window.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [ ] T044 [P] Update `src/engine/README.md` *The trainer console* and *Running it*: upload, default rules, status view, `--demo` access and its trade-off (anyone on this computer can get the console's token), the new console files in *How it works*; list `/console/access` under the console as a route that is not part of the API
- [ ] T045 [P] Handle the engine being unreachable in every new view the way the work view does (`#offline` notice, typed values kept, resume on reconnect) in `src/engine/console/models.js`, `courses.js`, `status.js` (spec edge cases; quickstart 3.14)
- [ ] T046 Review `src/engine/` against Principle V: one responsibility per console module, no dead or commented-out code left from the split, `progress.py` cites its sections, errors name the element and rule
- [ ] T047 Run the three quality gates of `.specify/memory/constitution.md` from the repository root; all must pass
- [ ] T048 Run every scenario of `specs/002-web-trainer-console/quickstart.md` (3.1–3.15, §4, §5) in the built-in browser and record the results at the end of that file

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (1)** → **Foundational (2)** → console work of US1–US4.
- **US3 engine part (T024–T033)** depends only on Setup: it can run beside Phase 2 and US1–US2.
- **Polish (7)** after the stories wanted.

### User story dependencies

- **US1 (P1)**: after Phase 2, which provides the adapter name that T014 needs (T006).
- **US2 (P1)**: after Phase 2. Needs a stored model, from US1 or from `lpmn_admin.py`; T019 touches `models.js`, so it follows T012–T016.
- **US3 (P2)**: console part (T034–T039) after Phase 2 and T030.
- **US4 (P3)**: after Phase 2 (T042 extends the access in `gateway.js` from T005 and T006).

### Within each story

- Specification (T024) before the engine code it describes is merged.
- Tests (T017, T025–T026, T040) before the code they test, failing first; T017 checks behaviour that already exists, so it may pass at once.
- `progress.py` (T027–T029) before `api.py` (T030) before the console (T034+).

### Parallel opportunities

- T004, T005, T007 (different new files).
- The whole US3 engine part (T024–T033) beside Phase 2, US1 and US2.
- Style tasks T018, T023, T039 beside their stories' script tasks.
- T040 beside T041–T043 (test first); T044, T045 in Polish.

---

## Parallel Example: Phase 2 with the US3 engine part

```text
Task: "T004 Move el, $ and the form controls to src/engine/console/dom.js"
Task: "T005 Move token handling, call, send and follow to src/engine/console/gateway.js"
Task: "T007 Create src/engine/console/values.js"
Task: "T025 Add progress fixtures in src/engine/tests/fixtures/progress/"
Task: "T026 Write src/engine/tests/test_progress.py"
```

## Parallel Example: User Story 3

```text
Task: "T027–T029 src/engine/lpmn_engine/progress.py"      # one file, in order
Task: "T039 status styles in src/engine/console/style.css"
```

---

## Implementation Strategy

### MVP first

1. Phase 1 and Phase 2 (the console still works as before).
2. US1: upload from the browser. Validate with quickstart 3.2–3.7.
3. US2: start a course from it. With US1 this is a working demo without the status view.

### Incremental delivery

4. US3: the API amendment and engine first (can be ready early, in parallel), then the status view.
5. US4: demo access and notice.
6. Polish and the full quickstart.

### Commits

One commit per task or small group. T024 and T027–T033 go in one change set or a set merged together
(Principle II); the change description says the metamodel, examples and Jjodel files are unaffected.

---

## Notes

- [P] tasks touch different files and wait for nothing unfinished.
- Stop at any checkpoint to validate a story on its own.
- No example in `docs/examples/` is changed by this feature.
