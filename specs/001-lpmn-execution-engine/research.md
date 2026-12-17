# Research: LPMN Execution Engine

**Date**: 2026-12-17 | **Plan**: [plan.md](./plan.md)

Each section gives a decision, its reasons and what else was considered. The starting point is the prototype in `src/engine/` at commit "Simplify agent profiles and resources, and add adaptive.reads".

## What the prototype lacks

| Requirement | Today | Gap |
| --- | --- | --- |
| FR-005, FR-006 | rules of metamodel §12 are split between `model.py` (on the parsed model) and `check_v5.py` (regular expressions on the YAML), partly twice | one complete validator, with rule and location |
| FR-008 | names and scopes are checked, types are not | static type checker |
| FR-010 | reading or writing the whole `member.mastery`, and constraint `strategies`, are missing | complete both |
| FR-016 | fragments are checked against constraints, not for soundness | soundness check |
| FR-018, FR-019 | one model per gateway, not stored; a digest only | model store and API |
| FR-020 to FR-022, FR-030 | commands are stored and replayed | saved state |
| FR-025 | one deployment file | split in two |
| FR-031, FR-032 | nothing | course deletion, agent identifier |

## R1. Storage: SQLite

**Decision**: one SQLite database file, through `sqlite3` of the standard library. Write-ahead log, `synchronous=FULL`, `fullfsync=ON` (needed on macOS), `secure_delete=ON`, file mode 0600. The engine holds an exclusive lock while it runs.

**Rationale**: FR-021 needs state, events and receipt to be stored together, which is a transaction. It adds no dependency and no server to operate, which suits one engine on one computer. Measured here, for 20 to 300 KB of state plus six events per commit:

| Flush | Median | 95% | Longest of 400 |
| --- | --- | --- | --- |
| ordinary | 0.1–0.6 ms | 0.2–4.4 ms | 9.5 ms |
| `fullfsync` | 4–5 ms | 8–17 ms | 63 ms |

Both are far below the 1 second of SC-006.

**Damage**: SQLite notices a broken structure, but not every changed byte. So each snapshot and each model version has a SHA-256 checksum, checked when it is read, and `PRAGMA integrity_check` runs at start.

**Alternatives**: *the JSON-lines file of today* cannot update state or delete a course without being rewritten. *PostgreSQL* adds a server and a driver that nothing here needs. *One file per course* cannot commit a course and the adapters' feeds together.

## R2. Saving state: an explicit snapshot per course

**Decision**: after each command or timer, the complete live state of the course is written as one JSON document, in the same transaction as its events and the receipt. A new module converts between the engine's objects and that document, with a format number. Format: [contracts/snapshot.md](./contracts/snapshot.md).

**Rationale**: FR-030 forbids depending on past commands. The engine makes this possible:

- Between commands its internal queue is empty, so the state is only: the tree of active frames, timers, waiting activities, free resources, id counters, people, groups, artifacts and the course state.
- Timers call only three kinds of action (take the default choice, finish a wait, time out), so each can be saved as a name.
- Most fields of a frame are inherited from its parent and need not be saved.

The log and the feeds are not in the snapshot: they are appended to tables. The snapshot still grows with the artifacts, ended work and completions of the course, because expressions and refusals can refer to them. T069 measured how much: 39 KB in the load test (30 learners, four activities each), and at most 75 KB in the simulated courses. The commit times above hold up to 300 KB.

**Alternatives**: *`pickle`* breaks when a class changes and can run code from a tampered file. *Snapshot plus replay of later commands* reintroduces the dependency on past behaviour. *One table per runtime class* makes every engine change a schema change, and nothing queries those tables.

**Risk**: a field left out of the snapshot would be lost silently. Two safeguards: every frame class declares its saved fields, and a test fails if an object has an undeclared one; and the simulator restores the course after *every* command and compares it with an uninterrupted copy.

## R3. Nodes are saved by position in the model

**Decision**: a frame refers to its node by path: process, then position and branch label at each level (`["introSql", 1, "seq", 0]`). Nodes in a fragment start from the fragment's own id.

**Rationale**: blocks may have no name, and the loader generates one. A later version might generate it differently. The position cannot change, because a model version never changes.

**Alternatives**: names only (unsafe for unnamed blocks); saving the node itself (duplicates the model).

## R4. Updating the engine

**Decision**:

1. The database and the snapshot each have a format number. Known older formats are converted by small functions, in one transaction. An unknown or newer one stops the start, and nothing is written.
2. All running courses are restored before the engine accepts requests. If one fails, the engine does not start and names the course.
3. A stored model is read again by the new version, but **not validated again**. A stricter validator must not stop a course that was accepted earlier. New courses from that version are validated, and refused with `INVALID_MODEL` if it no longer passes.
4. A saved snapshot of every released format stays in the tests.

**Rationale**: FR-030 and FR-022. Point 3 is easy to miss and would otherwise break running courses.

## R5. Stores made by the prototype

**Decision**: not converted. Opening one gives a message saying what it is.

**Rationale**: the README calls it a prototype and the API document says no trainer has used it. The user confirmed on 2026-12-17 that no real course exists in such a file.

## R6. One validator

**Decision**: `lpmn_engine/validate.py` checks all of metamodel §12 on the parsed model. `model.py` only reads. Each problem has rule (for example `12.5`), element, message, severity, line and column. `src/tools/check_v5.py` keeps its name and output and becomes a thin command over it. Its hints for draft-4 keys stay there.

**Rationale**: two partial validators can disagree, and SC-002 needs one place per rule. The constitution names the command, so it stays. Line numbers come from PyYAML's parsed nodes, so no new dependency is needed.

**Alternatives**: JSON Schema covers only the shape and gives poor messages. Extending `check_v5.py` would base type checks on regular expressions.

## R7. Type checker

**Decision**: `lpmn_engine/types.py` infers a type for every expression over the existing syntax tree, bottom-up, with the expected type of the slot passed down for constants (`ONLINE_ASYNC`). Types are those of metamodel §11, plus optional. It is used by the validator for models and fragments.

**Rationale**: the language has no user functions and no recursion, so inference is one pass. A value that may be `null` is not an error where expressions §6 gives a meaning.

**Consequence**: some models accepted today will be refused. The six examples must pass. If one does not, the specification decides whether the example or the checker is wrong (Principle III).

## R8. Soundness of fragments

**Decision**: `lpmn_engine/soundness.py` explores the states of a fragment with data abstracted away:

- every condition may be true or false, every choice may take any branch, and activities may complete, time out or fail;
- a `forEach` is explored with 0, 1 and 2 runs, or fewer if the fragment's people allow no more;
- rooms, devices and limited agents are counted, minus what the surrounding activities already hold.

A fragment is refused if a state is reachable from which its end is not, or if it can never complete normally. Exploration stops at 50,000 states and then refuses the fragment, saying so.

**Rationale**: blocks are sound by construction (runtime §4.4). What can still go wrong is waiting for a resource that is never released, for example when an activity holds a room while the process it calls needs the same one. Data cannot be enumerated, and treating conditions as free errs on the safe side for deadlocks.

**Decided by the user on 2026-12-17**: runtime §3.8 does not say whether *failing* counts as completing. It does: failure is a proper end, since handlers decide it. T006 adds this to the specification. Two runs stand for many, which finds conflicts between runs but is not a proof for larger numbers when a resource has three or more units. Runtime §3.8 asks for the exploration of the CPN, so T006 states there which simplifications are permitted, and the README lists the limit.

**Alternatives**: building the CPN and using a Petri net library adds a large dependency for small nets. Checking only the structure would not satisfy §3.8.

## R9. Splitting the deployment file

**Decision**: see [contracts/configuration.md](./contracts/configuration.md).

- **Engine configuration** (operator, file): adapters with `manages`, `authors`, `observes`, `grace`.
- **Deployment rules** (saved with the model): `course`, `routes`, `completion`, `agents`.

`agents` limits how many activities an agent profile serves at once. The prototype already reads it, but the API document does not mention it. It stays with the rules, because profile names belong to a model.

If the operator removes an adapter that a running course routes work to, the engine refuses to start and names both.

## R10. Models in the API

**Decision**: saving is a command, `model.save`; listing and fetching are queries. Over HTTP: `POST /commands`, `GET /models`, `GET /models/{name}`. A new permission, `authors: true`, allows saving. See [contracts/api-amendment.md](./contracts/api-amendment.md).

**Rationale**: as a command, saving gets idempotency, receipts and a cause without new rules. Saving a model and starting a course are different powers, so they have different permissions.

**Identical content** means the same text of both model and rules as the **latest** version. Comparing with every version would make it impossible to return to an older text.

**`GET /model` is removed**: there is no longer a single model. `GET /models/{name}` gives what it gave. The console must be adapted and needs a list to pick a model from. That is the least it needs to keep working, not a new feature.

**Alternatives**: `PUT /models/{name}` needs its own rules for repeats and errors.

## R11. Agent identifier

**Decision**: an optional `agent` text on `work.contribute`, `work.complete` and `work.fail`, beside `actor`. The actor stays the profile. The value is recorded as `agentId` in log entries, evidence, artifacts and fragments.

**Rationale**: `actor` has exactly one of `id` and `ref`, and is used for permission. A separate field cannot affect either.

## R12. Deleting a course

**Decision**: `lpmn_admin.py delete-course`, run while the engine is stopped. It deletes all rows of an ended course, then compacts the file so that the data is not left in free space. Only the course's name is kept, so that it cannot be used again.

**Rationale**: the running engine keeps courses in memory and holds the lock. A restart takes seconds (SC-008). Without the kept name, an adapter that repeats an old `course.start` would silently create the course again.

**Commands of no course**: `person.link`, a refused `course.start`, and work whose reference was never linked can hold personal data, and no course deletion reaches them. Once settled, such a command keeps only its id, a fingerprint (SHA-256) of its content, and status and code of its receipt. That is enough to recognise a repetition. A fingerprint of short or predictable content can be guessed, so this is not anonymisation. Approved by the user on 2026-12-17.

**Limit**: backups and the external systems' copies are the operator's matter.

## R13. HTTP server

**Decision**: keep the server of the standard library.

**Rationale**: it exists, is tested, and serves a few adapters, not learners' browsers. Nothing required needs a framework (Principle V). One lock serialises commands. At about 5 ms each that is some 200 commands a second, and 3,000 people submitting in the same minute need 50.

**Alternative**: FastAPI, if many clients must hold long connections later.

## R14. Testing

**Decision**: keep `unittest` and the simulator, and add:

| Test | For |
| --- | --- |
| one broken model per rule of §12 | SC-002 |
| restore after every command in 300 courses | SC-001, SC-004 |
| 1,000 simulated failures before, during and after a commit, and 50 real kills of the process | SC-004 |
| running courses restored by an engine with one rule changed, and from stored snapshots of old formats | FR-030 |
| a simulated LMS that uses only HTTP | SC-009 |
| 3,000 malformed models and messages | SC-010 |
| load: 100 courses of 30 people | SC-005 to SC-008 |

The examples allow at most 12 to 30 learners, so the load test uses its own synthetic model. Load tests run on request, not in the normal suite.

## Questions for the specification

None blocks the plan. An open question keeps its working answer, listed in the README until decided.

| # | Question | Working answer |
| --- | --- | --- |
| 1 | Does failing count as completing, for soundness? | **decided**: yes (R8) |
| 2 | The 13 questions already in the engine README | as the prototype does now |
