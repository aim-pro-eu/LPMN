# Data Model: LPMN Execution Engine

**Date**: 2026-12-17 | **Plan**: [plan.md](./plan.md)

Three layers. The specification defines the first two; this feature must not change them except through the amendments listed in [plan.md](./plan.md).

| Layer | Defined by | Where |
| --- | --- | --- |
| abstract model (processes, activities, blocks, ...) | metamodel | `lpmn_engine/model.py` |
| runtime records (instances, runs, artifacts, ...) | runtime §1 | `lpmn_engine/state.py`, `engine.py` |
| stored data | this document | `lpmn_store.py` |

## Stored data

```text
model_version 1 ──── * course 1 ──┬── * log entry ◄── * feed entry * ── 1 feed (one per adapter)
                                  ├── * work item 1 ── * link
                                  ├── * command
                                  └── * fragment
person link                         deleted course (name only)
```

### meta

`schema` (number), `now` (latest time the gateway has reached).

### model_version

| Field | Notes |
| --- | --- |
| **name**, **version** | `version` is 1, 2, 3, ... for each name, without gaps |
| model, rules | the two texts exactly as received |
| saved_at, saved_by | time; adapter, or null when the operator saved it with `lpmn_admin.py` |
| warnings | from validation |
| checksum | SHA-256 of both texts |

- The name is the one in `model:`.
- A row is never changed or deleted.
- Both texts equal to the latest version: no new row; the receipt gives the existing version.

### course

| Field | Notes |
| --- | --- |
| **name** | given by the adapter; never reused |
| model, version | fixed at start |
| status | below |
| now, next_wakeup | course time, next deadline |
| wake | when the gateway must wake the course: `next_wakeup`, plus the grace of the adapters with open work due then. Worked out again at start, as the grace may have changed |
| snapshot, format, checksum | the live state ([contracts/snapshot.md](./contracts/snapshot.md)), and its SHA-256 |

```text
(started) ──► RUNNING ──► COMPLETED ──┐
                     └──► FAILED ─────┴──► (deleted by the operator)
```

A course exists only once `course.start` is accepted. `CANCELLED` of runtime §1.2 is not reachable for a root process: the API reserves that command.

### log

One row for each event of a course: **course**, **number**, time, type, cause, body. Append-only. It is written even if no adapter may see it (FR-015).

### feed and feed entry

| Field | Notes |
| --- | --- |
| feed: **adapter**, last_seq, confirmed | `last_seq` never decreases, so numbers are not reused after a deletion |
| entry: **adapter**, **seq**, course, log number or own body | own body only for `command.settled` |

### work item

**course**, **id**, activity, member, group, kind, adapter, hold, opened_at, due_at, closed_reason, number.

`open ──► closed` with `COMPLETED`, `TIMED_OUT`, `FAILED` or `CANCELLED`. The content of an open item is computed from the course, not stored here.

### link and person link

| Kind | Key | Points to | Rules |
| --- | --- | --- | --- |
| work | **adapter**, **ref** | one work item, `moved` | may move only after the item has closed |
| person | **adapter**, **ref** | person id | may not move |

### command

**adapter**, **id**, content (with `agent`, if given), fingerprint, arrived_at, applied_at, occurred_at, course, work, state, expiry with the code and message it will give, receipt.

```text
(arrived) ──► FINAL                       ACCEPTED or REFUSED
        ├──► WAITING_FOR_LINK ──► QUEUED or FINAL
        └──► QUEUED ──► FINAL             the course is in a grace period
```

The same id with the same content returns the current receipt; with other content, `ID_REUSED`. The comparison uses `fingerprint`, the SHA-256 of the content as canonical JSON.

A command that belongs to no stored course (`person.link`, a refused `course.start`, work never linked) loses its content when it becomes `FINAL`. Its receipt keeps only status and code. Its `command.settled` entry is reduced in the same way once the adapter has confirmed it. `model.save` keeps its receipt, and loses its content too, since the model version has it.

### fragment

**course**, **instance**, **iteration**, **attempt**, process, state passed to the generator, validation report, status, generator profile, agent_id, created_at.

Status: `DISCARDED` or `BOUND` (runtime §1.8). `GENERATED`, `VALID` and `INVALID` are never stored, because a fragment is validated, and then bound or discarded, in the same step in which it arrives.

### deleted_course

**name**, deleted_at. Nothing else of the course is kept.

## In memory

| Object | Loaded |
| --- | --- |
| running courses (the engine's state) | at start |
| ended courses | when asked for, and not kept |
| parsed model versions | when first needed |

Work items, links, held commands and feeds are only in the store. So a step that fails needs no undoing in memory: the transaction is rolled back, and the courses it touched are read again.

## New and changed records

| Record | Change |
| --- | --- |
| `ValidationIssue` (runtime §1.8) | `line` and `column` added, optional |
| `LogEntry`, `Evidence`, `Artifact`, `GeneratedFragment` | `agentId`, optional |

### Records of runtime §1 without a table

| Record | Where it is |
| --- | --- |
| `Evidence` (§1.6) | log entry `EVIDENCE_RECORDED` |
| `ServiceCall` (§1.9) | log entry `SERVICE_CALLED` and the end of its work item |
| `RemediationRecord` (§1.8) | log entries `PREREQUISITE_UNMET`, `REMEDIATION_STARTED`, `JUMP` and `HANDLER_EXHAUSTED` |

The engine offers none of them as a record of its own. The README says so (T072).

## Rules that hold after every transaction

1. The snapshot, log, feeds, work items and receipt describe the same moment.
2. A work item is open exactly if the snapshot has an open frame for it.
3. Every `work.opened` in the log has at most one `work.closed`, and exactly one once the course has ended.
4. `log.number` and `feed.seq` only grow.
5. A running course's model version exists, and every adapter in its routes is configured.

The restore test checks rules 1 to 4 after every command. Rule 5 is checked at start.

## Deleting a course

In one transaction: the course, its log, feed entries, work items, links, commands and fragments; links of people who are in no other course; then the name is added to `deleted_course`. Refused unless the status is `COMPLETED` or `FAILED`.
