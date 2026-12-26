# Feature Specification: A simple programming interface

**Feature Branch**: `004-simple-client`
**Created**: 2026-12-23
**Status**: Draft
**Input**: User description: "Simplify the programming interface of the LPMN engine: one small client for adapters (refusals as errors, retries, held commands, feed), a local engine for Python programs without a server, five additive API amendments (optional actor for single-agent work, optional rules in model.save, uniform work item keys, structured details for course.start/enrol refusals, documented limit and performer), and guides rewritten around the client with tested examples."

## Clarifications

### Session 2026-12-23

- Q: May an adapter without the permission `manages` save a model without rules? → A: Yes. `authors` is enough, as for any other save. The default rules then route all work to that adapter, and the receipt shows them.

## User Scenarios & Testing *(mandatory)*

The users of this feature are programmers: those who connect a system to the engine (*adapter
authors*), and those who run courses from a program of their own (*Python users*).

The gateway already solves the hard problems: repeated commands, early and late answers, routing and
storage. But each program has to build its own connection to it. The adapters guide, five test files
and the trainer console each contain one. A refused command looks like a successful request, so a
program that forgets to check it fails silently. A Python user is told to write a host with storage
and time handling, although the gateway has both. This feature adds one client for all of them, and
amends the API in five places where it makes callers do needless work.

### User Story 1 - Connect a system that does the work itself (Priority: P1)

The author of an AI grader, a service or a fragment generator writes one function that receives a
piece of work and returns its outputs. The client does the rest: it finds the open work, hands in the
results, sends again after a lost answer, and reports a failure when the function cannot do it.

**Why this priority**: it is the most common new adapter, and the one where the ratio of connection
code to useful code is worst today.

**Independent Test**: with the essay course of the adapters guide, run a grader that consists of one
function and the call that serves it. The essay is graded. Make the function fail: the work of
`onError` opens for the trainer.

**Acceptance Scenarios**:

1. **Given** open work of the kind that is served, **When** the function returns outputs, **Then**
   the work is completed with them, once.
2. **Given** a function that raises an error, **When** it has failed three times for the same work,
   **Then** the client reports the failure to the engine, and the model's `onError` runs.
3. **Given** a function that says that the work cannot be done, **When** it says so, **Then** the
   failure is reported at once, with the code and message it gave.
4. **Given** outputs that the engine refuses as incomplete or wrong, **When** the function is called
   again, **Then** it can see why the previous attempt was refused.
5. **Given** work whose answer is held, **When** the client looks for work again, **Then** it does
   not do that work a second time.
6. **Given** a request to serve the work of people or a choice, **When** it is made, **Then** the
   client refuses it, because a program must not answer for people without naming them.

---

### User Story 2 - Connect a system where people work (Priority: P1)

The author of an LMS adapter links assignments and accounts to work and people, passes submissions on
under the LMS's own names, and follows the events of their work.

**Why this priority**: it is the main reason for the gateway, and the case with the most ways to go
wrong: events that come twice, too early or too late.

**Independent Test**: run the LMS adapter of the guide, written with the client, against a simulated
LMS that links late, delivers twice and loses its place. The course ends, and each submission counts
once.

**Acceptance Scenarios**:

1. **Given** a submission that names an assignment and an account, **When** the adapter passes it on
   with the LMS's own id and the time it happened, **Then** the linked work is completed for the
   linked person.
2. **Given** a submission for work that is not linked yet, **When** it is passed on, **Then** the
   author can tell that it is held, without an error, and its final result arrives with the events.
3. **Given** a refused command, **When** its receipt arrives, **Then** the client raises an error
   that has the code, message and details, and says whether the work or course has simply ended.
4. **Given** a function that handles events and stops with an error, **When** the adapter follows the
   events again, **Then** the event that was not dealt with comes again, and those before it do not.
5. **Given** a connection that breaks before the answer arrives, **When** the client sends the
   command again, **Then** it has the same id and content, so that it counts once.

---

### User Story 3 - Run a course from a Python program (Priority: P1)

A Python user starts a local engine in their program, saves a model, starts a course, answers its
work and moves time ahead. There is no server, token or configuration file to prepare. The same
client is used, so the program can later be pointed at a server.

**Why this priority**: tests, simulations and experiments need it, and today they must use a lower
layer and rebuild what the gateway does.

**Independent Test**: in an empty folder with only a model file, a short program runs a course to its
end, including one deadline that passes. The same program run against a server gives the same result.

**Acceptance Scenarios**:

1. **Given** no store and no configuration, **When** a local engine is started, **Then** it works in
   memory, with one adapter that may do everything.
2. **Given** a local engine with a file, **When** the program ends and is started again with that
   file, **Then** the courses go on where they were.
3. **Given** work with a time limit, **When** the program moves time past it, **Then** the deadline
   takes effect before the next answer or query is dealt with.
4. **Given** a local engine with several adapters, **When** the program acts as one of them, **Then**
   it has that adapter's permissions and sees only that adapter's work.
5. **Given** a program written with the client, **When** it is changed from the local engine to a
   server, **Then** only the line that makes the connection changes.

---

### User Story 4 - Fewer obligatory parts in the messages (Priority: P2)

Whoever uses the API, with the client or without it, no longer has to send what the engine can know,
or handle work items whose form depends on their kind. This story amends `docs/lpmn-api.md`.

**Why this priority**: it helps authors in every language, but the first three stories are useful
without it.

**Independent Test**: send the amended messages directly, without the client, and compare the
receipts and work items with the amended document. The messages of today still work.

**Acceptance Scenarios**:

1. **Given** work done only by agents, with one agent profile, **When** it is answered without an
   `actor`, **Then** it is accepted, and recorded as done by that profile.
2. **Given** such work with two profiles, or work of people, **When** it is answered without an
   `actor`, **Then** it is refused with `INVALID_COMMAND`, as today.
3. **Given** a model with one possible root process, **When** an adapter that may save models saves
   it without rules, **Then** it is saved with the default rules, and the receipt shows them. The
   adapter needs no other permission.
4. **Given** a model with two possible root processes, **When** it is saved without rules, **Then**
   it is refused with `INVALID_RULES`, and the message names both.
5. **Given** open work of each of the five kinds, **When** it is listed, **Then** every item has the
   same keys.
6. **Given** a course that is started without the learners its model needs, **When** it is refused,
   **Then** the details name `people.LEARNER`, and the console shows the message at that field.

---

### User Story 5 - Learn it from guides that work (Priority: P2)

A programmer opens the guide for their case and finds the shortest way first. Its examples are
complete, and run as they are printed.

**Why this priority**: the guides are the interface that newcomers meet, but they can only describe
what the other stories have made.

**Independent Test**: follow each guide from a fresh copy of the repository, copying its code. Every
example runs, and the test suite fails if one is broken on purpose.

**Acceptance Scenarios**:

1. **Given** the adapters guide, **When** an author looks for one of the three kinds of adapter,
   **Then** its first example uses the client. What an author in another language needs, the messages
   themselves, is in a section of its own.
2. **Given** the library guide, **When** a Python user opens it, **Then** it starts with the local
   engine. The internals of the engine are in a separate document for contributors.
3. **Given** a change that breaks an example, **When** the tests run, **Then** they fail and name the
   document and the example.

### Edge Cases

- **The gateway cannot be reached**: the client tries again with growing pauses, for a limited time,
  and then raises an error that is distinct from a refusal.
- **A wrong token, path or parameter**: not repeated; it is an error of the request, not a refusal.
- **The work ends while the function is working on it**, for example by its deadline: serving goes on
  with the next work, and nothing is reported as a failure.
- **The function's error contains a learner's text**: only the kind of error is sent to the engine,
  because messages are kept in the log of the course. A message that the function gives on purpose is
  sent as it is.
- **The adapter stops while it works**: after a restart the work is still open, and is done again.
- **An output has the name of one of the client's own arguments**, such as `by`: it can be handed in
  like any other.
- **Events stored before this change** have work items without the new keys. The stored events do not
  change; the client gives the missing keys as empty.
- **A model is saved without rules, but its latest version has rules other than the default ones**:
  refused with `INVALID_RULES`, because routes that someone wrote would silently be lost.
- **A model is saved again without rules and without changes**: no new version, as today.
- **The file of a local engine is in use by another program**: it does not start, and says why.
- **Time in a local engine** never goes back. Asking for that is an error, and changes nothing.
- **An error of the engine in one course**: the local engine and a server report it in the same way.

## Requirements *(mandatory)*

### Functional Requirements

**The client**

- **FR-001**: There MUST be one client with which an adapter can do everything the API offers: send
  each command, make each query and follow its events. An operation MUST need only the values that
  matter for it; the client supplies ids, course and work names it already knows.
- **FR-002**: The client MUST need nothing but the language's standard library, and MUST be usable
  without the engine's code.
- **FR-003**: A refused command MUST raise an error with the `code`, `message` and `details` of the
  receipt, and an indication of whether the work or course has ended. An accepted or held command
  MUST return its receipt, from which the author can tell the two apart.
- **FR-004**: After a lost answer or a temporary failure (503) the client MUST send the same command
  again with the same id, a limited number of times. It MUST NOT repeat any other failed request.
- **FR-005**: An author MUST be able to give the id of the outside event and the time it happened.
  Without an id, the client makes a new one for each command.
- **FR-006**: Work and people MUST be nameable by their LPMN id or by the adapter's own reference.
- **FR-007**: The client MUST confirm an event only after the author's function has dealt with it.
- **FR-008**: The client MUST be able to serve the kinds `AGENT`, `SERVICE` and `GENERATE` with one
  function, as in User Story 1. It MUST try three times by default, and the author can change that.
  It MUST refuse to serve `PERFORM` and `CHOOSE`.
- **FR-009**: What the client reports about an unexpected error of the author's function MUST NOT
  contain the error's message.
- **FR-010**: Serving work and following events MUST each be possible both continuously and one step
  at a time, so that an adapter can be tested or combined with a program's own loop.

**The local engine**

- **FR-011**: A Python program MUST be able to run the engine inside itself, in memory or with a
  file, and use it through the same client.
- **FR-012**: Without a configuration it MUST have one adapter with every permission. With a
  configuration it MUST apply the same permissions and routes as a server.
- **FR-013**: Every deadline that is due MUST take effect before a command or a query is answered,
  without the program having to do anything.
- **FR-014**: The program MUST be able to set the starting time and move time ahead, by a duration,
  to a moment, or to the next deadline.
- **FR-015**: The same commands at the same times MUST give the same receipts, events and state in
  the local engine and through a server.

**The API**

- **FR-016**: `docs/lpmn-api.md` MUST be amended as follows, before the code is changed:
  - **a.** `actor` MAY be left out when `AGENT` work with exactly one agent profile is contributed
    to, completed or failed. That profile is then the actor.
  - **b.** `rules` MAY be left out in `model.save`, by any adapter that may save models
    (`authors`). The default rules name as `course` the only process that no other process uses, as
    `calls` or as a fallback, and route all work to the adapter that saves. They are stored with the
    version like rules that were sent, and the receipt has their text. If there is not exactly one
    such process, or the latest version of the model has other rules, the save is refused with
    `INVALID_RULES`.
  - **c.** Every work item has the same keys for every `kind`. One that does not apply is null, or an
    empty list or object, as the document says for each.
  - **d.** A refusal of `course.start` or `course.enrol` because of its people, attributes or inputs
    has `details.problems`, from the path of each wrong value to its message, such as
    `people.LEARNER`, `members.L1.priorSql` or `inputs.dataset`.
  - **e.** The parameters `limit` of the events and `performer` of the open work, which exist, are
    documented.
- **FR-017**: Commands that are valid today MUST stay valid with the same effect. Stored courses,
  events and receipts MUST NOT change.
- **FR-018**: The trainer console MUST place the refusals of starting a course and enrolling a person
  by their `details`, and no longer by searching the text of the message.

**Guides**

- **FR-019**: The adapters guide MUST show each kind of adapter with the client first, and describe
  the direct use of the messages in a separate section for other languages.
- **FR-020**: The library guide MUST begin with the local engine, followed by the interface for
  programs that need their own storage. What is only of use inside the engine MUST be in a separate
  document for contributors.
- **FR-021**: Every code example in these documents MUST be run by the automated tests, and the values
  that a document shows as results MUST be checked.
- **FR-022**: The repository's own HTTP test programs MUST use the client, except where they test
  malformed requests or the connection itself, or show that the API document alone is enough to write
  an adapter (SC-009 of feature 001).

### Key Entities

- **Client**: an adapter's connection to a gateway, local or on a server. It acts as one adapter and
  keeps nothing about courses.
- **Work**: one work item as an author handles it: what is to be done, and the ways to answer it
  (hand in, complete, fail, link).
- **Receipt**: the answer to a command that was accepted or held.
- **Refusal**: the error for a command that was refused, with its code, message and details.
- **Local engine**: an engine with its gateway inside a program, with its own time and, if wanted, a
  file.
- **Default rules**: the deployment rules of a model that was saved without any.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The grader of the adapters guide needs at most 15 lines of code, connection included,
  instead of about 50 lines and a client of the same size.
- **SC-002**: With a model file, a program of at most 20 lines runs a course to its end without a
  server or any other file.
- **SC-003**: In 100 simulated courses in which answers are lost, commands arrive twice and adapters
  restart, every submission counts exactly once and none is lost.
- **SC-004**: Each of the six example scenarios, played with the same commands at the same times
  locally and through a server, gives the same receipts, events and final state.
- **SC-005**: The tests that exist before the change pass without a change to the messages they send.
  What they expect changes only where amendments a or b remove a refusal, or c or d add to an answer.
- **SC-006**: Every example of the guides passes in the tests, and one that is broken on purpose is
  reported.
- **SC-007**: For every reason for which starting a course or enrolling a person can be refused
  because of people, attributes or inputs, the console shows the message at the field concerned.

## Assumptions

- **Order of work.** The specification changes first, then the code, tests and console in the same
  change set (constitution, Principles I and II). The API document describes messages; the client is
  not normative. The language, the example models and the Jjodel artefacts are not affected.
- **The client is for Python.** Other languages use the messages directly, and benefit from User
  Story 4.
- **Default rules route all work to the adapter that saves**, also when it only saves models
  (FR-016b). If another system should do the work, the author sends rules. The document and the guide
  say so, and the receipt shows the rules that were used.
- **The actor stays obligatory for people**, because it records who did the work.
- **The console keeps sending its own rules**, because its trainer may choose the root process.
- **One program uses a local engine.** To share one between programs, use a server.
- **Out of scope**: addresses for single work items over HTTP, beside the one for commands; changes
  to the form of events, since stored ones are replayed; waiting for events without asking
  repeatedly; publishing the packages; removing methods of the internal engine; clients in other
  languages; TLS and accounts.
