# Data Model: Web Trainer Console for LPMN Courses

The console stores nothing of its own beyond what the current console keeps in the browser (names of
people, the token for the tab). Every entity below is the engine's, read through the API. Only
*ProgressEntry* and *ProcessRun* are new, and they are computed, not saved. Tasks cite fields as
`Entity.field`, for example `ProgressEntry.status`.

## ModelVersion (existing)

| Field | Type | Rule |
| --- | --- | --- |
| `name` | text | the `model:` key of the text; one model per name |
| `version` | integer ≥ 1 | the next one on each new save; never changes, never deleted |
| `model`, `rules` | text | exactly as uploaded, or the console's default rules (research R5) |
| `savedAt`, `savedBy` | time, adapter | — |
| `start` | object or null | what a course start needs; null if this engine cannot read the version |

Saving the same two texts as the latest version creates nothing (`new: false`).

## DeploymentRules (existing, default added by the console)

| Field | Default from the console |
| --- | --- |
| `course` | the root process chosen by the presenter; the only one if there is one |
| `routes` | `[{ to: <console adapter> }]` |
| `completion` | absent: the engine's default, `TRAINER` |
| `agents` | absent: no limit |

## Course (existing)

| Field | Rule |
| --- | --- |
| `course` | chosen at start; never reused, even after deletion (api §4) |
| `model`, `version` | fixed at start |
| `status` | `RUNNING` → `COMPLETED` or `FAILED` (with `error`) |
| `people` | ids by role; grows with `course.enrol` |
| `state.course` | course state attributes (metamodel §6.2) |
| `state.members[id]` | member attributes and `mastery` (competence → number in 0..1) |
| `outputs` | root process outputs |

## Competence (new in the query)

| Field | Rule |
| --- | --- |
| `name` | unique in the model |
| `title` | null if the model gives none |

Listed in model order, every competence of the course's model version, with or without values. Gives
the columns of the mastery table.

## ProgressEntry (new, computed)

| Field | Rule |
| --- | --- |
| `activity` | unique name in the model |
| `process`, `depth` | owning process; nesting through `calls`. A process called by several activities is listed once, under its first caller |
| `runs` | `started = open + completed + timedOut + failed + cancelled` |
| `status` | see the transitions below; "can still start" as in [contracts/course-query.md](contracts/course-query.md) *Can still start* |

```text
NOT_REACHED ──first instance starts──▶ OPEN ──last open ends, none can start──▶ COMPLETED
     │                                   ▲                                          │
     └──no longer reachable──▶ SKIPPED   └──────────── jump back ───────────────────┘
```

`SKIPPED` → `OPEN` is also possible after a jump back to before the activity.

## ProcessRun (new, computed)

| Field | Rule |
| --- | --- |
| `process` | the called process's name |
| `calledBy` | the calling activity instance id, e.g. `practice#2` |
| `member`, `group` | inherited from the calling instance, or null |
| `inputs` | read-only for the run (metamodel §4) |
| `outputs` | as written so far; defaults until written |

Listed while running; gone when it ends. The root process is never listed (its outputs are the
course's `outputs`).

## BrowserState (existing, kept only in the browser)

| Field | Where | Rule |
| --- | --- | --- |
| `names` | `localStorage` | names typed for person ids; never sent to the engine (README, *The trainer console*) |
| `token`, `adapter` | `sessionStorage` | for this tab only; how they are obtained: [contracts/console-access.md](contracts/console-access.md) |
| `lastShown` | memory | the status values last drawn, to highlight changes (FR-015) |
