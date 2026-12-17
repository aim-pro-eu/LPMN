# Tasks: LPMN Execution Engine

**Input**: design documents in `specs/001-lpmn-execution-engine/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md) (R1 to R14), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: included, because FR-029, SC-002, SC-003 and Principle III of the constitution require them. In each story, write the tests first and see them fail.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel with other tasks, once those it depends on are done: it changes other files
- **[US1]** to **[US5]**: the user story of [spec.md](./spec.md)
- Paths are from the repository root. "Gates" are the three commands of the constitution (Quality Gates)

## Rules for every task

- Cite document and section in code and test docstrings, for example `runtime §3.6` (Principle V).
- Never change an example in `docs/examples/` only to make code pass (Principle III). If one is refused, stop and raise it.
- If the specification is silent or contradictory, add the question to `src/engine/README.md` and keep the working answer. Do not decide it in code alone.
- The gates pass at the end of every phase.
- Keep existing tests, unless they contradict the specification or test what a task removes. Say which, and why, in the commit.

---

## Phase 1: Setup

**Purpose**: a known starting point

- [x] T001 Run the gates and note the number of tests and the results per scenario in the commit message or pull request, as the baseline for FR-002; no file changes except, if one fails, a note in `src/engine/README.md`
- [x] T002 [P] Ignore stores and secrets in `.gitignore`: `*.db`, `*.db-wal`, `*.db-shm`, `*.jsonl`, `*.tokens.json`. They hold learners' work and adapter tokens
- [x] T003 [P] Create `src/engine/tests/support.py` with what several test files need: a minimal valid model, a temporary store path, and a decorator that skips slow tests unless `LPMN_SLOW_TESTS=1`; create `src/engine/tests/fixtures/`

---

## Phase 2: Foundational

**Purpose**: the specification, and the storage of models that every story builds on

**T004 was decided by the user on 2026-12-17**: amendments approved, failing counts as completing, no prototype stores to convert. Nothing waits for it any more.

- [x] T004 Get the user's decision on the amendments in `specs/001-lpmn-execution-engine/contracts/api-amendment.md` and `contracts/configuration.md`, on question 1 of `research.md` (does failing count as completing?), and on R5 (stores of the prototype are not converted); record the answers in those files
- [x] T005 Amend `docs/lpmn-api.md` as in `contracts/api-amendment.md` and `contracts/configuration.md`: §2 queries, §4 commands, receipts and codes, §6 `agentId` and model version in events, §7 split in two and the `agents` limits, §8 operations, status codes and gaps in `seq`, §10 decisions (depends on T004)
- [x] T006 [P] Amend `docs/lpmn-runtime.md`: `agentId: String?` in §1.6 `Evidence`, §1.7 `Artifact`, §1.8 `GeneratedFragment` and §1.10 `LogEntry`; `line` and `column` in §1.8 `ValidationIssue`; soundness, failure and the permitted simplification in §3.8, as in `contracts/api-amendment.md` (depends on T004)
- [x] T007 Define the record `ValidationIssue` of runtime §1.8 (data-model.md, `ValidationIssue.line`, `ValidationIssue.column`) in `src/engine/lpmn_engine/model.py`, and let `ModelError` carry a list of them, with its present text unchanged (depends on T006)
- [x] T008 [P] Write `src/engine/tests/test_config.py`: each check in `contracts/configuration.md`, including `adapters` refused in the deployment rules, an unknown adapter, and work without a route (depends on T005)
- [x] T009 Create `src/engine/lpmn_config.py` with `EngineConfig` and `DeploymentRules`, moving the checks out of `Deployment` in `src/engine/lpmn_gateway.py`. Until US3, `Deployment` stays as a thin wrapper that splits the single file (depends on T007, T008)
- [x] T010 [P] Write the model part of `src/engine/tests/test_store.py`: numbering, identical content, returning to an older text, immutability, file mode 0600, a second opener refused, an unknown schema refused with the file unchanged
- [x] T011 Create `src/engine/lpmn_store.py`: opening with the settings of research R1, the exclusive lock, `meta` (data-model.md, `meta.schema`), and `model_version` (data-model.md, `model_version.name`, `model_version.version`, `model_version.model`, `model_version.rules`, `model_version.saved_by`, `model_version.checksum`) with save, list and fetch (depends on T010)

**Checkpoint**: the specification covers everything new. Models can be stored and read back.

---

## Phase 3: User Story 1 - Check a model before using it (Priority: P1) 🎯 MVP

**Goal**: one validator for all of metamodel §12, with types and locations, replacing two partial ones

**Independent Test**: the six examples are accepted. Each model that breaks one rule is reported for that rule, at the right line. No course is started.

### Tests for User Story 1

- [x] T012 [P] [US1] Write `src/engine/tests/fixtures/invalid/*.yaml`, at least one small model for each rule of metamodel §12.1 to §12.8 that can be checked before execution, warnings included. A comment in the first line gives the expected rule, severity and line
- [x] T013 [US1] Write `src/engine/tests/test_validate.py`: every fixture gives exactly its expected problem; a model with three unrelated errors gives all three; a warning alone does not refuse; every rule listed in §12 has a fixture or a stated reason (runtime or fragment rule) (depends on T012)
- [x] T014 [P] [US1] Write `src/engine/tests/test_notation.py`: for each shorthand of notation §9, the short and the full model give equal abstract models; labels such as `No` and date-like text stay text; duplicate and unknown keys are problems; deep nesting, YAML alias expansion and oversized input are refused without a crash
- [x] T015 [P] [US1] Write `src/engine/tests/test_expressions.py`: every production of expressions §2 accepted, near misses refused, and the operators, functions, binders and `null` rules of §3 to §7, where `test_engine.py` does not cover them yet
- [x] T016 [P] [US1] Write `src/engine/tests/test_types.py`: the inferred type of every operator and function of expressions §3 and §5, expected types passed to constants, optional values, and errors such as a number compared with a text

### Implementation for User Story 1

- [x] T017 [US1] Keep line and column of every element, key and expression while reading in `src/engine/lpmn_engine/model.py` (research R6); continue after a problem instead of stopping at the first; limit depth, aliases and size (depends on T007, T014)
- [x] T018 [P] [US1] Limit the nesting depth of expressions in `src/engine/lpmn_engine/expr.py` with a normal syntax error, and fill any gap that T015 shows (depends on T015)
- [x] T019 [US1] Create `src/engine/lpmn_engine/types.py`: type inference as in research R7 (depends on T016, T018)
- [x] T020 [US1] Create `src/engine/lpmn_engine/validate.py` with the rules of metamodel §12.1 to §12.4 and §12.6, taking over those in `model.py` and `src/tools/check_v5.py` (depends on T017, T013)
- [x] T021 [US1] Add the rules of metamodel §12.5, §12.7 (`reads`) and §12.8 to `src/engine/lpmn_engine/validate.py`, with the types of every slot (depends on T020, T019)
- [x] T022 [US1] In `src/engine/lpmn_engine/model.py`, separate `read_model` (reads only, for stored models, research R4) from `load_model` (reads and validates), remove the rules that moved, and let `load_fragment` use the validator; export both in `src/engine/lpmn_engine/__init__.py` (depends on T021)
- [x] T023 [US1] Turn `src/tools/check_v5.py` into a command over `validate.py`, with the use, exit codes and output of `contracts/commands.md` and the hints for draft-4 keys; adapt `src/engine/tests/test_checker.py` (depends on T022)
- [x] T024 [US1] Run the gates. If the type checker refuses an example, report the model, the rule and what the specification says to the user, and wait for the decision before changing `docs/examples/` or `src/engine/lpmn_engine/types.py` (depends on T023)
- [x] T025 [US1] Create `src/engine/lpmn_admin.py` with `save`, and its tests in `src/engine/tests/test_admin.py`: all problems printed when refused, and "unchanged" for identical content (depends on T011, T009, T022)
- [x] T026 [US1] Add to `src/engine/tests/test_validate.py` that each example is checked within 2 seconds (SC-005), and that the six examples, once saved, are listed and fetched with identical text (depends on T025)

**Checkpoint**: an author can check and store models. Steps 1 (first three commands) and 2 of [quickstart.md](./quickstart.md) work.

---

## Phase 4: User Story 2 - Run a course from start to end (Priority: P1)

**Goal**: execution complete against runtime §3, and shown to be so

**Independent Test**: each example runs to completion in the simulator, and every section of runtime §3 has tests. It uses the present single-model gateway, so it does not depend on US3.

### Tests for User Story 2

- [x] T027 [P] [US2] Write `src/engine/tests/test_course.py`: the seven acceptance scenarios of User Story 2 through `CourseApi`
- [x] T028 [P] [US2] Write `src/engine/tests/test_runtime.py`: the rules of runtime §3.1 to §3.7 and §3.9 that no existing test covers, the edge cases of the spec (empty `forEach`, simultaneous deadlines, waiting for a resource, a failing course beside another), and every log action of runtime §1.10 except `FRAGMENT_GENERATED`, which T064 adds. Begin the file with a list of every rule of §3, each with the test that covers it, so that SC-003 can be checked rule by rule
- [x] T029 [US2] Write `src/engine/tests/test_coverage.py`: it fails if a section of runtime §3 or a refusal code of API §4 is named by no test. List what later stories will add as expected gaps, each with its task (SC-003) (depends on T027, T028)

### Implementation for User Story 2

- [x] T030 [US2] Read and write the whole `member.mastery` map in `src/engine/lpmn_engine/expr.py` and `engine.py` (expressions §7, runtime §3.7), with its type in `types.py` (depends on T021, T028)
- [x] T031 [US2] Correct what T027 and T028 show in `src/engine/lpmn_engine/engine.py` and `api.py`; add questions the specification leaves open to `src/engine/README.md` (depends on T030, T029)
- [x] T032 [US2] Add to `src/engine/simulate.py` that each course, given the same timed commands a second time, has the same events and receipts (FR-012). This comparison replaces the one based on `CourseApi.replay`, which US3 removes (depends on T031)

**Checkpoint**: with US1, the minimum useful product: checked models that run completely.

---

## Phase 5: User Story 3 - Lose nothing on a restart (Priority: P2)

**Goal**: saved state in place of replay, and many models in one engine

**Independent Test**: interrupt courses anywhere, restart, and compare with uninterrupted ones

### Saved state

This part carries the most risk (plan, phase C). It needs neither the amendments nor US1, so start it early.

- [x] T033 [P] [US3] Write `src/engine/tests/test_snapshot.py` for rules 1 to 5 of `contracts/snapshot.md`: every kind of value and frame, timers in order with ties, jumps and handlers in progress, unnamed blocks, nodes in fragments; a test that fails if an object has a field that is not declared; unknown format, kind, action or field refused by name
- [x] T034 [US3] In `src/engine/lpmn_engine/engine.py`, declare the saved fields of every frame class, and replace the functions held by timers with the action names of `contracts/snapshot.md` (research R2) (depends on T033)
- [x] T035 [US3] Create `src/engine/lpmn_engine/snapshot.py`: values, records and node paths to JSON and back (research R3) (depends on T033)
- [x] T036 [US3] Add frames, timers, waiting activities, resources and counters to `src/engine/lpmn_engine/snapshot.py`, and let `CourseApi` in `api.py` save and restore itself (depends on T034, T035)
- [x] T037 [US3] Add `--restore-every-command` to `src/engine/simulate.py`: restore after each command and compare with an uninterrupted copy. Run 50 courses per example. **If they cannot be made equal, stop and review the design with the user** (depends on T036)
- [x] T038 [US3] Store one snapshot per kind of frame, with its model, in `src/engine/tests/fixtures/snapshots/format-1/`, and test in `test_snapshot.py` that each is restored and continues (research R4) (depends on T037)

### Storage

- [x] T039 [P] [US3] Extend `src/engine/tests/test_store.py`: state, log, feeds and receipt are stored together or not at all; rules 1 to 4 of data-model.md hold after each transaction; a damaged file, and one changed byte in a snapshot or model, are reported and the file left unchanged; a full disk gives an error, not a receipt (depends on T011)
- [x] T040 [US3] Add to `src/engine/lpmn_store.py` the tables for courses and events: data-model.md, `course.name`, `course.model`, `course.version`, `course.status`, `course.snapshot`, `course.format`, `course.checksum`, `log.course`, `log.number`, `feed.adapter`, `feed.last_seq`, `feed.confirmed`, `feed entry.adapter`, `feed entry.seq` (depends on T039)
- [x] T041 [US3] Add to `src/engine/lpmn_store.py` the tables for work and commands: data-model.md, `work item.course`, `work item.id`, `work item.closed_reason`, `link.adapter`, `link.ref`, `link.moved`, `person link.adapter`, `person link.ref`, `command.adapter`, `command.id`, `command.content`, `command.fingerprint`, `command.state`, `command.receipt` (depends on T040)

### Gateway and server

- [x] T042 [P] [US3] Write `src/engine/tests/test_restart.py`: the seven acceptance scenarios of User Story 3, held commands and grace across a restart, a start refused because a running course routes to a missing adapter, and a new course refused when only a stored model does
- [x] T043 [US3] Let `Gateway` in `src/engine/lpmn_gateway.py` take an `EngineConfig` and a store, and serve many models: `course.start` with `data.model` (API §4), routes and policy from the course's own version, and the queries `models()` and `model(name, version)` for adapters that manage; adapt `tests/test_gateway.py` and `simulate.py` (depends on T005, T009, T041, T037)
- [x] T044 [US3] In `src/engine/lpmn_gateway.py`, store each command or timer in one transaction before answering. If it fails, undo it in memory by restoring the course from its last snapshot, so that other courses go on; if storage fails, accept nothing more (FR-013, FR-021). Erase the content of settled commands that belong to no course (data-model.md, `command.content`) (depends on T043)
- [x] T045 [US3] In `src/engine/lpmn_gateway.py`, on start: check the integrity of the store (research R1), restore every running course, load ended ones only when asked for, fire the deadlines that passed before any new command, and check the adapters of running courses. If one course cannot be restored, name it and refuse to start (depends on T044, T042)
- [x] T046 [US3] Convert older schema and snapshot formats in `src/engine/lpmn_store.py` and `lpmn_engine/snapshot.py`, each in one transaction; recognise the prototype's JSON-lines store and say what it is (research R4, R5); read stored models with `read_model`, but validate model and rules before a new course starts, and refuse it with `INVALID_MODEL` or `INVALID_RULES` (depends on T045, T022)
- [x] T047 [US3] Replace `deployments/SCN01-console.yaml` with `deployments/engine.yaml` and `deployments/SCN01-rules.yaml` as in `contracts/configuration.md` (depends on T009)
- [x] T048 [US3] In `src/engine/lpmn_server.py`, take `--config` and `--store` (`contracts/commands.md`), and replace `GET /model` with `GET /models` and `GET /models/{name}?version=`; adapt `src/engine/tests/test_server.py` (depends on T045, T047)
- [x] T049 [US3] Let the trainer pick a model in `src/engine/console/app.js` and `index.html`, with no other new feature; check in a browser that a course of SCN01 can be started and worked on (depends on T048)
- [x] T050 [US3] Remove what saved state replaces: `FileStore`, `MemoryStore` and `Deployment` in `lpmn_gateway.py`, and the journals and `replay` in `lpmn_engine/engine.py` and `api.py`. Tests use an in-memory or temporary SQLite store (depends on T049, T032)

### Deleting, and proof

- [x] T051 [P] [US3] Extend `src/engine/tests/test_admin.py` for `courses` and `delete-course`: a running course refused, a store in use refused, nothing left in any table or in the file's bytes, links of people in another course kept, `seq` not reused, the name not reusable, and no personal data left from a `person.link`, a refused `course.start` or work never linked (FR-031) (depends on T025)
- [x] T052 [US3] Add deletion to `src/engine/lpmn_store.py` (data-model.md, "Deleting a course" and `deleted_course.name`) and the two commands to `src/engine/lpmn_admin.py` (depends on T041, T051, T050)
- [x] T053 [US3] Write `src/engine/tests/test_interrupt.py`, slow: 1,000 simulated failures before, during and after a commit, 50 real kills of the server process, and courses restored by an engine in which one rule behaves differently (SC-004, FR-030) (depends on T046, T050)

**Checkpoint**: steps 1, 3, 4, 5 and 7 of [quickstart.md](./quickstart.md) work.

---

## Phase 6: User Story 4 - Connect an external system (Priority: P2)

**Goal**: the complete HTTP interface, usable from the API document alone

**Independent Test**: a simulated LMS completes its part of a course using only HTTP

### Tests for User Story 4

- [x] T054 [P] [US4] Write `src/engine/tests/test_models_api.py`: `model.save` accepted, unchanged and refused with every problem; `INVALID_MODEL`, `INVALID_RULES` and `UNKNOWN_MODEL`; the permissions `authors` and `manages`; a repeated command; a course started from a named and from the latest version
- [x] T055 [P] [US4] Write `src/engine/tests/test_lms.py`: a simulated LMS that links late, delivers twice and out of order, loses its place and uses only HTTP (SC-009), and the six acceptance scenarios of User Story 4
- [x] T056 [P] [US4] Extend `src/engine/tests/test_server.py` with every status of the table in `contracts/api-amendment.md`, and check that no answer or diagnostic output has a token or a participant's data (FR-028)

### Implementation for User Story 4

- [x] T057 [US4] Add `model.save` and the permission `authors` to `src/engine/lpmn_gateway.py` (data-model.md, `model_version.version`), and open `models()` and `model()` to authors (depends on T050, T054)
- [x] T058 [US4] Complete status codes and error texts in `src/engine/lpmn_server.py` (depends on T057, T056)
- [x] T059 [US4] Correct what T055 shows in `src/engine/lpmn_gateway.py`. If the API document was not enough to write the simulated LMS, correct `docs/lpmn-api.md` too (depends on T058, T055)

**Checkpoint**: an integrator can connect a system, and a designer can publish models, without touching the engine.

---

## Phase 7: User Story 5 - Use AI agents and generated content (Priority: P3)

**Goal**: generated processes fully checked before they run, and a record of which agent did what

**Independent Test**: a small adaptive model with a simulated generator that returns a valid, an invalid, an unsound and no fragment

### Tests for User Story 5

- [x] T060 [P] [US5] Write `src/engine/tests/test_adaptive.py`: the five acceptance scenarios of User Story 5, with a synthetic adaptive model in `src/engine/tests/fixtures/adaptive.yaml`
- [x] T061 [P] [US5] Write `src/engine/tests/test_soundness.py`: sound fragments of every kind of block; an activity holding a room that the process it calls also needs; two runs competing for two resources; an end that is never reached; the limit on states (research R8)
- [x] T062 [P] [US5] Write `src/engine/tests/test_agents.py`: `agent` recorded in log, events, evidence, artifacts and fragments; optional; refused when too long or on work of people; without effect on permission; what an agent sees (runtime §3.4.2) and what a generator receives (FR-017)

### Implementation for User Story 5

- [x] T063 [US5] Create `src/engine/lpmn_engine/soundness.py` as in research R8 (depends on T061, T006, T022)
- [x] T064 [US5] In `src/engine/lpmn_engine/engine.py`, check fragments with the validator, the constraints (add `strategies`, metamodel §10) and soundness, log `FRAGMENT_GENERATED` (runtime §1.10), and report every reason as a `ValidationIssue` in `INVALID_FRAGMENT` (depends on T063, T060)
- [x] T065 [US5] Store each fragment, refused ones included, in `src/engine/lpmn_store.py` (data-model.md, `fragment.course`, `fragment.instance`, `fragment.iteration`, `fragment.attempt`, `fragment.status`, `fragment.agent_id`), and read the active ones from there or the snapshot on restart (depends on T064, T050)
- [x] T066 [US5] Add `agent` to commands and `agentId` to records in `src/engine/lpmn_engine/state.py`, `engine.py`, `api.py` and `snapshot.py`, and pass it through `src/engine/lpmn_gateway.py` (data-model.md, `command.agent`, `LogEntry.agentId`, `Evidence.agentId`, `Artifact.agentId`, `GeneratedFragment.agentId`); limits as in `contracts/api-amendment.md`. Until format 1 is released, extend it and renew its fixtures (depends on T065, T062, T038)
- [x] T067 [US5] Add an adaptive scenario with a simulated generator and grader to `src/engine/simulate.py`, also run with `--restore-every-command` (depends on T066)

**Checkpoint**: step 6 of [quickstart.md](./quickstart.md) works.

---

## Phase 8: Polish and proof

- [x] T068 [P] Write `src/engine/tests/test_malformed.py`: 3,000 malformed models and messages from a fixed seed are all refused, no course changes, and the server goes on answering (SC-010) (depends on T059, T066)
- [x] T069 [P] Write `src/engine/tests/test_load.py`, slow, with a synthetic model for 30 learners: 100 courses for SC-006, SC-007 and SC-008. Print the computer used, the measured times and the size of the snapshots, which research R2 left unmeasured (depends on T059, T066)
- [x] T070 If a target is missed, find the cause by measuring and correct it in `src/engine/`; if a target is wrong, propose another to the user rather than lowering it (depends on T069)
- [x] T071 Empty the list of expected gaps in `src/engine/tests/test_coverage.py` (SC-003) (depends on T059, T066)
- [x] T072 [P] Rewrite `src/engine/README.md`: how to run it, what is not covered, the open questions, the limits of the soundness check, and the records of runtime §1 that exist only as log entries (data-model.md) (FR-001) (depends on T059, T066)
- [x] T073 [P] Bring `docs/lpmn-api.md` §9 and `docs/README.md` up to date with what is built, and remove statements about the prototype's journal (depends on T059, T066)
- [x] T074 Follow `specs/001-lpmn-execution-engine/quickstart.md` from start to end on a clean checkout, and correct it where it is wrong (depends on T070, T072, T052)
- [x] T075 Run the gates, the slow tests and the simulator with `--restore-every-command`, and record the results against SC-001 to SC-010 in `specs/001-lpmn-execution-engine/quickstart.md`, with any target not met (depends on T068, T071, T073, T074, T053, T067)

---

## Dependencies and order

```text
Setup ──► Foundational ──► US1 ──► US2 ──► US3 ──► US4 ──► Polish
                                            └────► US5 ──────┘
```

| Story | Needs | Why |
| --- | --- | --- |
| US1 | Foundational | stores checked models |
| US2 | validator of US1 (T021) | types of the mastery map; otherwise independent |
| US3 | US1, US2 | reads models without validating; removes `replay` once the simulator no longer uses it |
| US4 | US3 | `model.save` needs the gateway with many models |
| US5 | US3 | fragments are stored with the course |

US4 and US5 both change `lpmn_gateway.py`, so merge them one after the other.

**Can start before the amendments (T005, T006)**: all of Setup, T010 and T011, the US1 tests and validator (T012 to T024, after T007), US2, and the saved state of US3 (T033 to T038).

## Requirements and their tasks

| Requirement | Tasks |
| --- | --- |
| FR-001, FR-002 | T072; T001 and every gate |
| FR-003, FR-004 | T014, T017 |
| FR-005, FR-006 | T012, T013, T017, T020, T021 |
| FR-007, FR-009 | T015, T018 |
| FR-008 | T016, T019, T021 |
| FR-010, FR-011, FR-014, FR-015 | T027, T028, T030, T031 |
| FR-012 | T032 |
| FR-013 | T028, T044 |
| FR-016 | T061, T063, T064 |
| FR-017 | T062 |
| FR-018 | T010, T011, T043 |
| FR-019 | T005, T048, T054, T057 |
| FR-020, FR-021, FR-022 | T039 to T041, T042, T044, T045, T053 |
| FR-023 | T010, T011 |
| FR-024, FR-027 | T055, T056, T058, T059 |
| FR-025 | T005, T008, T009, T047 |
| FR-026, FR-028 | T055, T056 |
| FR-029 | T029, T071, and the gates |
| FR-030 | T033 to T038, T046, T053 |
| FR-031 | T051, T052 |
| FR-032 | T005, T006, T062, T066 |

## Parallel examples

| Where | Together |
| --- | --- |
| Setup | T002, T003 |
| Foundational | T006 beside T005; T010 beside both |
| US1 | T012, T014, T015, T016 |
| US2 | T027, T028 |
| US3 | T033, T039, T042 and T051; after T033, T034 beside T035. The whole saved-state part beside US1 |
| US4 | T054, T055, T056 |
| US5 | T060, T061, T062 |
| Polish | T068, T069, T072, T073 |

## Implementation strategy

1. **MVP: US1.** Authors get one reliable check, with line numbers. Useful before anything else changes.
2. **US1 and US2**: the minimum useful product of the spec, for demonstrations.
3. **US3 makes it fit for real courses.** Do its first part, up to T037, as early as possible: if state cannot be restored exactly, the later design changes.
4. **US4, then US5**: each adds value on its own.

Commit after each task or small group. The amendments (T005, T006) are merged together with the code that implements them (Principle II), so keep them on this branch until then.
