# Feature Specification: LPMN Execution Engine

**Feature Branch**: `001-lpmn-execution-engine`

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "Develop an execution engine for executing LPMN files, according to its specification (metamodel, notation, runtime, api). The engine comprehends: a parser from YAML notation to abstract syntax; a parser and an interpreter for the expressions language; a persistence layer to save diagrams and execution states; an HTTP Rest API to send and receive commands to/from the engine"

**Normative sources**: this feature implements the five documents below and does not restate them. Where this text and a source differ, the source prevails (constitution, Principle I).

| Short name | Document |
| --- | --- |
| metamodel | [docs/lpmn-metamodel.md](../../docs/lpmn-metamodel.md) |
| notation | [docs/lpmn-notation.md](../../docs/lpmn-notation.md) |
| expressions | [docs/lpmn-expressions.md](../../docs/lpmn-expressions.md) |
| runtime | [docs/lpmn-runtime.md](../../docs/lpmn-runtime.md) |
| API | [docs/lpmn-api.md](../../docs/lpmn-api.md) |

## Clarifications

### Session 2026-12-17

- Q: When someone saves a model through the HTTP API, who supplies the rules for routing work, completing it and what each external system may do? → A: Split them. The operator sets the adapters and their permissions once for the whole engine; routes and completion rules are saved with each model through the API.
- Q: When someone saves a changed version of a stored model, what happens to the earlier version? → A: Every version is kept, numbered under the model's name. A new course uses the latest unless it asks for a specific one.
- Q: When the engine software is updated while courses are running, what must happen to those courses? → A: They continue from their saved state under the new version. Past results never change, and the engine refuses to start if it cannot read the saved data.
- Q: How should learners' data be removed once it is no longer needed, or when a person asks? → A: The operator can permanently delete an ended course with all its data. Nothing is deleted automatically.
- Q: When an external system picks which AI agent does a piece of work, should the engine record which agent did it? → A: Optionally. The external system may give its agent's identifier when it answers, and the engine records it next to the profile name.

## User Scenarios & Testing *(mandatory)*

Actors:

- **Model author**: writes LPMN models (a course designer or a trainer).
- **Course manager**: starts courses and enrols people, through an adapter allowed to do so.
- **Participant**: a trainer or learner whose work is recorded through an adapter.
- **Integrator**: connects an external system (LMS, grader, AI agent, records system).
- **Operator**: installs, configures, starts and restarts the engine, and decides which adapters exist and what they may do.

### User Story 1 - Check a model before using it (Priority: P1)

A model author gives the engine an LPMN file. The engine either accepts it, or lists every problem it found, each naming the element and the rule broken, so that the author can correct the file before anyone depends on it.

**Why this priority**: nothing can run without a model that has been read correctly, and a mistake found here costs far less than one found during a course.

**Independent Test**: submit the six reference examples and a set of small models that each break one rule. No course needs to be started.

**Acceptance Scenarios**:

1. **Given** any model in `docs/examples/`, **When** it is loaded, **Then** it is accepted with no errors, and can be listed and fetched unchanged.
2. **Given** a model using every shorthand of notation §9 and the same model written out in full, **When** both are loaded, **Then** they produce the same abstract model.
3. **Given** a model with three unrelated errors, **When** it is loaded, **Then** it is rejected and all three are reported together, each with its element, rule and location in the file.
4. **Given** a condition comparing a number with a text, **When** the model is loaded, **Then** it is rejected as a type error before any course starts.
5. **Given** a model that only triggers rules marked *(warning)*, **When** it is loaded, **Then** it is accepted and the warnings are reported.

---

### User Story 2 - Run a course from start to end (Priority: P1)

A course manager starts a course from an accepted model with its people and provided data. The engine opens work for the right people at the right time, accepts their results, updates the state, follows the branches and handlers of the model, and ends the course.

**Why this priority**: executing models is the purpose of the feature. With User Story 1 it forms the minimum useful product.

**Independent Test**: run each reference example to completion with synthetic people, submitting commands and advancing time, and compare the log with the behaviour required by runtime §3.

**Acceptance Scenarios**:

1. **Given** an accepted model and people who meet its role cardinalities, **When** the course is started, **Then** the first activities open as work items for their performers.
2. **Given** an open work item, **When** a permitted person completes it with valid outputs, **Then** artifacts and groups are created, effects are applied in one step, and the next node starts.
3. **Given** a required output is missing, **When** someone tries to complete the work, **Then** the command is refused, the missing outputs are listed, and the course is unchanged.
4. **Given** an activity with a timeout, **When** the limit passes, **Then** it completes with what was handed in, and no stored value is erased by an output that was not.
5. **Given** a learner who does not meet a prerequisite, **When** the activity is reached, **Then** only that learner follows the remediation, and other learners continue.
6. **Given** an open choice with two choosers, **When** both choose, **Then** the first choice counts and the second is refused.
7. **Given** a handler that jumps out of a parallel block, **When** it runs, **Then** all work in that block is cancelled and work outside it continues.

---

### User Story 3 - Lose nothing on a restart (Priority: P2)

An operator stops the engine, or it crashes, while courses are running. After it starts again, every course, its model and everything people handed in are as they were, and deadlines that passed in the meantime take effect.

**Why this priority**: courses last days or weeks and hold learners' work, so real use needs this. A demonstration does not.

**Independent Test**: interrupt a running course at arbitrary points, restart, and compare its state, open work and events with an uninterrupted execution of the same commands.

**Acceptance Scenarios**:

1. **Given** a course with open work, **When** the engine is restarted, **Then** its state, open work and events are identical to those before.
2. **Given** a command that received an `ACCEPTED` receipt, **When** the engine is killed immediately afterwards, **Then** the effect of the command is present after the restart.
3. **Given** a crash in the middle of processing a command, **When** the engine restarts and the sender repeats the command, **Then** it takes effect exactly once.
4. **Given** a deadline that passed while the engine was stopped, **When** it starts, **Then** the deadline fires before any new command is applied, as if it had fired on time.
5. **Given** a course started from version 1 of a model, **When** version 2 is saved and the engine restarts, **Then** the course continues with version 1, and a new course that names no version uses version 2.
6. **Given** running courses saved by one version of the engine, **When** a version that changes how a rule behaves is installed, **Then** their past state, log and events are unchanged, and the new behaviour applies only to what happens next.
7. **Given** storage that can no longer be written, **When** a command arrives, **Then** it is not reported as accepted.

---

### User Story 4 - Connect an external system (Priority: P2)

An integrator connects an LMS over HTTP. The LMS adapter follows its events, links its own references to work items, and submits results. It does not need to know the rules of LPMN, and cannot see or change work that is not its own.

**Why this priority**: this makes the engine usable with real systems. The core can be proven without it.

**Independent Test**: a simulated LMS that links late, delivers twice and reports out of order completes its part of a course using only HTTP requests.

**Acceptance Scenarios**:

1. **Given** an authenticated adapter, **When** work routed to it opens, **Then** the work appears in its event feed and its list of open work, and in no other adapter's list of work.
2. **Given** a submission whose reference is not linked yet, **When** it arrives, **Then** it is `HELD`, and it is applied once the reference is linked.
3. **Given** a command already processed, **When** it is sent again with the same id and content, **Then** it has no further effect and returns the current receipt.
4. **Given** an adapter without permission to manage courses, **When** it tries to start one, **Then** it is refused with `NOT_ALLOWED`.
5. **Given** a request without a valid token, **When** it arrives, **Then** it is rejected and reveals nothing about any course.
6. **Given** an adapter that lost its place, **When** it queries the open work and follows the feed from the returned position, **Then** it misses no event.

---

### User Story 5 - Use AI agents and generated content (Priority: P3)

An integrator connects a grader and a fragment generator. The engine asks them for work in the same way it asks people. It checks every generated process before running it, and uses the fallback or error handler when generation fails.

**Why this priority**: adaptation distinguishes LPMN, but it depends on every earlier story, and models without it are already useful.

**Independent Test**: run a small adaptive model with a simulated generator that returns a valid, an invalid and no fragment.

**Acceptance Scenarios**:

1. **Given** an adaptive activity, **When** it is reached, **Then** a work item gives the generator the goals, constraints, performers, required outputs, its capabilities, and the state listed in `adaptive.reads` or, without it, all the activity sees.
2. **Given** a fragment that breaks a validation rule, a constraint or soundness, **When** it is submitted, **Then** it is refused with `INVALID_FRAGMENT` and the reasons, and the item stays open.
3. **Given** a valid fragment that ends without its goal being reached, **When** iterations remain, **Then** a new fragment is requested; otherwise the fallback runs or, without one, `onError`.
4. **Given** a grader that reports it cannot do the work, **When** the activity has `onError`, **Then** the handler runs with code `AGENT_FAILED`.
5. **Given** a grading activity, **When** the external system completes it and names the agent that did it, **Then** the recorded evidence shows both the profile and that agent; without a name, the work is accepted and only the profile is recorded.

---

### Edge Cases

- **Empty sets**: a `forEach` over nobody ends at once, unless `atLeast` is above zero (runtime §3.3).
- **Simultaneous events**: several deadlines at the same instant, or a deadline and a command, always take effect in the same order for the same inputs.
- **Expression errors**: division by zero, or a binding that is `null`, follows runtime §3.9 and never stops the engine or other courses.
- **YAML surprises**: labels such as `No`, and values that look like dates, keep the text the author wrote (YAML 1.2). Duplicate keys are errors.
- **Hostile input**: malformed, oversized or very deeply nested models, expressions and messages are refused without side effects.
- **Deleting a course**: an adapter that still refers to a deleted course is told that it does not exist; its feed continues, and no number is used twice.
- **A failing course**: a course that fails ends with its reason recorded and does not affect others.
- **Late delivery**: a system with `grace` may deliver on-time work after the deadline (API §7). Other commands for that course wait in the meantime.
- **Waiting for a resource**: an activity waiting for a room or an agent has no work item until it starts.
- **Silent specification**: the open questions in [src/engine/README.md](../../src/engine/README.md) ("What the engine had to decide") need decisions in the specification, not in this feature.

## Requirements *(mandatory)*

### Functional Requirements

#### Scope

- **FR-001**: The engine MUST implement the five normative documents. Any part not implemented, and any choice made where they are silent or contradictory, MUST be listed in the engine's README.
- **FR-002**: The repository already holds a prototype engine, gateway and server in `src/engine/`. This feature MUST extend that prototype, not replace it. Behaviour already covered by its tests MUST be kept, unless it contradicts the specification.

#### Reading models

- **FR-003**: The engine MUST read every construct of the notation and produce the abstract model defined by the metamodel.
- **FR-004**: It MUST expand each shorthand of notation §9 into its single stated expansion.
- **FR-005**: It MUST check every rule of metamodel §12 that can be checked before execution, and reject a model that breaks one not marked *(warning)*.
- **FR-006**: It MUST report all problems it can find in one pass, each with the element, the rule and the location in the file. Unknown keys are problems.

#### Expressions

- **FR-007**: The engine MUST parse every expression, effect line and state path that the grammar of expressions §2 allows, and reject all others.
- **FR-008**: It MUST check, before execution, the type of every expression against its slot, and that each root and variable is available where it is used.
- **FR-009**: It MUST evaluate expressions as defined in expressions §3–§6, without side effects and always terminating. The same state and time MUST give the same value.

#### Execution

- **FR-010**: The engine MUST execute processes, blocks, runs, activities, update steps, waits, handlers, jumps, effects and adaptive activities as defined in runtime §3.
- **FR-011**: The completion of an activity MUST be atomic: all of its artifacts, groups and effects, or none.
- **FR-012**: In the same version of the engine, the same model, deployment rules, engine configuration and timed commands MUST always produce the same execution.
- **FR-013**: It MUST run many courses at once, with no course able to affect another.
- **FR-014**: It MUST fire deadlines without outside prompting, and always before a command that arrives after them.
- **FR-015**: It MUST record every log action of runtime §1.10.
- **FR-016**: It MUST validate generated fragments as required by runtime §3.8, soundness included, before running them.
- **FR-017**: An agent MUST see only the state of the member and group its work is for, and the course state (runtime §3.4.2), and MUST change state only through outputs and effects. Work items MUST carry the `capabilities` of the profiles involved, so that the external system can choose the right agent; they MUST NOT grant or limit anything. A fragment generator MUST receive exactly the state paths listed in `adaptive.reads` or, without it, every variable visible to the activity (runtime §3.8).
- **FR-032**: When work is answered for an agent profile, the external system MAY give the identifier of the agent that did it, including for generated fragments. The engine MUST then record it next to the profile name in the log, events, evidence, artifacts and fragments that result. It is an opaque text, and MUST NOT affect execution or permissions.

#### Persistence

- **FR-018**: The engine MUST store accepted models ("diagrams") in their original text, as numbered versions under the model's name. A version is the model text with its deployment rules, and never changes. Saving a change to either MUST create the next version and keep the earlier ones; saving content identical to the latest version MUST create none. Each course MUST keep the version it was started from.
- **FR-019**: Permitted adapters MUST be able to save, list and fetch models through the HTTP API, and to choose the model a course is started from: its latest version, unless the command names another. Listing and fetching MUST give access to every version. Saving an invalid model MUST be refused with every problem found (FR-006). The API document MUST define these operations, their permission and their refusal codes before they are implemented.
- **FR-020**: It MUST store everything needed to restore each course: state, open work, timers, log, artifacts, receipts, event feeds, links and held commands.
- **FR-021**: A command MUST be stored durably before its receipt is returned, and its events MUST be stored together with the change that caused them.
- **FR-022**: After a restart or crash, all courses MUST be restored without manual repair. The engine MUST check the stored data when it starts. If it is damaged or incompatible, the engine MUST say so and MUST NOT continue with a guessed state.
- **FR-030**: After an update of the engine software, running courses MUST continue from their saved state. The update MUST NOT change anything that happened before it: state, results, log, events and receipts. Restoring a course MUST NOT depend on executing its past commands again. If the new version cannot read the saved data, it MUST refuse to start, say why, and leave the data unchanged.
- **FR-023**: Stored data contains learners' work and MUST be readable only by the account that runs the engine.
- **FR-031**: The operator MUST be able to permanently delete an ended course with all its data: state, log, artifact records, commands, receipts, events and links, including links to people who are in no other course. Only the course's name is kept, so that it cannot be used again; course names MUST therefore not identify a person. The content of a command that belongs to no course MUST be erased once the command is settled. A running course MUST NOT be deletable. Other courses and the stored models MUST be unaffected, and event numbers MUST NOT be reused. Nothing is deleted automatically, and deletion is not offered through the HTTP API.

#### HTTP interface

- **FR-024**: The engine MUST offer the operations, messages, receipts and refusal codes of API §2–§6, over HTTP as defined in API §9.
- **FR-025**: It MUST apply the rules of API §7 and §8, held in two parts:
  - the **engine configuration**, set by the operator for the whole engine: the adapters, their permissions and their grace periods. It MUST NOT be changeable through the HTTP API.
  - the **model's deployment rules**, saved with each model through the API: routes, early holding and completion policy. Rules that name an unknown adapter, or leave work without a route, MUST be refused.
- **FR-026**: It MUST authenticate each adapter by its own token, and show it only its own work and the facts it has been granted.
- **FR-027**: It MUST keep every delivery rule of API §9 that is assigned to the gateway or the engine.
- **FR-028**: Errors and diagnostic logs MUST NOT disclose tokens or participants' data.

#### Verification

- **FR-029**: All reference examples MUST be valid and run to completion in the simulator, and every language rule they do not exercise MUST have a dedicated automated test.

### Key Entities

- **Model**: an LPMN file and its abstract form. Declares roles, state, artifact types and processes. Stored as numbered, unchangeable versions, each with its deployment rules. Many courses can be started from one version.
- **Engine configuration**: the adapters, with their permissions and grace periods. One per engine, set by the operator.
- **Deployment rules**: say which adapter handles a model's work, and who may complete it. Part of a model version.
- **Course**: one execution of a model's root process, with its people, state, open work, log and event feed.
- **Work item**: a piece of work the course is waiting for, answered by a person, agent, service or generator.
- **Command and receipt**: a request from an adapter, and its outcome (`ACCEPTED`, `REFUSED` or `HELD`).
- **Event**: a numbered entry in a feed, reporting work, facts or trace.
- **Adapter**: an authenticated external party, with its routes and permissions.
- **Link**: connects an adapter's own reference to a work item or person.
- **Artifact**: an immutable result of an activity. Its content is held elsewhere and referenced by URI.
- **Fragment**: a process generated during a course, stored with its validation report.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All six reference examples are accepted with no errors, and 100% of 300 simulated courses (50 per example) run to completion.
- **SC-002**: Every rule of metamodel §12 that can be checked before execution has at least one model that breaks it, and each such model is rejected, or warned about, for that rule.
- **SC-003**: Every rule of runtime §3 and every refusal code of the API is covered by at least one automated test that names its section.
- **SC-004**: In at least 1,000 interruptions at random points, no accepted command is lost, none takes effect twice, and every restored course equals the uninterrupted one. After a simulated engine update, 100% of running courses continue with their history unchanged.
- **SC-005**: A model author sees the complete result of checking any reference example within 2 seconds.
- **SC-006**: With 100 courses of 30 people running at once on one ordinary computer (a current laptop or small server with a solid-state disk), 95% of submitted results are acknowledged within 1 second.
- **SC-007**: Deadlines take effect within 5 seconds of their time while the engine is running.
- **SC-008**: After a restart with 100 running courses, participants can continue within 1 minute.
- **SC-009**: A simulated external system completes a reference example knowing only the API document, with no change to the engine.
- **SC-010**: At least 3,000 malformed models and messages are all refused, with no change to any course and no interruption of service.

## Assumptions

- The specification is LPMN draft 5 as in `docs/` on 2026-12-17. `docs/old/` is not used.
- "Diagrams" means LPMN models in YAML, the normative form. Graphical layout and editing are out of scope.
- The expression language document is in scope, although the request does not name it among the specification documents.
- "REST API" means the HTTP binding in API §9, which is based on commands and feeds.
- The gateway is in scope, because the HTTP interface is defined in terms of it. Adapters for real systems are not. The existing trainer console must keep working but gains no features.
- The engine runs as one instance on one computer. Encrypted transport is provided by a web server in front of it. Clustering is out of scope.
- The Coloured Petri Net mapping (runtime §4) explains the semantics. The engine must behave equivalently, but need not build nets, except as far as fragment soundness requires.
- Changing the model or deployment rules of a running course, pausing or cancelling a course, and correcting provided data are out of scope: the API does not define them.
- Erasing one person from a course is out of scope. Names stay outside the engine, so the external system can make a person unidentifiable by deleting its own link to their id. Content referenced by URI is deleted where it is held.
- The volumes and times in SC-004 to SC-008 are proposed defaults, as no source gives any.
- Tests and simulations use only synthetic people and data.

### Decisions (2026-12-17)

- **FR-002**: extend the existing prototype.
- **FR-017**: agent profiles have only `capabilities`; `services`, `reads` and `writes` are removed. A profile is only an indicator for choosing the agent. `adaptive.reads` optionally limits the state passed to a fragment generator. This replaces an earlier decision of the same day to keep them. Educational resources lose `goals` and `difficulty`. The specification, examples, checker, engine and Jjodel artefacts have been updated.
- **FR-019**: models are managed through the HTTP API, after amending its specification.

### Dependencies

- `docs/lpmn-api.md` must be amended before FR-019, FR-025 and FR-032 are implemented (constitution, Principle I). The amendment must define the model operations, who may use them, the numbering of model versions (FR-018), and the split of the deployment file (API §7) into engine configuration and deployment rules (FR-025), and the optional agent identifier in commands and events (FR-032). The runtime records that hold it (runtime §1) must be amended too. Today one deployment file serves one model.
- The open questions in the engine README need decisions in the specification. Until then, the engine keeps its recorded choices.
