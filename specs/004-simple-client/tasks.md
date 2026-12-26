---

description: "Task list for the client, the local engine and the API amendments"
---

# Tasks: A simple programming interface

**Input**: Design documents from `specs/004-simple-client/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: included, because the constitution requires an automated test for every change of behaviour
(Principle III). Within a phase they are written first, and fail until the code is there. The console has
no automated tests of its behaviour; it is checked with quickstart §4.

**Organization**: tasks are grouped by user story, so each story can be built and checked on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story of spec.md the task belongs to (US1–US5)
- Paths are from the repository root. *Contract* means the file in `contracts/` that is named. Rules are
  cited and not repeated; a task states one only where it narrows it.

---

## Phase 1: Setup

**Purpose**: what the new tests share.

- [X] T001 [P] Create the fixtures `src/engine/tests/fixtures/client/essay.yaml`, `engine.yaml` and `rules.yaml` with the model, engine configuration and deployment rules of `docs/lpmn-adapters.md` §2. Check the model with `uv run python src/tools/check_v5.py`
- [X] T002 [P] Add to `src/engine/tests/support.py`: `FixedClock` (has `now()`, `demo` and a time that only the test moves), and `serving(test, gateway, clock=None)`, which runs a `Server` in a thread with the tokens `token-of-<adapter>`, replaces its `clock` if one is given, stops it at the end of the test, and returns the address

---

## Phase 2: Foundational

**Purpose**: default rules, which a program without files needs (US3), the documented `limit`, which
following needs (US2), and the client's commands, queries and errors, which every story needs.

**⚠️ CRITICAL**: no user story can be finished before this phase.

### Amendments b and e: specification first (Principle I)

- [X] T003 Amend `docs/lpmn-api.md` as in *Contract* `api-amendment.md` b and e: `model.save` in §4, a part *Default rules* in §8 with the warning about the adapter that saves, `limit` and `performer` in §2 and §9, and a row for each in §11 *Decisions*
- [X] T004 [P] Tests of amendment b in `src/engine/tests/test_models_api.py`: saved without rules, with their text in the receipt; no `rules` in the receipt when they were sent; the same command again gives the same receipt; saving again makes no new version, also when the default rules were first written in another form (research R9); no root and two roots, with the candidates in the message; the latest version has other rules, or default rules of another adapter; an adapter with only `authors`; an adapter's name with `: ` in it; `rules: null` stays `INVALID_COMMAND`. Change `test_malformed` only where b removes the refusal (SC-005)
- [X] T005 Make the default rules in `_save_model` of `src/engine/lpmn_gateway.py` (research R9; `data-model.md` *Default rules*). Read the model before the rules, so that its problems are still refused with `INVALID_MODEL`. Run T004 until it passes
- [X] T006 [P] Tests of amendment e: in `src/engine/tests/test_gateway.py`, `limit=0` returns nothing and confirms up to `after`; in `src/engine/tests/test_server.py`, `limit` and `performer` over HTTP

### The client's basis

- [X] T007 Create `src/engine/tests/test_client.py` with tests over HTTP (T001, T002) of *Contract* `client.md`: every command and query method; a course name with `/` and a space; `Receipt.held`; `Refused` with `code`, `details` and `ended`; `RequestError` for 400, 401, 403 and 404, sent once; a lost answer and a 503 are sent again with the same id and content, then `Unavailable` with `command_id`; a redirect is not followed; an output named `by`; a `Work` from an old item without the new keys; the file copied alone into an empty folder can be imported with `python -I` (FR-002)
- [X] T008 Create `src/engine/lpmn_client.py`: the HTTP connection with `submit` and `query`, `connect`, and the errors `Refused`, `RequestError` and `Unavailable` (research R2–R4; `data-model.md` *Where a command can end*). The pauses can be set to nothing by a test
- [X] T009 Add to `src/engine/lpmn_client.py`: `Receipt`, `Ref`, `Client` with its commands (`link_person` included), its queries, `by_ref` and `by_id`, and `Work` with `complete`, `contribute`, `fail` and `link` (research R5; `data-model.md` *Rules*). Run T007 until it passes

**Checkpoint**: a test program can save a model, start a course and answer its work over HTTP. The gates pass.

---

## Phase 3: User Story 1 – Connect a system that does the work itself (P1) 🎯 MVP

**Goal**: an adapter is one function and one call.

**Independent Test**: spec US1, with the fixtures of T001.

- [X] T010 [US1] Tests of serving in `src/engine/tests/test_client.py`, one for each row of research R7 and each acceptance scenario of US1; also: `PERFORM` and `CHOOSE` raise `ValueError`; an exception with the text `secret` leaves it in no event and no command of the store (FR-009); work with two agent profiles; `SERVICE` and `GENERATE`, the latter with a refused fragment that is corrected by means of `work.refusal`; work that ends while the function runs; `serve` goes on after `Unavailable`
- [X] T011 [US1] Add `CannotDo`, `serve_once` and `serve` to `src/engine/lpmn_client.py` (*Contract* `client.md` *Serving*; `data-model.md` *Work that is served*). Only errors of the author's function count as its failure, not those of the client's own requests. Run T010 until it passes

**Checkpoint**: US1 works over HTTP.

---

## Phase 4: User Story 2 – Connect a system where people work (P1)

**Goal**: references, submissions and events, with at-least-once delivery handled by the client.

**Independent Test**: spec US2, with a simulated LMS that links late, delivers twice and loses its place.

- [X] T012 [US2] Tests in `src/engine/tests/test_client.py`: the acceptance scenarios of US2; `Ref` for work and people; `occurred_at` as text and as `datetime`; `follow_once` with a function and with a dictionary; more than one batch of events; after an error of the handler, that event comes again and those before it do not; `event.work` for the three `work.` types, and `event.receipt`
- [X] T013 [US2] Add `Event`, `follow_once` and `follow` to `src/engine/lpmn_client.py` (research R6; *Contract* `client.md` *Following*). Run T012 until it passes
- [X] T014 [US2] Test SC-003 in `src/engine/tests/test_client.py`: 100 courses, each with its own random seed, over a connection that loses commands before or after they arrive, sends some twice, and with adapters that are made anew in the middle. Every submission counts once and none is lost; check the store with `check_store`. No real pauses; under 30 seconds in all

**Checkpoint**: US1 and US2 work together in one course.

---

## Phase 5: User Story 3 – Run a course from a Python program (P1)

**Goal**: the same client without a server.

**Independent Test**: spec US3: the same program against a local engine and a server gives the same result.

- [X] T015 [P] [US3] Create `src/engine/tests/test_local.py` with tests of *Contract* `local-engine.md`: in memory without configuration, with a model saved without rules; with a file, closed and opened again; a file in use; a configuration with several adapters, their permissions, and `client()` without a name; time with and without `start`; `advance` by a duration, to a moment, and to the next deadline; a deadline takes effect before a query; going back raises `ValueError` and changes nothing; the three errors have the same type, `status` and `code` as over HTTP
- [X] T016 [US3] Create `src/engine/lpmn_local.py` with the connection to a gateway and `LocalEngine` (research R2, R3 and R8; `data-model.md` *Local engine*). Run T015 until it passes
- [X] T017 [US3] Test SC-004 in `src/engine/tests/test_local.py`: play each of the six scenarios once, with the people and answers of `src/engine/simulate.py` and a fixed seed, and record each command with its adapter, id and time. Give the record to a `LocalEngine` and to a server with a `FixedClock` (T002); receipts, events and the state of the course must be equal. If `simulate.py` needs a hook to record them, it stays without effect otherwise

**Checkpoint**: all P1 stories are done. The gates pass.

---

## Phase 6: User Story 4 – Fewer obligatory parts in the messages (P2)

**Goal**: amendments a, c and d, and the console's use of d.

**Independent Test**: spec US4: send the messages without the client. (Scenarios 3 and 4 are done in Phase 2.)

### Specification first (Principle I)

- [X] T018 [US4] Amend `docs/lpmn-api.md` as in *Contract* `api-amendment.md` a, c and d: `actor` and the details of refusals in §4, the table of keys in §3, and a row for each in §11 *Decisions*

### Tests

- [X] T019 [US4] Tests in `src/engine/tests/test_api.py`: a, for each row of its table and for `work.contribute` and `work.fail`; c, the keys of the five kinds are equal and have the empty values of the table, and `state` is null except for `AGENT`; d, for each row of its table, and several problems at once
- [X] T020 [P] [US4] Test in `src/engine/tests/test_gateway.py`: a command for an agent's work without `actor` that is held until its reference is linked is accepted; one repeated after acceptance gives the same receipt; a refused `course.start` and `course.enrol` pass `details` on

### Implementation

- [X] T021 [US4] Amendment a in `src/engine/lpmn_engine/api.py`: the actor of `AGENT` work with one profile, in one place for the three commands
- [X] T022 [US4] Amendment c in `_item` of `src/engine/lpmn_engine/api.py`: start from one set of empty values, a new one for each item
- [X] T023 [US4] Amendment d in `src/engine/lpmn_engine/engine.py`: `start` and `add_person` collect all problems by path before they refuse, and still change nothing (research R10). `cardinality_problem` is also used for calls and fragments, whose messages stay as they are. Run T019 and T020 until they pass
- [X] T024 [US4] In `src/engine/console/courses.js`, place the refusals of `course.start` and `course.enrol` by `details.problems`, several at once, and remove `placeOf` and its search in the message (FR-018). A problem without a field is shown above the buttons
- [X] T025 [US4] Run 4.1 to 4.5 of `specs/004-simple-client/quickstart.md` in the browser

**Checkpoint**: the messages of before the change still work (SC-005): in the existing tests only expected values have changed.

---

## Phase 7: User Story 5 – Learn it from guides that work (P2)

**Goal**: the shortest way comes first, and every example is a test.

**Independent Test**: spec US5; quickstart §3.

- [X] T026 [US5] Create `src/engine/tests/test_docs.py` (research R12): run the Python blocks of a document and check each `# →`; blocks with a file name are modules in a temporary folder. A test of its own gives it a broken example and expects the document and line in the message (SC-006). Apply it first to `docs/lpmn-engine-library.md` as it is today
- [X] T027 [US5] Move §6 to §9 of `docs/lpmn-engine-library.md` (`Engine`, records, expressions and types, other modules), with the errors that belong to them, to the new `docs/lpmn-engine-internals.md`, for contributors. Its examples must run by themselves
- [X] T028 [US5] Rewrite `docs/lpmn-engine-library.md`: first the local engine, with a program of at most 20 lines that ends a course with a deadline (SC-002); then `CourseApi` for programs with their own storage; then models. Adapt its examples to amendments c and d
- [X] T029 [US5] Rewrite `docs/lpmn-adapters.md`: §3 to §6 with the client, and a grader of at most 15 lines (SC-001); the messages themselves, for other languages, in a section of their own; the reference and the checklists reduced to what an author still has to do. It warns that a model saved without rules sends all work to the adapter that saves it
- [X] T030 [US5] In `src/engine/tests/test_docs.py`, cover the three documents. For the adapters guide, start a server with its three files, play its course with its adapters, and count the lines of the grader and of the first local program without comments and blank lines (SC-001, SC-002)
- [X] T031 [P] [US5] List the new document in `docs/README.md`, and correct what it says about the two guides

**Checkpoint**: quickstart 2.1, 2.2 and 2.6 pass.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T032 [P] Use the client in `src/engine/tests/test_lms.py` (*Acceptance*, except the test without a valid token) and, with one attempt, in `src/engine/tests/test_interrupt.py` (research R13). In `test_lms.py`, say why *Example* does not use it
- [X] T033 [P] Update `src/engine/README.md`: the two modules in *How it works*, the local engine in place of the `CourseApi` example, and *Not covered* if anything is left
- [X] T034 [P] Update §10 *Checked so far* and *What has to be built* of `docs/lpmn-api.md`
- [X] T035 Run all of quickstart §1, the slow tests included, and `simulate.py --restore-every-command` on SCN04 and SCN05
- [X] T036 Run quickstart §3 by hand from a fresh copy of the repository, and compare the existing tests with `git diff` (2.5). Record all results at the end of `specs/004-simple-client/quickstart.md`
- [X] T037 Review against Principle V: one responsibility per function in `src/engine/lpmn_client.py` and `src/engine/lpmn_local.py`, sections cited, no dead code

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup**: none.
- **Foundational**: T003 → T004 → T005; T006 after T003. T007 → T008 → T009 needs T001 and T002, and can run beside T003 to T006.
- **US1, US2**: need Phase 2, and are independent of each other in content. They share two files, so they are done one after the other.
- **US3**: needs Phase 2 (default rules, client). Its tests use only commands and queries, so it can run beside US1 and US2.
- **US4**: needs Phase 2 only for T003. It can be done at any time after it.
- **US5**: T026 needs nothing but T002. T028 needs US3. T029 needs US1, US2 and US4.
- **Polish**: after all stories.

### Parallel opportunities

- T001 beside T002.
- Amendment b (T003 to T006: API document, gateway) beside the client's basis (T007 to T009).
- US3 (`lpmn_local.py`, `test_local.py`) beside US1 and US2 (`lpmn_client.py`, `test_client.py`).
- US4 (engine, console) beside US1 to US3.
- T031 beside T029; T032, T033 and T034 beside each other.

---

## Parallel Example: after Phase 2

```text
Client:  T010 → T011 → T012 → T013 → T014
Local:   T015 → T016 → T017
Engine:  T018 → T019/T020 → T021 → T022 → T023 → T024 → T025
Guides:  T026 → T027          (T028 waits for Local; T029 waits for Client and Engine)
```

---

## Implementation Strategy

### MVP first

Phases 1 to 3: an AI grader is one function. Stop and check with the essay course.

### Incremental delivery

1. Foundational: default rules help every author, also without the client.
2. US1, US2, then US3 (all P1).
3. US4, then US5 (P2), because the guides describe the amended messages.

### Commits

One commit per phase. An amendment of the API document is always in the same commit as its code and tests
(Principle II): T003 with T004 to T006, T018 with T019 to T024.

## Notes

- The language, the example models and the Jjodel files are not touched.
- No real data: tests, guides and browser runs use synthetic people.
